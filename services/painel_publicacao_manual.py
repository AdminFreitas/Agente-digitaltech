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
from agents import publisher
from services.daily_publication_limits import (
    LimiteDiarioAtingido, reservar_cota_diaria, atualizar_reserva_cota,
    categoria_cota_por_categoria_id,
)


def _slugify(value: str) -> str:
    value = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode("ascii")
    value = re.sub(r"[^a-zA-Z0-9\s-]", "", value).lower().strip()
    return re.sub(r"[-\s]+", "-", value).strip("-")[:70]


def _corpo_com_h1(conteudo: str, titulo: str = "") -> str:
    """Valida o corpo sem alterar nenhum caractere do Markdown fornecido."""
    if not isinstance(conteudo, str) or not conteudo.strip():
        raise ValueError("O conteúdo não pode estar vazio.")
    return conteudo


def _imagem_manual(slug: str, titulo: str, categoria: str, imagem_url: str | None) -> dict:
    """Valida e armazena somente a imagem fornecida pelo proprietário."""
    import ipaddress
    import socket
    import httpx

    valor = (imagem_url or "").strip()
    if not valor:
        raise ValueError("A publicação manual exige uma capa. Envie o arquivo ou informe uma URL pública de imagem.")

    if valor.startswith("data:image/"):
        match = re.fullmatch(
            r"data:image/(jpeg|jpg|png|gif|webp);base64,([A-Za-z0-9+/=\r\n\t ]+)",
            valor,
            flags=re.IGNORECASE,
        )
        if not match:
            raise ValueError("O arquivo deve ser JPEG, PNG, GIF ou WebP.")
        mime = match.group(1).lower()
        base64_limpo = re.sub(r"\s+", "", match.group(2))
        if len(base64_limpo) > 4 * ((12 * 1024 * 1024 + 2) // 3):
            raise ValueError("A imagem excede o limite de 12 MB.")
        try:
            dados = base64.b64decode(base64_limpo, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("Não foi possível decodificar a imagem enviada.") from exc
        if not dados or len(dados) > 12 * 1024 * 1024:
            raise ValueError("A imagem enviada está vazia ou excede 12 MB.")

        assinaturas = {
            "jpeg": (dados.startswith(b"\xff\xd8\xff"), "jpg"),
            "jpg": (dados.startswith(b"\xff\xd8\xff"), "jpg"),
            "png": (dados.startswith(b"\x89PNG\r\n\x1a\n"), "png"),
            "gif": (dados.startswith((b"GIF87a", b"GIF89a")), "gif"),
            "webp": (len(dados) >= 12 and dados[:4] == b"RIFF" and dados[8:12] == b"WEBP", "webp"),
        }
        valido, extensao = assinaturas[mime]
        if not valido:
            raise ValueError("O conteúdo do arquivo não corresponde ao formato de imagem declarado.")
        url = github_service.publicar_imagem_capa(slug, dados, extensao)
        return {
            "imagem_url": url, "imagem_fonte": "Imagem fornecida pelo proprietário",
            "imagem_query": "Imagem enviada no painel manual", "imagem_alt": titulo,
            "imagem_autor": "Proprietário DigitalTech", "imagem_link": None,
        }

    parsed = urlsplit(valor)
    if (
        parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
        or parsed.port not in (None, 443)
    ):
        raise ValueError("Informe uma URL HTTPS pública de imagem.")
    try:
        enderecos = socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)
        ips = {ipaddress.ip_address(item[4][0]) for item in enderecos}
    except (OSError, ValueError) as exc:
        raise ValueError("Não foi possível validar o endereço público da imagem.") from exc
    if not ips or any(not ip.is_global for ip in ips):
        raise ValueError("A URL da imagem não pode apontar para endereços privados ou locais.")
    try:
        with httpx.Client(timeout=12.0, follow_redirects=False) as client:
            with client.stream("GET", valor, headers={"Range": "bytes=0-11"}) as resposta:
                if resposta.status_code not in (200, 206):
                    raise ValueError("A URL da capa não está publicamente acessível (HTTP inválido).")
                content_type = resposta.headers.get("content-type", "").split(";", 1)[0].lower()
                if content_type not in {"image/jpeg", "image/png", "image/gif", "image/webp"}:
                    raise ValueError("A URL informada não retorna uma imagem JPEG, PNG, GIF ou WebP.")
                tamanho = resposta.headers.get("content-length")
                if tamanho and int(tamanho) > 12 * 1024 * 1024:
                    raise ValueError("A imagem vinculada excede o limite de 12 MB.")
                content_range = resposta.headers.get("content-range", "")
                total = re.search(r"/(\\d+)$", content_range)
                if total and int(total.group(1)) > 12 * 1024 * 1024:
                    raise ValueError("A imagem vinculada excede o limite de 12 MB.")

                amostra = bytearray()
                total_lido = 0
                for bloco in resposta.iter_bytes(chunk_size=64 * 1024):
                    total_lido += len(bloco)
                    if total_lido > 12 * 1024 * 1024:
                        raise ValueError("A imagem vinculada excede o limite de 12 MB.")
                    if len(amostra) < 12:
                        amostra.extend(bloco[:12 - len(amostra)])

                assinaturas_url = {
                    "image/jpeg": bytes(amostra).startswith(bytes.fromhex("ffd8ff")),
                    "image/png": bytes(amostra).startswith(bytes.fromhex("89504e470d0a1a0a")),
                    "image/gif": bytes(amostra).startswith((b"GIF87a", b"GIF89a")),
                    "image/webp": len(amostra) >= 12 and amostra[:4] == b"RIFF" and amostra[8:12] == b"WEBP",
                }
                if not assinaturas_url.get(content_type, False):
                    raise ValueError("O conteúdo da URL não corresponde ao formato de imagem declarado.")
    except httpx.HTTPError as exc:
        raise ValueError("Não foi possível acessar a URL pública da imagem.") from exc
    return {
        "imagem_url": valor, "imagem_fonte": "Imagem fornecida pelo proprietário",
        "imagem_query": "Imagem enviada no painel manual", "imagem_alt": titulo,
        "imagem_autor": "Proprietário DigitalTech", "imagem_link": None,
    }


def _frontmatter_noticia(conteudo: dict, imagem: dict) -> str:
    def q(value):
        return '"' + str(value or "").replace("\\", "\\\\").replace('"', '\\"').replace("\r", "").replace("\n", "\\n") + '"'
    tags = conteudo.get("tags") or []
    linhas = [
        "---",
        f"title: {q(conteudo['titulo'])}",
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
    corpo = conteudo["conteudo_markdown"]
    return "\n".join(linhas) + "\n\n" + corpo + ("" if corpo.endswith("\n") else "\n")


def _valor_registro(registro, *nomes, default=None):
    for nome in nomes:
        try:
            valor = getattr(registro, nome)
        except Exception:
            try:
                valor = registro[nome]
            except Exception:
                continue
        if valor is not None:
            return valor
    return default


def publicar_manual(db, payload: dict, content_id: str | None = None) -> dict:
    tipo = payload.get("tipo", "artigo")
    if tipo not in {"artigo", "noticia"}:
        raise ValueError("Tipo de conteúdo inválido.")

    substituir_conteudo = payload.get("substituir_conteudo") is True
    substituir_imagem = payload.get("substituir_imagem") is True
    registro_existente = None
    repo = None
    ref_id = None

    if content_id:
        tipo_id, raw_id = content_id.split(":", 1) if ":" in content_id else ("artigo", content_id)
        if tipo_id != tipo or not raw_id.isdigit():
            raise ValueError("O tipo do conteúdo não corresponde ao registro informado.")
        ref_id = int(raw_id)
        repo = ArtigoRepository(db) if tipo == "artigo" else NoticiaRepository(db)
        registro_existente = repo.buscar_por_id(ref_id)
        if not registro_existente:
            raise ValueError("Conteúdo não encontrado.")

    publicado = bool(registro_existente and getattr(registro_existente, "status", "") == "publicado")
    if publicado and substituir_conteudo:
        # A substituição integral de um conteúdo publicado é deliberada e deve
        # ser marcada explicitamente pelo proprietário no painel.
        titulo = payload.get("titulo") or ""
        corpo = payload.get("conteudo") or ""
        categoria = payload.get("categoria") or ""
        resumo = payload.get("resumo") or ""
    elif publicado:
        titulo = _valor_registro(registro_existente, "titulo", default="")
        corpo = _valor_registro(registro_existente, "conteudo_md", "conteudo", default="")
        categoria = _valor_registro(registro_existente, "categoria", default=None)
        if not categoria:
            categoria_id_atual = _valor_registro(registro_existente, "categoria_id")
            categoria = db.execute(text("SELECT nome FROM categorias WHERE id=:id"), {"id": categoria_id_atual}).scalar()
        resumo = _valor_registro(registro_existente, "resumo", default="")
    else:
        titulo = payload.get("titulo") or ""
        corpo = payload.get("conteudo") or ""
        categoria = payload.get("categoria") or "Tecnologia"
        resumo = payload.get("resumo") or ""

    if not isinstance(titulo, str) or not titulo.strip() or not isinstance(corpo, str) or not corpo.strip():
        raise ValueError("Título e conteúdo são obrigatórios.")
    corpo_final = _corpo_com_h1(corpo, titulo)

    slug = (
        _valor_registro(registro_existente, "slug", default="")
        if publicado
        else (payload.get("slug") or _valor_registro(registro_existente, "slug", default="") or _slugify(titulo))
    )
    slug = str(slug or "").strip()
    if len(slug) > 70 or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        raise ValueError("Slug inválido. Use letras minúsculas, números e hífens.")

    imagem_atual = _valor_registro(registro_existente, "imagem_url", default=None)
    deve_trocar_imagem = substituir_imagem or (not publicado and bool(payload.get("imagem_url")))
    if publicado and not substituir_imagem:
        imagem = {
            "imagem_url": imagem_atual,
            "imagem_fonte": _valor_registro(registro_existente, "imagem_fonte", default="Imagem fornecida pelo proprietário"),
            "imagem_query": _valor_registro(registro_existente, "imagem_query", default="Imagem existente preservada"),
            "imagem_alt": _valor_registro(registro_existente, "imagem_alt", default=titulo),
            "imagem_autor": _valor_registro(registro_existente, "imagem_autor", default="Proprietário DigitalTech"),
            "imagem_link": _valor_registro(registro_existente, "imagem_link", default=None),
        }
    elif registro_existente and not deve_trocar_imagem:
        imagem = {
            "imagem_url": imagem_atual,
            "imagem_fonte": _valor_registro(registro_existente, "imagem_fonte", default="Imagem fornecida pelo proprietário"),
            "imagem_query": _valor_registro(registro_existente, "imagem_query", default="Imagem existente preservada"),
            "imagem_alt": _valor_registro(registro_existente, "imagem_alt", default=titulo),
            "imagem_autor": _valor_registro(registro_existente, "imagem_autor", default="Proprietário DigitalTech"),
            "imagem_link": _valor_registro(registro_existente, "imagem_link", default=None),
        }
    else:
        imagem = _imagem_manual(slug, titulo, categoria, payload.get("imagem_url"))
    if not imagem.get("imagem_url"):
        raise ValueError("Este conteúdo não possui capa. Envie uma imagem antes de publicar.")

    seo_input = {
        "tipo": tipo, "titulo": titulo, "categoria": categoria, "slug": slug,
        "excerpt": resumo, "conteudo_markdown": corpo_final,
    }
    try:
        seo = otimizar_seo(seo_input)
    except Exception:
        seo = {
            "titulo_seo": titulo[:65],
            "meta_description": (resumo or corpo_final[:155]).strip()[:160],
            "slug_sugestao": slug,
            "keyword_principal": titulo,
            "keywords_secundarias": [], "tags": [],
            "og_titulo": titulo[:90],
            "og_description": (resumo or corpo_final[:190]).strip()[:200],
            "imagem_alt": titulo,
        }

    # SEO pode enriquecer metadados, mas nunca reescreve o título editorial,
    # o Markdown ou o slug canônico fornecido/persistido pelo proprietário.
    titulo_seo = (seo.get("titulo_seo") or titulo).strip()
    tags_combinadas = []
    for tag in list(payload.get("tags") or []) + list(seo.get("tags") or []):
        tag_limpa = str(tag or "").strip()
        if tag_limpa and tag_limpa.casefold() not in {t.casefold() for t in tags_combinadas}:
            tags_combinadas.append(tag_limpa)
    dados_seo = {
        "titulo_seo": titulo_seo,
        "meta_description": (seo.get("meta_description") or resumo or corpo_final[:160]).strip()[:165],
        "tags": tags_combinadas,
        "keyword_principal": seo.get("keyword_principal") or titulo,
        "keywords_secundarias": seo.get("keywords_secundarias") or [],
        "og_titulo": seo.get("og_titulo") or titulo_seo,
        "og_description": seo.get("og_description") or seo.get("meta_description") or resumo,
        "intencao_busca": seo.get("intencao_busca") or ("noticiosa" if tipo == "noticia" else "informacional"),
    }
    excerpt_final = dados_seo["meta_description"] or resumo

    categoria_id = None
    if tipo == "noticia":
        categoria_id = ArtigoRepository(db).buscar_categoria_id(categoria)
        if categoria_id is None:
            raise ValueError(f"Categoria '{categoria}' não existe.")
        categoria_cota = "noticia"
    else:
        categoria_id = ArtigoRepository(db).buscar_categoria_id(categoria)
        if categoria_id is None:
            raise ValueError(f"Categoria '{categoria}' não existe.")
        categoria_cota = categoria_cota_por_categoria_id(db, categoria_id)

    chave_cota = f"manual:{tipo}:{content_id or slug}"
    try:
        reserva_cota_id = reservar_cota_diaria(db, categoria_cota, chave_cota)
    except LimiteDiarioAtingido as exc:
        raise ValueError(str(exc)) from exc

    try:
        if registro_existente:
            atualizacao = {
                "meta_title": titulo_seo,
                "meta_description": dados_seo["meta_description"],
            }
            if not publicado or substituir_conteudo:
                atualizacao.update({
                    "titulo": titulo, "slug": slug, "resumo": excerpt_final,
                    "conteudo_md": corpo_final, "categoria_id": categoria_id,
                })
            if deve_trocar_imagem:
                atualizacao.update({
                    "imagem_url": imagem["imagem_url"], "imagem_alt": imagem.get("imagem_alt"),
                    "imagem_fonte": imagem.get("imagem_fonte"), "imagem_query": imagem.get("imagem_query"),
                    "imagem_autor": imagem.get("imagem_autor"), "imagem_link": imagem.get("imagem_link"),
                })
            repo.atualizar(ref_id, atualizacao)
            if tipo == "noticia" and deve_trocar_imagem:
                db.execute(
                    text("UPDATE imagens SET url=:url, alt=:alt WHERE noticia_id=:id AND principal=true"),
                    {"url": imagem["imagem_url"], "alt": imagem["imagem_alt"], "id": ref_id},
                )
                if not db.execute(
                    text("SELECT 1 FROM imagens WHERE noticia_id=:id AND principal=true"), {"id": ref_id}
                ).first():
                    db.execute(
                        text("INSERT INTO imagens (noticia_id,url,alt,principal) VALUES (:id,:url,:alt,true)"),
                        {"id": ref_id, "url": imagem["imagem_url"], "alt": imagem["imagem_alt"]},
                    )
                db.commit()
        elif tipo == "artigo":
            ref_id = ArtigoRepository(db).criar(
                slug=slug, titulo=titulo, categoria_id=categoria_id,
                resumo=excerpt_final, conteudo_markdown=corpo_final, status="rascunho",
                imagem_url=imagem["imagem_url"], imagem_autor=imagem.get("imagem_autor"),
                imagem_link=imagem.get("imagem_link"), imagem_fonte=imagem.get("imagem_fonte"),
                imagem_query=imagem.get("imagem_query"), imagem_alt=imagem.get("imagem_alt"),
                meta_title=titulo_seo, meta_description=dados_seo["meta_description"],
            )
            repo = ArtigoRepository(db)
        else:
            ref_id = NoticiaRepository(db).criar(
                slug=slug, titulo=titulo, categoria=categoria, resumo=excerpt_final,
                conteudo=corpo_final, status="rascunho", meta_title=titulo_seo,
                meta_description=dados_seo["meta_description"], imagem_url=imagem["imagem_url"],
                imagem_alt=imagem.get("imagem_alt"), imagem_fonte=imagem.get("imagem_fonte"),
                imagem_autor=imagem.get("imagem_autor"), imagem_link=imagem.get("imagem_link"),
                imagem_query=imagem.get("imagem_query"),
            )
            repo = NoticiaRepository(db)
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
            github = publisher.publicar_no_github(artigo_publicacao, imagem, preservar_conteudo_manual=True)
            ArtigoRepository(db).publicar(ref_id)
        else:
            markdown_final = _frontmatter_noticia(artigo_publicacao, imagem)
            github = github_service.publicar_noticia(slug, markdown_final, titulo)
            NoticiaRepository(db).publicar(ref_id)
        atualizar_reserva_cota(db, reserva_cota_id, "published")
        db.commit()
    except Exception:
        try:
            atualizar_reserva_cota(db, reserva_cota_id, "uncertain")
            db.commit()
        except Exception:
            db.rollback()
        raise

    return {
        "ok": True, "id": f"{tipo}:{ref_id}", "tipo": tipo, "titulo": titulo,
        "titulo_seo": titulo_seo, "slug": slug, "status": "publicado",
        "imagem_url": imagem["imagem_url"], "tags": dados_seo["tags"],
        "seo": dados_seo, "github_url": github.get("github_url"),
        "blog_url": github.get("blog_url"),
    }

