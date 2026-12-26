"""Fila idempotente de distribuição das atualizações aprovadas do Radar."""
from __future__ import annotations

import json
import os
import uuid
from typing import Any, Callable

from sqlalchemy import text

from config.database import SessionLocal
from social.linkedin.daily_limit import reservar_cota_diaria
from social.radar_publishers import (
    FalhaPublicacaoTemporaria,
    ResultadoPublicacaoIndeterminado,
    publicar_facebook,
    publicar_instagram,
    publicar_linkedin,
)

PLATAFORMAS = ("linkedin", "instagram", "facebook")
DIGITALTECH_BASE_URL = os.getenv("DIGITALTECH_BASE_URL", "https://digitaltech.digital").rstrip("/")


def _plataformas_configuradas() -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Habilita cada rede somente quando suas próprias credenciais estão presentes.

    A configuração social é independente da geração e publicação do Radar no site.
    """
    from social.linkedin.config import LINKEDIN_ACCESS_TOKEN, LINKEDIN_PERSON_URN
    from social.facebook.config import FACEBOOK_ACCESS_TOKEN, FACEBOOK_PAGE_ID
    from social.instagram.config import INSTAGRAM_ACCESS_TOKEN, INSTAGRAM_BUSINESS_ACCOUNT_ID

    credenciais = {
        "linkedin": bool(LINKEDIN_ACCESS_TOKEN and LINKEDIN_PERSON_URN),
        "facebook": bool(FACEBOOK_ACCESS_TOKEN and FACEBOOK_PAGE_ID),
        "instagram": bool(INSTAGRAM_ACCESS_TOKEN and INSTAGRAM_BUSINESS_ACCOUNT_ID),
    }
    habilitadas = tuple(plataforma for plataforma in PLATAFORMAS if credenciais[plataforma])
    desabilitadas = tuple(plataforma for plataforma in PLATAFORMAS if not credenciais[plataforma])
    return habilitadas, desabilitadas


def _pendentes(db, limite: int, radar_update_id: int | None = None) -> list[dict[str, Any]]:
    rows = db.execute(text("""
        SELECT ru.id, ru.topic, ru.title, ru.resumo, ru.descricao, ru.classificacao,
               ru.evidencias, ru.fontes, ru.data_atualizacao, ru.indicadores,
               COALESCE((
                   SELECT e->>'imagem_url'
                   FROM jsonb_array_elements(COALESCE(ru.evidencias, '[]'::jsonb)) AS e
                   WHERE e->>'tipo' = 'imagem_item_visual'
                     AND NULLIF(e->>'imagem_url', '') IS NOT NULL
                   ORDER BY e->>'produto'
                   LIMIT 1
               ), '') AS imagem_url
        FROM radar_updates ru
        WHERE (:radar_update_id IS NULL OR ru.id = :radar_update_id)
          AND ru.status = 'aprovado'
          AND COALESCE(ru.verificacao_factual->>'estado', '') = 'ok'
          AND COALESCE(ru.verificacao_factual->>'aprovada', 'false') = 'true'
          AND jsonb_array_length(COALESCE(ru.evidencias, '[]'::jsonb)) > 0
          AND EXISTS (
              SELECT 1
              FROM jsonb_array_elements_text(COALESCE(ru.fontes, '[]'::jsonb)) AS f(url)
          )
        ORDER BY ru.data_atualizacao ASC
        LIMIT :limite
    """), {"limite": limite, "radar_update_id": radar_update_id}).mappings().all()
    return [dict(row) for row in rows]


def _atualizar_falha(db, publication_id: int, status: str, mensagem: str) -> None:
    db.execute(text("""
        UPDATE radar_social_publications
        SET status=:status, error_message=:error, updated_at=NOW()
        WHERE id=:id
    """), {"id": publication_id, "status": status, "error": mensagem[:2000]})
    db.commit()


def distribuir_radar(db=None, limite: int = 2, publishers: dict[str, Callable] | None = None, platforms: tuple[str, ...] | None = None, radar_update_id: int | None = None) -> dict[str, Any]:
    """Publica atualizações aprovadas e evita repetir publicações de resultado incerto."""
    if platforms is None:
        plataformas, nao_configuradas = _plataformas_configuradas()
    else:
        plataformas = tuple(platforms)
        nao_configuradas = tuple(p for p in PLATAFORMAS if p not in plataformas)
    if (platforms is not None and not plataformas) or len(set(plataformas)) != len(plataformas) or any(p not in PLATAFORMAS for p in plataformas):
        raise ValueError("Plataformas inválidas para distribuição do Radar")
    if radar_update_id is not None and int(radar_update_id) <= 0:
        raise ValueError("radar_update_id deve ser positivo")

    resultado = {platform: [] for platform in PLATAFORMAS}
    resultado["ignorados_sem_imagem"] = []
    resultado["plataformas_habilitadas"] = list(plataformas)
    resultado["plataformas_nao_configuradas"] = list(nao_configuradas)
    if nao_configuradas:
        print(
            "[Radar Social] Redes não configuradas e ignoradas: "
            + ", ".join(nao_configuradas)
        )
    if not plataformas:
        print(
            "[Radar Social] Nenhuma rede social habilitada. "
            "A execução editorial e a publicação no site não dependem dessas credenciais."
        )
        return resultado

    owns_db = db is None
    if owns_db:
        if SessionLocal is None:
            raise RuntimeError("DATABASE_URL não configurado")
        db = SessionLocal()
    publishers = publishers or {
        "linkedin": publicar_linkedin,
        "instagram": publicar_instagram,
        "facebook": publicar_facebook,
    }
    linkedin_limite_atingido = False
    try:
        for row in _pendentes(db, max(1, min(int(limite), 20)), radar_update_id=radar_update_id):
            correlation_id = uuid.uuid4().hex
            update = {**row, "url": DIGITALTECH_BASE_URL + "/radar-tech/" + str(row["id"])}
            for key in ("evidencias", "fontes", "indicadores"):
                if isinstance(update.get(key), str):
                    update[key] = json.loads(update[key])

            if not update.get("imagem_url"):
                resultado["ignorados_sem_imagem"].append({
                    "update_id": row["id"],
                    "motivo": "imagem_especifica_ausente; distribuição social bloqueada",
                })
                print(f"[Radar Social] Atualização {row['id']} ignorada: imagem específica ausente.")
                continue

            for platform in plataformas:
                if platform == "linkedin":
                    if linkedin_limite_atingido:
                        continue
                    try:
                        # A reserva da cota e a gravação na fila compartilham a mesma transação.
                        reservar_cota_diaria(db, "radar")
                    except RuntimeError as error:
                        # Libera o advisory lock adquirido antes da verificação do limite.
                        db.rollback()
                        linkedin_limite_atingido = True
                        resultado[platform].append({
                            "update_id": row["id"], "ok": False,
                            "error": str(error),
                        })
                        continue

                reserved = db.execute(text("""
                    UPDATE radar_social_publications
                    SET status='reserved', attempts=attempts + 1, correlation_id=:correlation_id,
                        attempted_at=NOW(), updated_at=NOW(), error_message=NULL
                    WHERE radar_update_id=:update_id AND platform=:platform
                      AND status='temporary_error' AND attempts < 3
                    RETURNING id
                """), {"update_id": row["id"], "platform": platform, "correlation_id": correlation_id}).scalar()

                if reserved is None:
                    reserved = db.execute(text("""
                        INSERT INTO radar_social_publications
                            (radar_update_id, platform, status, payload, attempts, correlation_id, attempted_at)
                        VALUES (:update_id, :platform, 'reserved', '{}'::jsonb, 1, :correlation_id, NOW())
                        ON CONFLICT (radar_update_id, platform) DO NOTHING
                        RETURNING id
                    """), {"update_id": row["id"], "platform": platform, "correlation_id": correlation_id}).scalar()
                if reserved is None:
                    # A publicação já existe e não pode ser repetida; encerra
                    # a transação para não reter o advisory lock no chamador.
                    db.commit()
                    continue
                db.commit()

                if platform == "instagram" and not update.get("imagem_url"):
                    mensagem = "Instagram não publicado: nenhuma imagem pública foi extraída das fontes."
                    _atualizar_falha(db, reserved, "permanent_error", mensagem)
                    resultado[platform].append({"update_id": row["id"], "ok": False, "error": mensagem})
                    continue

                publicacao_externa_confirmada = False
                try:
                    published = publishers[platform](update)
                    publicacao_externa_confirmada = True
                    # O retorno do publisher confirma a aceitação externa.
                    # A partir daqui, qualquer falha local deve preservar a reserva.
                    external_id = published.get("external_id")
                    external_url = published.get("external_url")
                    if not external_id or not external_url:
                        raise RuntimeError("Publisher não retornou external_id e external_url.")
                    db.execute(text("""
                        UPDATE radar_social_publications
                        SET status='published', external_id=:external_id, external_url=:external_url,
                            published_at=NOW(), updated_at=NOW(), error_message=NULL
                        WHERE id=:id
                    """), {
                        "id": reserved,
                        "external_id": external_id,
                        "external_url": external_url,
                    })
                    db.commit()
                    resultado[platform].append({
                        "update_id": row["id"],
                        "ok": True,
                        "external_id": external_id,
                        "external_url": external_url,
                    })
                except ResultadoPublicacaoIndeterminado as error:
                    mensagem = str(error)[:2000]
                    # Mantém a reserva ativa: a API pode ter aceitado o post.
                    # Assim a cota diária não é liberada e a publicação não é repetida.
                    _atualizar_falha(db, reserved, "reserved", mensagem)
                    resultado[platform].append({
                        "update_id": row["id"], "ok": False,
                        "indeterminado": True, "error": mensagem,
                    })
                except FalhaPublicacaoTemporaria as error:
                    mensagem = str(error)[:2000]
                    _atualizar_falha(db, reserved, "temporary_error", mensagem)
                    resultado[platform].append({"update_id": row["id"], "ok": False, "error": mensagem})
                except Exception as error:
                    mensagem = str(error)[:2000]
                    if publicacao_externa_confirmada:
                        # A API já aceitou a publicação. Se a confirmação local
                        # falhar, o estado reservado (gravado antes do envio)
                        # continua consumindo a cota e bloqueando duplicidade.
                        try:
                            db.rollback()
                        except Exception:
                            pass
                        resultado[platform].append({
                            "update_id": row["id"], "ok": False,
                            "indeterminado": True,
                            "error": f"Publicação externa confirmada; persistência local pendente: {mensagem}",
                        })
                    else:
                        try:
                            db.rollback()
                        except Exception:
                            pass
                        _atualizar_falha(db, reserved, "permanent_error", mensagem)
                        resultado[platform].append({"update_id": row["id"], "ok": False, "error": mensagem})
        return resultado
    finally:
        if owns_db:
            db.close()
