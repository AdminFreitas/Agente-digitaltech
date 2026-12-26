"""Backfill controlado das notícias publicadas sem capa; não cria nem publica conteúdo."""
from __future__ import annotations

import os
import sys
import time
from urllib.parse import urlparse

from sqlalchemy import create_engine, text

NEWS_IDS = (382, 209, 89, 38, 31, 2, 1)


def main() -> int:
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise RuntimeError("DATABASE_URL não configurada.")
    if not os.getenv("DIGITALTECH_GITHUB_TOKEN"):
        raise RuntimeError("DIGITALTECH_GITHUB_TOKEN não configurado.")
    if os.getenv("GITHUB_OWNER") != "AdminFreitas":
        raise RuntimeError("GITHUB_OWNER não aponta para AdminFreitas.")
    if os.getenv("DIGITALTECH_GITHUB_REPOSITORY") != "digitaltech":
        raise RuntimeError("O destino de hospedagem não é AdminFreitas/digitaltech.")

    from services.capa_original_service import criar_capa_artigo
    from services.github_service import url_imagem_capa_github
    from services.image_audit import registrar_evento_imagem
    from scripts.corrigir_imagem_artigo_166 import (
        SITE_ORIGIN,
        _baixar_imagem_publica,
        _hash_imagem_publica,
        _url_publica_digitaltech,
        _validar_imagem_publica,
    )

    engine = create_engine(
        database_url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 15},
    )
    try:
        ids_sql = ",".join(str(int(value)) for value in NEWS_IDS)
        with engine.connect() as connection:
            noticias = connection.execute(
                text(f"""
                    SELECT n.id, n.titulo, n.slug, n.resumo, n.status,
                           n.imagem_url, n.imagem_autor, n.imagem_fonte, n.imagem_alt,
                           c.nome AS categoria
                    FROM public.noticias AS n
                    JOIN public.categorias AS c ON c.id = n.categoria_id
                    WHERE n.id IN ({ids_sql})
                    ORDER BY n.id DESC
                """)
            ).mappings().all()

        por_id = {int(row["id"]): row for row in noticias}
        ausentes = [identificador for identificador in NEWS_IDS if identificador not in por_id]
        if ausentes:
            raise RuntimeError("Notícias não encontradas: " + ", ".join(map(str, ausentes)))

        autores_sem_atribuicao = {
            "", "autor não informado", "autor nao informado", "unknown",
            "unknown author", "unknown creator", "not stated", "not provided",
            "not available", "not specified", "anonymous", "no author", "n/a",
        }
        pendentes = []
        for row in noticias:
            if row["status"] != "publicado":
                continue
            imagem_atual = str(row["imagem_url"] or "").strip()
            autor_atual = str(row["imagem_autor"] or "").strip().casefold()
            fonte_atual = str(row["imagem_fonte"] or "").casefold()
            precisa_substituir_cc_by_sem_autor = (
                bool(imagem_atual)
                and "wikimedia commons" in fonte_atual
                and "cc by" in fonte_atual
                and autor_atual in autores_sem_atribuicao
            )
            resumo_atual = str(row["resumo"] or "").casefold()
            alt_atual = str(row["imagem_alt"] or "").casefold()
            precisa_substituir_rivian = (
                "rivian" in str(row["slug"]).casefold()
                and "bicicleta" in resumo_atual
                and any(termo in alt_atual for termo in ("truck", "pickup", "caminhonete"))
            )
            if not imagem_atual or precisa_substituir_cc_by_sem_autor or precisa_substituir_rivian:
                pendentes.append(row)
        if not pendentes:
            print("[Notícias] Os sete registros já possuem imagem ou não estão publicados.")
            return 0

        preparados = []
        falhas = []
        for noticia in pendentes:
            identificador = int(noticia["id"])
            slug = str(noticia["slug"])
            try:
                imagem = criar_capa_artigo(
                    slug=slug,
                    titulo=str(noticia["titulo"]),
                    tema=str(noticia["resumo"] or noticia["titulo"]),
                    categoria=str(noticia["categoria"]),
                )
                obrigatorios = (
                    "imagem_url", "imagem_fonte", "imagem_autor",
                    "imagem_link", "imagem_query", "imagem_alt",
                )
                faltantes = [
                    campo for campo in obrigatorios
                    if not str(imagem.get(campo) or "").strip()
                ]
                if faltantes:
                    raise RuntimeError("Metadados ausentes: " + ", ".join(faltantes))

                url = _url_publica_digitaltech(str(imagem["imagem_url"]).strip(), slug=slug)
                extensao = urlparse(url).path.rsplit(".", 1)[-1].lower()
                raw_url = url_imagem_capa_github(slug, extensao)
                hash_raw = None
                for tentativa in range(1, 11):
                    try:
                        hash_raw = _hash_imagem_publica(raw_url)
                        break
                    except Exception as erro:
                        if tentativa == 10:
                            raise RuntimeError("Asset Raw não validado no GitHub.") from erro
                        time.sleep(3)

                fonte = str(imagem["imagem_fonte"]).strip()
                if len(fonte) > 50:
                    raise RuntimeError(
                        f"Origem excede o limite de 50 caracteres do banco: {len(fonte)}."
                    )
                preparados.append({
                    "id": identificador,
                    "slug": slug,
                    "url": url,
                    "raw_url": raw_url,
                    "hash": hash_raw,
                    "imagem_autor": str(imagem["imagem_autor"]).strip(),
                    "imagem_link": str(imagem["imagem_link"]).strip(),
                    "imagem_fonte": fonte,
                    "imagem_fonte_detalhe": str(imagem.get("imagem_fonte_detalhe") or fonte),
                    "imagem_licenca": str(imagem.get("imagem_licenca") or ""),
                    "imagem_licenca_url": str(imagem.get("imagem_licenca_url") or ""),
                    "imagem_query": str(imagem["imagem_query"]).strip()[:255],
                    "imagem_alt": str(imagem["imagem_alt"]).strip()[:255],
                })
                print(
                    f"[Notícias] Imagem licenciada hospedada | id={identificador} "
                    f"| fonte={fonte} | autor={imagem['imagem_autor']}"
                )
            except Exception as erro:
                falhas.append((identificador, str(erro)[:500]))
                print(
                    f"[Notícias] Busca bloqueada | id={identificador} "
                    f"| erro={type(erro).__name__}: {str(erro)[:400]}"
                )

        if not preparados:
            print("[Notícias] Nenhuma imagem aprovada; banco não alterado.")
            return 0

        # Todos os arquivos já foram commitados no repositório do site.
        # O deploy Vercel deve servir os mesmos bytes antes da gravação no Neon.
        pendentes_vercel = {item["id"]: item for item in preparados}
        for tentativa in range(1, 37):
            for identificador, item in list(pendentes_vercel.items()):
                if _validar_imagem_publica(item["url"], hash_esperado=item["hash"]):
                    print(
                        f"[Notícias] Vercel validado com hash correspondente "
                        f"| id={identificador} | tentativa={tentativa}"
                    )
                    del pendentes_vercel[identificador]
            if not pendentes_vercel:
                break
            if tentativa < 36:
                time.sleep(10)

        if pendentes_vercel:
            ids_nao_validados = ", ".join(map(str, sorted(pendentes_vercel)))
            raise RuntimeError(
                "O Vercel não serviu os hashes atuais para as notícias: "
                + ids_nao_validados
                + ". Neon não foi alterado para esses registros."
            )

        atualizadas = []
        with engine.begin() as connection:
            for item in preparados:
                resultado = connection.execute(
                    text("""
                        UPDATE public.noticias
                        SET imagem_url = :imagem_url,
                            imagem_autor = :imagem_autor,
                            imagem_link = :imagem_link,
                            imagem_fonte = :imagem_fonte,
                            imagem_query = :imagem_query,
                            imagem_alt = :imagem_alt,
                            atualizado_em = NOW()
                        WHERE id = :id
                          AND slug = :slug
                          AND status = 'publicado'
                          AND (
                            imagem_url IS NULL
                            OR (
                              imagem_fonte ILIKE 'Wikimedia Commons%CC BY%'
                              AND lower(coalesce(imagem_autor, '')) IN (
                                'autor não informado', 'autor nao informado', 'unknown',
                                'unknown author', 'unknown creator', 'not stated',
                                'not provided', 'not available', 'not specified',
                                'anonymous', 'no author', 'n/a'
                              )
                            )
                            OR (
                              slug LIKE 'rivian-%'
                              AND imagem_alt ILIKE '%truck%'
                              AND imagem_alt ILIKE '%pickup%'
                            )
                            OR (
                              slug LIKE 'rivian-%'
                              AND imagem_alt ILIKE '%truck%'
                              AND imagem_alt ILIKE '%pickup%'
                            )
                          )
                    """),
                    {
                        "id": item["id"],
                        "slug": item["slug"],
                        "imagem_url": item["url"],
                        "imagem_autor": item["imagem_autor"],
                        "imagem_link": item["imagem_link"],
                        "imagem_fonte": item["imagem_fonte"],
                        "imagem_query": item["imagem_query"],
                        "imagem_alt": item["imagem_alt"],
                    },
                )
                if resultado.rowcount == 1:
                    atualizadas.append(item["id"])
                else:
                    raise RuntimeError(
                        f"Notícia {item['id']} mudou durante a operação; transação cancelada."
                    )

        for item in preparados:
            if item["id"] in atualizadas:
                registrar_evento_imagem(
                    "capa_vinculada_noticia",
                    item["slug"],
                    "sucesso",
                    {
                        "noticia_id": item["id"],
                        "imagem_url": item["url"],
                        "fonte": item["imagem_fonte_detalhe"],
                        "fonte_coluna": item["imagem_fonte"],
                        "autor": item["imagem_autor"],
                        "credito_url": item["imagem_link"],
                        "licenca": item["imagem_licenca"],
                        "licenca_url": item["imagem_licenca_url"],
                        "validacao": "HTTP 200; raster válido; hash igual ao GitHub Raw",
                    },
                )

        print(
            f"[Notícias] Imagens vinculadas: {len(atualizadas)} "
            f"| IDs={','.join(map(str, atualizadas))}"
        )
        if falhas:
            print("[Notícias] Registros ainda sem imagem: " + ", ".join(
                f"{identificador} ({motivo})" for identificador, motivo in falhas
            ))
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as erro:
        print(f"[Notícias] ERRO: {type(erro).__name__}: {erro}", file=sys.stderr)
        raise SystemExit(1)
