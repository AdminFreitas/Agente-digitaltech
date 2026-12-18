"""Preenche a oferta contextual dos artigos antigos (oferta_id IS NULL).

Uso (da raiz do repositorio):
    python -m scripts.backfill_ofertas --limite 20          # so keywords (rapido)
    python -m scripts.backfill_ofertas --llm --limite 5     # com Ollama (lento em CPU)

Requer: DATABASE_URL no .env/ambiente e `pip install psycopg2-binary`.
Se voce usa psycopg 3, troque o import e o adaptador Json.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys

import psycopg2
from psycopg2.extras import Json

from vendedor import carregar_catalogo, selecionar_oferta

LOGGER = logging.getLogger("backfill")
TABELA = "artigos"  # fixa no codigo: nome de tabela nao pode vir de input externo


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--llm", action="store_true", help="usa o Ollama (padrao: keywords)")
    ap.add_argument("--limite", type=int, default=50, help="max. de artigos por execucao")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        LOGGER.error("Defina DATABASE_URL.")
        return 1

    ofertas = carregar_catalogo()
    atualizados = 0
    with psycopg2.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            f"SELECT id, titulo, slug, conteudo_md FROM {TABELA} "  # noqa: S608
            "WHERE oferta_id IS NULL ORDER BY id DESC LIMIT %s",
            (args.limite,),
        )
        pendentes = cur.fetchall()
        for artigo_id, titulo, slug, conteudo in pendentes:
            oferta = selecionar_oferta(
                titulo, conteudo or "", slug or "", usar_llm=args.llm, ofertas=ofertas
            )
            cur.execute(
                f"UPDATE {TABELA} SET oferta_contextual = %s, oferta_id = %s, "  # noqa: S608
                "oferta_atualizada_em = NOW() WHERE id = %s",
                (Json(oferta), oferta["oferta_id"], artigo_id),
            )
            atualizados += 1
        # o 'with conn' faz commit ao sair sem erro (ou rollback se falhar)
    LOGGER.info("%d artigos atualizados.", atualizados)
    return 0


if __name__ == "__main__":
    sys.exit(main())
