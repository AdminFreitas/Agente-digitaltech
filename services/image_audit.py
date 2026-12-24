"""Auditoria persistente do pipeline de capas na tabela imagem_auditoria."""
import json
from sqlalchemy import text
from config.database import SessionLocal


def registrar_evento_imagem(
    evento: str,
    slug: str,
    estado: str,
    detalhes: dict | None = None,
    artigo_id: int | None = None,
) -> None:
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
                INSERT INTO public.imagem_auditoria (artigo_id, etapa, slug, estado, detalhes)
                VALUES (:artigo_id, :etapa, :slug, :estado, CAST(:detalhes AS JSONB))
            """),
            {
                "artigo_id": artigo_id,
                "etapa": str(evento)[:60],
                "slug": payload["slug"],
                "estado": payload["estado"],
                "detalhes": json.dumps(payload["detalhes"], ensure_ascii=False, default=str),
            },
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
