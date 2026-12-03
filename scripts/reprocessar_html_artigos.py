"""Regera o HTML dos artigos publicados usando o renderer Markdown oficial do agente."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import text

from config.database import SessionLocal
from agents.editor import _normalizar_markdown_escapado, _remover_marcadores_imagem
from repositories.artigo_repository import _renderizar_markdown


def main() -> None:
    if SessionLocal is None:
        raise RuntimeError("DATABASE_URL não configurada.")

    atualizados = 0
    with SessionLocal() as db:
        rows = db.execute(
            text(
                "SELECT id, conteudo_md, conteudo_html "
                "FROM artigos "
                "WHERE status = 'publicado' AND conteudo_md IS NOT NULL"
            )
        ).fetchall()

        for row in rows:
            markdown = _normalizar_markdown_escapado(row.conteudo_md)
            markdown = _remover_marcadores_imagem(markdown)
            html = _renderizar_markdown(markdown)
            if markdown == (row.conteudo_md or "") and html == (row.conteudo_html or ""):
                continue
            db.execute(
                text("UPDATE artigos SET conteudo_md = :markdown, conteudo_html = :html WHERE id = :id"),
                {"markdown": markdown, "html": html, "id": row.id},
            )
            atualizados += 1

        db.commit()

    print(f"Artigos publicados verificados: {len(rows)}")
    print(f"HTML corrigido em: {atualizados}")


if __name__ == "__main__":
    main()
