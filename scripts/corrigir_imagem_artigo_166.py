"""Busca e vincula uma capa de banco ao artigo 166 sem gerar/publicar conteúdo."""
from __future__ import annotations

import hashlib
import io
import os
import sys
import time
from urllib.parse import urlparse

import httpx
from PIL import Image
from sqlalchemy import create_engine, text

ARTICLE_ID = 166
ARTICLE_SLUG = "proteger-agentes-ia-contra-prompt-injection"
SITE_ORIGIN = "https://digitaltech.digital"


def _url_publica_digitaltech(url: str, slug: str = ARTICLE_SLUG) -> str:
    """Converte o fallback GitHub Raw para o caminho público correto no Vercel."""
    parsed = urlparse(str(url or "").strip())
    if parsed.scheme != "https" or not parsed.hostname:
        raise RuntimeError("A URL retornada pela cadeia de imagens não é HTTPS.")

    if parsed.hostname == "raw.githubusercontent.com":
        nome_arquivo = parsed.path.rsplit("/", 1)[-1]
        prefixo = f"{slug}."
        extensao = nome_arquivo.rsplit(".", 1)[-1].lower()
        if not nome_arquivo.startswith(prefixo) or extensao not in {"jpg", "png", "gif", "webp"}:
            raise RuntimeError("O arquivo GitHub Raw não corresponde ao slug/formato do artigo 166.")
        return f"{SITE_ORIGIN}/images/covers/{nome_arquivo}"

    if parsed.hostname in {"digitaltech.digital", "www.digitaltech.digital"}:
        caminho_esperado = f"/images/covers/{slug}."
        extensao = parsed.path.rsplit(".", 1)[-1].lower()
        if not parsed.path.startswith(caminho_esperado) or extensao not in {"jpg", "png", "gif", "webp"}:
            raise RuntimeError("A URL do domínio DigitalTech não aponta para a capa esperada.")
        return url

    raise RuntimeError("A imagem não foi hospedada no domínio de produção DigitalTech.")


def _baixar_imagem_publica(url: str) -> bytes:
    """Baixa e valida um arquivo raster servido publicamente."""
    response = httpx.get(
        url,
        timeout=20,
        follow_redirects=True,
        headers={"User-Agent": "DigitalTechBot/1.0", "Cache-Control": "no-cache"},
    )
    response.raise_for_status()
    content_type = response.headers.get("Content-Type", "").split(";", 1)[0].lower()
    if not content_type.startswith("image/") or not response.content:
        raise RuntimeError(f"Resposta não é uma imagem raster: {content_type or 'Content-Type ausente'}.")
    with Image.open(io.BytesIO(response.content)) as imagem:
        imagem.verify()
    return response.content


def _hash_imagem_publica(url: str) -> str:
    return hashlib.sha256(_baixar_imagem_publica(url)).hexdigest()


def _validar_imagem_publica(url: str, hash_esperado: str | None = None) -> bool:
    """Exige imagem raster válida e, quando fornecido, o mesmo conteúdo do GitHub Raw."""
    try:
        conteudo = _baixar_imagem_publica(url)
        if hash_esperado and hashlib.sha256(conteudo).hexdigest() != hash_esperado:
            print("[Imagem 166] Vercel ainda serve uma versão anterior do asset; aguardando novo deploy.")
            return False
        return True
    except Exception as erro:
        print(f"[Imagem 166] URL ainda não validada: {type(erro).__name__}: {str(erro)[:180]}")
        return False


def main() -> int:
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise RuntimeError("DATABASE_URL não configurada.")
    if not os.getenv("DIGITALTECH_GITHUB_TOKEN"):
        raise RuntimeError("DIGITALTECH_GITHUB_TOKEN não configurado.")
    if os.getenv("GITHUB_OWNER") != "AdminFreitas":
        raise RuntimeError("GITHUB_OWNER não aponta para AdminFreitas.")
    if os.getenv("DIGITALTECH_GITHUB_REPOSITORY") != "digitaltech":
        raise RuntimeError("O destino de hospedagem não é o repositório AdminFreitas/digitaltech.")

    engine = create_engine(
        database_url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 15},
    )
    try:
        with engine.connect() as connection:
            artigo = connection.execute(
                text("""
                    SELECT a.id, a.titulo, a.slug, a.resumo, a.status,
                           a.imagem_url, c.nome AS categoria
                    FROM public.artigos AS a
                    JOIN public.categorias AS c ON c.id = a.categoria_id
                    WHERE a.id = :id AND a.slug = :slug
                """),
                {"id": ARTICLE_ID, "slug": ARTICLE_SLUG},
            ).mappings().one_or_none()

        if not artigo:
            raise RuntimeError("O artigo 166/slug esperado não foi encontrado.")
        if artigo["status"] != "publicado":
            raise RuntimeError("O artigo 166 não está publicado; nenhuma alteração foi feita.")
        if artigo["imagem_url"]:
            if _validar_imagem_publica(str(artigo["imagem_url"])):
                print("[Imagem 166] O artigo já possui uma imagem pública válida; nenhuma alteração necessária.")
                return 0
            raise RuntimeError("O artigo já possui imagem, mas ela não passou na validação; intervenção manual necessária.")

        from services.capa_original_service import criar_capa_artigo

        imagem = criar_capa_artigo(
            slug=ARTICLE_SLUG,
            titulo=str(artigo["titulo"]),
            tema=str(artigo["resumo"] or artigo["titulo"]),
            categoria=str(artigo["categoria"]),
        )
        obrigatorios = (
            "imagem_url",
            "imagem_fonte",
            "imagem_autor",
            "imagem_link",
            "imagem_query",
            "imagem_alt",
        )
        ausentes = [campo for campo in obrigatorios if not str(imagem.get(campo) or "").strip()]
        if ausentes:
            raise RuntimeError("Metadados obrigatórios da imagem ausentes: " + ", ".join(ausentes))

        # Converte o caminho retornado pelo serviço e obtém o hash do arquivo
        # já hospedado no GitHub. O Vercel só é aceito quando serve exatamente
        # os mesmos bytes, evitando validar um asset antigo em cache.
        url_original = str(imagem["imagem_url"]).strip()
        url = _url_publica_digitaltech(url_original)
        extensao = urlparse(url).path.rsplit(".", 1)[-1].lower()
        from services.github_service import url_imagem_capa_github

        url_raw = url_imagem_capa_github(ARTICLE_SLUG, extensao)
        hash_esperado = None
        for tentativa_raw in range(1, 11):
            try:
                hash_esperado = _hash_imagem_publica(url_raw)
                break
            except Exception as erro:
                if tentativa_raw == 10:
                    raise RuntimeError(
                        "O asset foi hospedado no GitHub, mas a versão Raw não pôde ser validada."
                    ) from erro
                time.sleep(3)

        validada = False
        for tentativa in range(1, 37):
            if _validar_imagem_publica(url, hash_esperado=hash_esperado):
                validada = True
                print(f"[Imagem 166] URL de produção validada com hash correspondente na tentativa {tentativa}: {url}")
                break
            if tentativa < 36:
                time.sleep(10)
        if not validada:
            raise RuntimeError("A URL não ficou acessível com o hash esperado no domínio DigitalTech; Neon não foi alterado.")

        with engine.begin() as connection:
            resultado = connection.execute(
                text("""
                    UPDATE public.artigos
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
                      AND imagem_url IS NULL
                """),
                {
                    "id": ARTICLE_ID,
                    "slug": ARTICLE_SLUG,
                    "imagem_url": url,
                    "imagem_autor": imagem["imagem_autor"],
                    "imagem_link": imagem["imagem_link"],
                    "imagem_fonte": imagem["imagem_fonte"],
                    "imagem_query": imagem["imagem_query"],
                    "imagem_alt": imagem["imagem_alt"],
                },
            )
            if resultado.rowcount != 1:
                raise RuntimeError("O artigo mudou durante a operação; atualização cancelada.")
            conferido = connection.execute(
                text("""
                    SELECT id, slug, imagem_url, imagem_autor, imagem_link,
                           imagem_fonte, imagem_query, imagem_alt
                    FROM public.artigos
                    WHERE id = :id AND slug = :slug
                """),
                {"id": ARTICLE_ID, "slug": ARTICLE_SLUG},
            ).mappings().one()
            if conferido["imagem_url"] != url:
                raise RuntimeError("A leitura de conferência não corresponde à URL gravada.")

        print("[Imagem 166] Correção concluída.")
        print(f"URL: {url}")
        print(f"Fonte/licença: {imagem['imagem_fonte']}")
        print(f"Autor: {imagem['imagem_autor']}")
        print(f"Crédito: {imagem['imagem_link']}")
        print(f"Consulta: {imagem['imagem_query']}")
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as erro:
        print(f"[Imagem 166] ERRO: {type(erro).__name__}: {erro}", file=sys.stderr)
        raise SystemExit(1)
