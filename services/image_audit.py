"""Auditoria persistente do pipeline de capas usando social_auditoria já existente."""
import json
from sqlalchemy import text
from config.database import SessionLocal


def registrar_evento_imagem(evento: str, slug: str, estado: str, detalhes: dict | None = None) -> None:
    if not SessionLocal:
        raise RuntimeError("DATABASE_URL não configurado; auditoria de imagem indisponível.")
    payload = {
        "pipeline": "imagem_artigo",
        "slug": str(slug or "")[:160],
        "estado": str(estado or "")[:40],
        "detalhes": detalhes or {},
    }
    db = SessionLocal()
    try:
        db.execute(
            text("""
                INSERT INTO social_auditoria (evento, detalhe)
                VALUES (:evento, CAST(:detalhe AS JSONB))
            """),
            {
                "evento": str(evento)[:40],
                "detalhe": json.dumps(payload, ensure_ascii=False, default=str),
            },
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
