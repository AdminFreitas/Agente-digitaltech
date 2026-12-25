"""Fila idempotente de distribuição das atualizações aprovadas do Radar."""
from __future__ import annotations

import json
import os
import uuid
from typing import Any, Callable

from sqlalchemy import text

from config.database import SessionLocal
from social.radar_publishers import (
    FalhaPublicacaoTemporaria,
    publicar_facebook,
    publicar_instagram,
    publicar_linkedin,
)

PLATAFORMAS = ("linkedin", "instagram", "facebook")
DIGITALTECH_BASE_URL = os.getenv("DIGITALTECH_BASE_URL", "https://digitaltech.digital").rstrip("/")


def _configuracao_plataforma(platform: str) -> dict[str, Any]:
    """Valida credenciais locais sem fazer chamadas à API da rede."""
    if platform == "linkedin":
        from social.linkedin.config import validar_configuracao
    elif platform == "instagram":
        from social.instagram.config import validar_configuracao
    elif platform == "facebook":
        from social.facebook.config import validar_configuracao
    else:
        return {"ok": False, "erros": ["plataforma_desconhecida"]}
    return validar_configuracao()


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
    plataformas = tuple(platforms) if platforms is not None else PLATAFORMAS
    if not plataformas or len(set(plataformas)) != len(plataformas) or any(p not in PLATAFORMAS for p in plataformas):
        raise ValueError("Plataformas inválidas para distribuição do Radar")
    if radar_update_id is not None and int(radar_update_id) <= 0:
        raise ValueError("radar_update_id deve ser positivo")
    owns_db = db is None
    if owns_db:
        if SessionLocal is None:
            raise RuntimeError("DATABASE_URL não configurado")
        db = SessionLocal()
    publishers_injetados = publishers is not None
    if publishers is None:
        publishers = {
            "linkedin": publicar_linkedin,
            "instagram": publicar_instagram,
            "facebook": publicar_facebook,
        }
    resultado = {platform: [] for platform in PLATAFORMAS}
    resultado["ignorados_sem_imagem"] = []
    resultado["ignorados_sem_configuracao"] = []
    plataformas_ativas = []
    for platform in plataformas:
        if publishers_injetados:
            plataformas_ativas.append(platform)
            continue
        configuracao = _configuracao_plataforma(platform)
        if not configuracao.get("ok"):
            motivo = "; ".join(str(item) for item in configuracao.get("erros", [])) or "credenciais_ausentes"
            resultado["ignorados_sem_configuracao"].append({
                "plataforma": platform,
                "motivo": motivo,
            })
            print(f"[Radar Social] {platform} ignorado: configuração incompleta ({motivo}).")
            continue
        plataformas_ativas.append(platform)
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

            for platform in plataformas_ativas:
                reserved = db.execute(text("""
                    UPDATE radar_social_publications
                    SET status='reserved', attempts=attempts + 1, correlation_id=:correlation_id,
                        updated_at=NOW(), error_message=NULL
                    WHERE radar_update_id=:update_id AND platform=:platform
                      AND status='temporary_error' AND attempts < 3
                    RETURNING id
                """), {"update_id": row["id"], "platform": platform, "correlation_id": correlation_id}).scalar()

                if reserved is None:
                    reserved = db.execute(text("""
                        INSERT INTO radar_social_publications
                            (radar_update_id, platform, status, payload, attempts, correlation_id)
                        VALUES (:update_id, :platform, 'reserved', '{}'::jsonb, 1, :correlation_id)
                        ON CONFLICT (radar_update_id, platform) DO NOTHING
                        RETURNING id
                    """), {"update_id": row["id"], "platform": platform, "correlation_id": correlation_id}).scalar()
                if reserved is None:
                    continue
                db.commit()

                if platform == "instagram" and not update.get("imagem_url"):
                    mensagem = "Instagram não publicado: nenhuma imagem pública foi extraída das fontes."
                    _atualizar_falha(db, reserved, "permanent_error", mensagem)
                    resultado[platform].append({"update_id": row["id"], "ok": False, "error": mensagem})
                    continue

                try:
                    published = publishers[platform](update)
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
                except FalhaPublicacaoTemporaria as error:
                    mensagem = str(error)[:2000]
                    _atualizar_falha(db, reserved, "temporary_error", mensagem)
                    resultado[platform].append({"update_id": row["id"], "ok": False, "error": mensagem})
                except Exception as error:
                    mensagem = str(error)[:2000]
                    _atualizar_falha(db, reserved, "permanent_error", mensagem)
                    resultado[platform].append({"update_id": row["id"], "ok": False, "error": mensagem})
        return resultado
    finally:
        if owns_db:
            db.close()
