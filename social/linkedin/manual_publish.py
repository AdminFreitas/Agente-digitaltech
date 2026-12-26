"""
Publicação de um único artigo já publicado no LinkedIn.
A cópia social e o link rastreável são montados a partir do artigo do Neon.
"""
from urllib.parse import urlencode, quote
import time

import httpx

from config.database import SessionLocal
from repositories.social_publication_repository import SocialPublicationRepository
from social.linkedin.config import LINKEDIN_PERSON_URN
from social.linkedin.publisher import publicar_post, ResultadoPublicacaoIndeterminado
from agents.idioma import validar_texto_pt_br
from services.github_service import artigo_existe


def _titulo_publicacao(artigo: dict) -> str:
    """Usa o H1 somente quando estiver em português; senão, usa o título do banco."""
    for linha in (artigo.get("conteudo_md") or "").splitlines():
        if linha.startswith("# "):
            candidato = linha[2:].strip()
            try:
                validar_texto_pt_br(candidato, campo="título do artigo")
                return candidato
            except ValueError:
                break
    return artigo["titulo"].strip().rstrip(".")


def _texto_social(artigo: dict) -> str:
    """Não duplica a introdução: o resumo editorial já é enviado separadamente."""
    return ""


def _verificar_pagina_artigo(url: str, tentativas: int = 6) -> None:
    """Aguarda a página pública após o commit no GitHub/Vercel."""
    diagnosticos = []
    for tentativa in range(max(1, int(tentativas))):
        try:
            resposta = httpx.get(
                url,
                timeout=10,
                follow_redirects=True,
                headers={"User-Agent": "DigitalTechBot/1.0"},
            )
            if resposta.status_code == 200:
                return
            diagnosticos.append(f"HTTP {resposta.status_code}")
        except httpx.HTTPError as erro:
            diagnosticos.append(type(erro).__name__)
        if tentativa < tentativas - 1:
            time.sleep(10)
    raise RuntimeError(
        "A página do artigo ainda não respondeu HTTP 200; distribuição social "
        "bloqueada para evitar link quebrado. " + ", ".join(diagnosticos[-3:])
    )


def publicar_artigo_no_linkedin(artigo_id: int) -> dict:
    if not isinstance(artigo_id, int) or artigo_id <= 0:
        raise ValueError("Informe um artigo_id inteiro e positivo.")
    if not LINKEDIN_PERSON_URN:
        raise RuntimeError("LINKEDIN_PERSON_URN não configurado.")
    if SessionLocal is None:
        raise RuntimeError("DATABASE_URL não configurado.")

    db = SessionLocal()
    repo = SocialPublicationRepository(db)
    publicacao_id = None
    publicacao_externa_confirmada = False
    try:
        artigo = repo.buscar_artigo(artigo_id)
        if not artigo:
            raise ValueError(
                f"Artigo {artigo_id} não encontrado ou ainda não está publicado."
            )
        if not artigo["slug"]:
            raise ValueError("O artigo precisa ter slug para publicação no LinkedIn.")
        if not artigo_existe(artigo["slug"]):
            raise RuntimeError(
                "Artigo ainda não está publicado em content/artigos no repositório DigitalTech; "
                "distribuição no LinkedIn bloqueada para evitar link quebrado."
            )
        url_base = f"https://digitaltech.digital/artigos/{artigo['slug']}"
        _verificar_pagina_artigo(url_base)
        parametros = urlencode({
            "utm_source": "linkedin",
            "utm_medium": "organic_social",
            "utm_campaign": f"artigo_{artigo_id}",
            "utm_content": "post_imagem" if artigo["imagem_url"] else "post_texto",
        })
        url_artigo = f"{url_base}?{parametros}"

        titulo = _titulo_publicacao(artigo)
        validar_texto_pt_br(titulo, campo="título da publicação")
        validar_texto_pt_br(artigo["resumo"] or "", campo="resumo da publicação")
        imagem_alt = artigo["imagem_alt"] or titulo
        try:
            validar_texto_pt_br(imagem_alt, campo="texto alternativo da imagem")
        except ValueError:
            imagem_alt = titulo

        publicacao_id = repo.reservar_linkedin(
            artigo_id=artigo_id,
            conta_destino=LINKEDIN_PERSON_URN,
            imagem_url=artigo["imagem_url"] or None,
            url_com_utm=url_artigo,
        )

        resultado = publicar_post(
            titulo=titulo,
            url=url_artigo,
            resumo=artigo["resumo"] or "",
            conteudo_md=_texto_social(artigo),
            imagem_url=artigo["imagem_url"] or None,
            imagem_alt_text=imagem_alt,
            audit_slug=artigo["slug"],
            audit_article_id=artigo_id,
        )
        # O retorno de publicar_post representa confirmação da API externa.
        # Falhas locais posteriores devem manter a reserva consumida.
        publicacao_externa_confirmada = True
        post_url = (
            "https://www.linkedin.com/feed/update/"
            + quote(resultado["post_id"], safe=":")
        )
        repo.marcar_publicado(
            publicacao_id, resultado["post_id"], resultado["texto"], post_url
        )
        return {
            "ok": True,
            "artigo_id": artigo_id,
            "titulo": titulo,
            "publicacao_id": publicacao_id,
            "post_id": resultado["post_id"],
            "post_url": post_url,
            "image_urn": resultado.get("image_urn"),
            "formato": "imagem" if resultado.get("image_urn") else "texto",
            "artigo_url": url_artigo,
        }
    except ResultadoPublicacaoIndeterminado as erro:
        if publicacao_id is not None:
            repo.marcar_requer_conferencia(publicacao_id, str(erro))
        raise
    except Exception as erro:
        if publicacao_id is not None:
            if publicacao_externa_confirmada:
                # Descarta eventual transação de persistência que falhou. Se a
                # atualização seguinte também falhar, "enviando" permanece no
                # banco e continua consumindo a cota global.
                try:
                    db.rollback()
                except Exception:
                    pass
                repo.marcar_requer_conferencia(
                    publicacao_id,
                    f"API externa confirmou; persistência local pendente: {erro}",
                )
            else:
                repo.marcar_erro(publicacao_id, str(erro))
        raise
    finally:
        db.close()
