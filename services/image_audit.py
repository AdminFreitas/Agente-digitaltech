"""Auditoria opcional do pipeline de imagens.

A auditoria registra eventos quando a tabela está disponível, mas nunca pode
bloquear busca, geração, armazenamento ou publicação de uma imagem.
"""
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
        print(
            "[ImagemAudit] DATABASE_URL indisponível; auditoria ignorada. "
            "O fluxo de imagens continua.",
            flush=True,
        )
        return

    payload = {
        "pipeline": "imagem_artigo",
        "slug": str(slug or "")[:160],
        "estado": str(estado or "")[:40],
        "detalhes": detalhes or {},
    }
    db = None
    try:
        db = SessionLocal()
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
    except Exception as erro:
        if db is not None:
            try:
                db.rollback()
            except Exception:
                pass
        print(
            f"[ImagemAudit] Registro indisponível; publicação não será bloqueada | "
            f"evento={str(evento)[:60]} | tipo={type(erro).__name__}",
            flush=True,
        )
    finally:
        if db is not None:
            try:
                db.close()
            except Exception:
                pass
