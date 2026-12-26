"""Fluxo de publicação manual do proprietário do DigitalTech.

O proprietário controla o conteúdo. O agente SEO sempre processa metadados,
mas revisão editorial/factual automatizada não é executada neste fluxo.
"""
from __future__ import annotations

import base64
import binascii
import re
import unicodedata
from datetime import date
from urllib.parse import urlsplit

from sqlalchemy import text

from agents.seo import otimizar_seo
from repositories.artigo_repository import ArtigoRepository
from repositories.noticia_repository import NoticiaRepository
from services import github_service
from services.capa_original_service import criar_capa_artigo
from agents import publisher
from services.daily_publication_limits import (
    LimiteDiarioAtingido, reservar_cota_diaria, atualizar_reserva_cota,
    categoria_cota_por_categoria_id,
)


def _slugify(value: str) -> str:
    value = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode("ascii")
    value = re.sub(r"[^a-zA-Z0-9\s-]", "", value).lower().strip()
    return re.sub(r"[-\s]+", "-", value).strip("-")[:70]


def _corpo_com_h1(conteudo: str, titulo: str) -> str:
    corpo = (conteudo or "").strip()
    if not corpo:
        raise ValueError("O conteúdo não pode estar vazio.")
    if re.match(r"^#\s+\S", corpo):
        return corpo
    return f"# {titulo.strip()}\n\n{corpo}"


def _imagem_manual(slug: str, titulo: str, categoria: str, imagem_url: str | None) -> dict:
    valor = (imagem_url or "").strip()
    if valor.startswith("data:image/"):
        match = re.fullmatch(r"data:image/(jpeg|jpg|png|gif|webp);base64,([A-Za-z0-9+/=\r\n]+)", valor)
        if not match:
            raise ValueError("O arquivo de imagem enviado não está em um formato de imagem aceito.")
        extensao = "jpg" if match.group(1) in {"jpeg", "jpg"} else match.group(1)
        try:
            dados = base64.b64decode(match.group(2), validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("Não foi possível ler o arquivo de imagem enviado.") from exc
        if not dados or len(dados) > 12 * 1024 * 1024:
            raise ValueError("A imagem enviada está vazia ou excede 12 MB.")
        # Preserva os bytes originais do arquivo enviado; não há substituição
        # nem edição/recompressão da imagem do proprietário.
        url = github_service.publicar_imagem_capa(slug, dados, extensao)
        return {
            "imagem_url": url,
            "imagem_fonte": "Imagem fornecida pelo proprietário",
            "imagem_query": "Imagem enviada no painel manual",
            "imagem_alt": titulo,
            "imagem_autor": "Proprietário DigitalTech",
            "imagem_link": None,
        }
    if valor:
        parsed = urlsplit(valor)
        if parsed.scheme not in {"https", "http"} or not parsed.netloc:
            raise ValueError("Informe uma URL pública de imagem ou envie o arquivo.")
        # URL fornecida pelo proprietário é mantida exatamente como recebida.
        return {
            "imagem_url": valor,
            "imagem_fonte": "Imagem fornecida pelo proprietário",
            "imagem_query": "Imagem enviada no painel manual",
            "imagem_alt": titulo,
            "imagem_autor": "Proprietário DigitalTech",
            "imagem_link": None,
        }
    return criar_capa_artigo(
        slug=slug,
        titulo=titulo,
        tema=titulo,
        categoria=categoria,
    )


def _frontmatter_noticia(conteudo: dict, imagem: dict) -> str:
    def q(value):
        return '"' + str(value or "").replace("\\", "\\\\").replace('"', '\\"').replace("\r", "").replace("\n", "\\n") + '"'
    tags = conteudo.get("tags") or []
    linhas = [
        "---",
        f"title: {q(conteudo.get('titulo_seo') or conteudo['titulo'])}",
        f"slug: {q(conteudo['slug'])}",
        f"category: {q(conteudo['categoria'])}",
        f"description: {q(conteudo.get('meta_description') or conteudo.get('resumo'))}",
        f"date: {q(date.today().isoformat())}",
        f"image: {q(imagem['imagem_url'])}",
        f"imageAlt: {q(imagem.get('imagem_alt') or conteudo['titulo'])}",
    ]
    if tags:
        linhas.append("tags: [" + ", ".join(q(x) for x in tags if str(x).strip()) + "]")
    if conteudo.get("keyword_principal"):
        linhas.append(f"primaryKeyword: {q(conteudo['keyword_principal'])}")
    if conteudo.get("keywords_secundarias"):
        linhas.append("secondaryKeywords: [" + ", ".join(q(x) for x in conteudo["keywords_secundarias"]) + "]")
    if conteudo.get("og_titulo"):
        linhas.append(f"ogTitle: {q(conteudo['og_titulo'])}")
    if conteudo.get("og_description"):
        linhas.append(f"ogDescription: {q(conteudo['og_description'])}")
    if conteudo.get("intencao_busca"):
        linhas.append(f"searchIntent: {q(conteudo['intencao_busca'])}")
    linhas.append("---")
    return "\n".join(linhas) + "\n\n" + conteudo["conteudo_markdown"].strip() + "\n"


def publicar_manual(db, payload: dict, content_id: str | None = None) -> dict:
    tipo = payload.get("tipo", "artigo")
    titulo = (payload.get("titulo") or "").strip()
    corpo = payload.get("conteudo") or ""
    categoria = (payload.get("categoria") or "Tecnologia").strip()
    resumo = payload.get("resumo") or ""
    if tipo not in {"artigo", "noticia"}:
        raise ValueError("Tipo de conteúdo inválido.")
    if not titulo or not corpo.strip():
        raise ValueError("Título e conteúdo são obrigatórios.")

    seo_input = {
        "tipo": tipo,
        "titulo": titulo,
        "categoria": categoria,
        "slug": payload.get("slug") or _slugify(titulo),
        "excerpt": resumo,
        "conteudo_markdown": corpo,
    }
    # SEO é obrigatório no fluxo manual. O otimizador já possui fallbacks
    # próprios; o fallback abaixo mantém metadados mínimos se o serviço LLM
    # estiver indisponível, sem reprovar o conteúdo do proprietário.
    try:
        seo = otimizar_seo(seo_input)
    except Exception:
        seo = {
            "titulo_seo": titulo[:65],
            "meta_description": (resumo or corpo[:155]).strip()[:160],
            "slug_sugestao": _slugify(titulo),
            "keyword_principal": titulo,
            "keywords_secundarias": [],
            "tags": [],
            "og_titulo": titulo[:90],
            "og_description": (resumo or corpo[:190]).strip()[:200],
            "imagem_alt": titulo,
        }
    titulo_seo = (seo.get("titulo_seo") or titulo).strip()
    slug = _slugify(seo.get("slug_sugestao") or titulo_seo or titulo)
    if not slug:
        slug = _slugify(titulo)
    # Em conteúdo já publicado, preservar a URL canônica existente para não
    # quebrar links indexados; a otimização do slug ocorre na primeira publicação.
    if content_id:
        tipo_existente, raw_existente = content_id.split(":", 1) if ":" in content_id else ("artigo", content_id)
        if raw_existente.isdigit() and tipo_existente == tipo:
            registro_existente = (
                ArtigoRepository(db).buscar_por_id(int(raw_existente))
                if tipo == "artigo"
                else NoticiaRepository(db).buscar_por_id(int(raw_existente))
            )
            if registro_existente and getattr(registro_existente, "status", "") == "publicado":
                slug = registro_existente.slug
    corpo_final = _corpo_com_h1(corpo, titulo)

    imagem = _imagem_manual(
        slug=slug,
        titulo=titulo,
        categoria=categoria,
        imagem_url=payload.get("imagem_url"),
    )
    # Imagem enviada pelo proprietário não é submetida a reprovação editorial
    # nem substituída. O alt é metadado SEO, não altera o arquivo original.
    if not imagem.get("imagem_alt"):
        imagem["imagem_alt"] = seo.get("imagem_alt") or titulo
    else:
        imagem["imagem_alt"] = seo.get("imagem_alt") or imagem["imagem_alt"]

    tags_combinadas = []
    for tag in list(payload.get("tags") or []) + list(seo.get("tags") or []):
        tag_limpa = str(tag or "").strip()
        if tag_limpa and tag_limpa.casefold() not in {t.casefold() for t in tags_combinadas}:
            tags_combinadas.append(tag_limpa)
    dados_seo = {
        "titulo_seo": titulo_seo,
        "meta_description": (seo.get("meta_description") or resumo or corpo[:160]).strip()[:165],
        "tags": tags_combinadas,
        "keyword_principal": seo.get("keyword_principal") or titulo,
        "keywords_secundarias": seo.get("keywords_secundarias") or [],
        "og_titulo": seo.get("og_titulo") or titulo_seo,
        "og_description": seo.get("og_description") or seo.get("meta_description") or resumo,
        "intencao_busca": seo.get("intencao_busca") or ("noticiosa" if tipo == "noticia" else "informacional"),
    }
    excerpt_final = dados_seo["meta_description"] or resumo

    if tipo == "noticia":
        categoria_cota = "noticia"
    else:
        categoria_id_cota = ArtigoRepository(db).buscar_categoria_id(categoria)
        if categoria_id_cota is None:
            raise ValueError(f"Categoria '{categoria}' não existe.")
        categoria_cota = categoria_cota_por_categoria_id(db, categoria_id_cota)
    chave_cota = f"manual:{tipo}:{content_id or slug}"
    try:
        reserva_cota_id = reservar_cota_diaria(db, categoria_cota, chave_cota)
    except LimiteDiarioAtingido as exc:
        raise ValueError(str(exc)) from exc

    try:
        if content_id:
            tipo_id, raw_id = content_id.split(":", 1) if ":" in content_id else ("artigo", content_id)
            if tipo_id != tipo or not raw_id.isdigit():
                raise ValueError("O tipo do conteúdo não corresponde ao registro informado.")
            ref_id = int(raw_id)
            if tipo == "artigo":
                repo = ArtigoRepository(db)
                atual = repo.buscar_por_id(ref_id)
                if not atual:
                    raise ValueError("Artigo não encontrado.")
                categoria_id = repo.buscar_categoria_id(categoria)
                if categoria_id is None:
                    raise ValueError(f"Categoria '{categoria}' não existe.")
                repo.atualizar(ref_id, {
                    "titulo": titulo, "slug": slug, "resumo": excerpt_final,
                    "conteudo_md": corpo_final, "categoria_id": categoria_id,
                    "imagem_url": imagem["imagem_url"], "imagem_alt": imagem.get("imagem_alt"),
                    "imagem_fonte": imagem.get("imagem_fonte"), "imagem_query": imagem.get("imagem_query"),
                    "imagem_autor": imagem.get("imagem_autor"), "imagem_link": imagem.get("imagem_link"),
                    "meta_title": titulo_seo, "meta_description": dados_seo["meta_description"],
                })
            else:
                repo = NoticiaRepository(db)
                atual = repo.buscar_por_id(ref_id)
                if not atual:
                    raise ValueError("Notícia não encontrada.")
                categoria_id = ArtigoRepository(db).buscar_categoria_id(categoria)
                if categoria_id is None:
                    raise ValueError(f"Categoria '{categoria}' não existe.")
                repo.atualizar(ref_id, {
                    "titulo": titulo, "slug": slug, "resumo": excerpt_final,
                    "conteudo_md": corpo_final, "categoria_id": categoria_id,
                    "meta_title": titulo_seo, "meta_description": dados_seo["meta_description"],
                    "imagem_url": imagem["imagem_url"], "imagem_alt": imagem.get("imagem_alt"),
                    "imagem_fonte": imagem.get("imagem_fonte"), "imagem_query": imagem.get("imagem_query"),
                    "imagem_autor": imagem.get("imagem_autor"), "imagem_link": imagem.get("imagem_link"),
                })
                db.execute(text("UPDATE imagens SET url=:url, alt=:alt WHERE noticia_id=:id AND principal=true"),
                           {"url": imagem["imagem_url"], "alt": imagem["imagem_alt"], "id": ref_id})
                if not db.execute(text("SELECT 1 FROM imagens WHERE noticia_id=:id AND principal=true"), {"id": ref_id}).first():
                    db.execute(text("INSERT INTO imagens (noticia_id,url,alt,principal) VALUES (:id,:url,:alt,true)"),
                               {"id": ref_id, "url": imagem["imagem_url"], "alt": imagem["imagem_alt"]})
                db.commit()
        else:
            if tipo == "artigo":
                repo = ArtigoRepository(db)
                categoria_id = repo.buscar_categoria_id(categoria)
                if categoria_id is None:
                    raise ValueError(f"Categoria '{categoria}' não existe.")
                ref_id = repo.criar(
                    slug=slug, titulo=titulo, categoria_id=categoria_id,
                    resumo=excerpt_final, conteudo_markdown=corpo_final,
                    status="rascunho", imagem_url=imagem["imagem_url"],
                    imagem_autor=imagem.get("imagem_autor"), imagem_link=imagem.get("imagem_link"),
                    imagem_fonte=imagem.get("imagem_fonte"), imagem_query=imagem.get("imagem_query"),
                    imagem_alt=imagem.get("imagem_alt"), meta_title=titulo_seo,
                    meta_description=dados_seo["meta_description"],
                )
            else:
                repo = NoticiaRepository(db)
                ref_id = repo.criar(
                    slug=slug, titulo=titulo, categoria=categoria, resumo=excerpt_final,
                    conteudo=corpo_final, status="rascunho", meta_title=titulo_seo,
                    meta_description=dados_seo["meta_description"], imagem_url=imagem["imagem_url"],
                    imagem_alt=imagem.get("imagem_alt"), imagem_fonte=imagem.get("imagem_fonte"),
                    imagem_autor=imagem.get("imagem_autor"), imagem_link=imagem.get("imagem_link"),
                    imagem_query=imagem.get("imagem_query"),
                )
    except Exception:
        try:
            atualizar_reserva_cota(db, reserva_cota_id, "released")
            db.commit()
        except Exception:
            db.rollback()
        raise

    artigo_publicacao = {
        "titulo": titulo, "titulo_seo": titulo_seo, "slug": slug,
        "categoria": categoria, "excerpt": excerpt_final,
        "conteudo_markdown": corpo_final, "data": date.today().isoformat(),
        "tags": dados_seo["tags"], "meta_description": dados_seo["meta_description"],
        "og_titulo": dados_seo["og_titulo"], "og_description": dados_seo["og_description"],
        "keyword_principal": dados_seo["keyword_principal"],
        "keywords_secundarias": dados_seo["keywords_secundarias"],
    }
    try:
        if tipo == "artigo":
            github = publisher.publicar_no_github(artigo_publicacao, imagem)
            ArtigoRepository(db).publicar(ref_id)
        else:
            markdown_final = _frontmatter_noticia(artigo_publicacao, imagem)
            github = github_service.publicar_noticia(slug, markdown_final, titulo_seo)
            NoticiaRepository(db).publicar(ref_id)
        atualizar_reserva_cota(db, reserva_cota_id, "published")
        db.commit()
    except Exception:
        # Após a chamada externa, qualquer falha de confirmação é conservadora:
        # a publicação pode ter sido aceita e a cota não deve ser liberada.
        try:
            atualizar_reserva_cota(db, reserva_cota_id, "uncertain")
            db.commit()
        except Exception:
            db.rollback()
        raise

    return {
        "ok": True, "id": f"{tipo}:{ref_id}", "tipo": tipo,
        "titulo": titulo, "titulo_seo": titulo_seo, "slug": slug,
        "status": "publicado", "imagem_url": imagem["imagem_url"],
        "tags": dados_seo["tags"], "seo": dados_seo,
        "github_url": github.get("github_url"), "blog_url": github.get("blog_url"),
    }
