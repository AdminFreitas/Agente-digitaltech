"""Fila idempotente de distribuição das atualizações aprovadas do Radar."""
from __future__ import annotations

import json
import uuid
from typing import Any, Callable

from sqlalchemy import text

from config.database import SessionLocal
from social.radar_publishers import publicar_facebook, publicar_instagram, publicar_linkedin

PLATAFORMAS = ("linkedin", "instagram", "facebook")
RADAR_PUBLIC_URL = "https://digitaltech.digital/radar-tech"


def _pendentes(db, limite: int) -> list[dict[str, Any]]:
    rows = db.execute(text("""
        SELECT ru.id, ru.topic, ru.title, ru.resumo, ru.descricao, ru.classificacao,
               ru.evidencias, ru.fontes, ru.data_atualizacao, ru.indicadores,
               COALESCE((ru.evidencias->0->>'imagem_url'), '') AS imagem_url,
               :public_url AS url
        FROM radar_updates ru
        WHERE ru.status = 'aprovado'
          AND COALESCE(ru.verificacao_factual->>'estado', '') = 'ok'
          AND COALESCE(ru.verificacao_factual->>'aprovada', 'false') = 'true'
          AND jsonb_array_length(COALESCE(ru.evidencias, '[]'::jsonb)) > 0
          AND EXISTS (SELECT 1 FROM jsonb_array_elements_text(ru.fontes) AS f(url))
        ORDER BY ru.data_atualizacao ASC
        LIMIT :limite
    """), {"limite": limite, "public_url": RADAR_PUBLIC_URL}).mappings().all()
    return [dict(row) for row in rows]


def distribuir_radar(db=None, limite: int = 2, publishers: dict[str, Callable] | None = None) -> dict[str, Any]:
    """Publica cada atualização aprovada em cada rede, sem duplicar tentativas confirmadas."""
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
    resultado = {platform: [] for platform in PLATAFORMAS}
    try:
        for row in _pendentes(db, limite):
            for platform in PLATAFORMAS:
                correlation_id = uuid.uuid4().hex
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
                update = {**row}
                for key in ("evidencias", "fontes", "indicadores"):
                    if isinstance(update[key], str):
                        update[key] = json.loads(update[key])
                try:
                    published = publishers[platform](update)
                    db.execute(text("""
                        UPDATE radar_social_publications
                        SET status='published', external_id=:external_id, external_url=:external_url,
                            published_at=NOW(), updated_at=NOW(), error_message=NULL
                        WHERE id=:id
                    """), {"id": reserved, **published})
                    db.commit()
                    resultado[platform].append({"update_id": row["id"], "ok": True, **published})
                except Exception as error:
                    mensagem = str(error)[:2000]
                    db.execute(text("""
                        UPDATE radar_social_publications
                        SET status='temporary_error', error_message=:error, updated_at=NOW()
                        WHERE id=:id
                    """), {"id": reserved, "error": mensagem})
                    db.commit()
                    resultado[platform].append({"update_id": row["id"], "ok": False, "error": mensagem})
        return resultado
    finally:
        if owns_db:
            db.close()
