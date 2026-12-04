"""
Publicação isolada de um único artigo já publicado no LinkedIn.
A cópia social e o link rastreável são montados a partir do artigo do Neon.
"""
from urllib.parse import urlencode, quote

from config.database import SessionLocal
from repositories.social_publication_repository import SocialPublicationRepository
from social.linkedin.config import LINKEDIN_PERSON_URN
from social.linkedin.publisher import publicar_post, ResultadoPublicacaoIndeterminado


SLUG_ARTIGO_INICIAL = (
    "automatizando-a-remocao-de-recursos-orfaos-na-aws-com-lambda-eventbridge-e-tags"
)


def _titulo_publicacao(artigo: dict) -> str:
    """Prefere o H1 editorial quando o título de banco foi truncado."""
    for linha in (artigo.get("conteudo_md") or "").splitlines():
        if linha.startswith("# "):
            return linha[2:].strip()
    return artigo["titulo"].strip().rstrip(".")


def _texto_social(artigo: dict) -> str:
    """Adaptação editorial do artigo para o primeiro post nativo."""
    if artigo["slug"] == SLUG_ARTIGO_INICIAL:
        return (
            "Uma conta AWS pode continuar cobrando por recursos que já perderam sua utilidade.\n\n"
            "Neste guia do DigitalTech, mostramos como padronizar tags de ciclo de vida "
            "(Owner e TTL), validar dependências e combinar AWS Lambda com EventBridge "
            "para identificar e remover recursos órfãos com critérios claros.\n\n"
            "Esse controle ajuda a reduzir desperdício e manter a infraestrutura organizada. "
            "A validação das dependências vem antes de qualquer remoção.\n\n"
            "Como sua equipe identifica e trata recursos esquecidos na nuvem?\n\n"
            "Acesse o DigitalTech para explorar outros guias práticos de tecnologia e siga "
            "o perfil para acompanhar as próximas publicações.\n\n"
            "#AWS #CloudComputing #FinOps"
        )

    # Para artigos futuros, mantém o conteúdo editorial original como fonte.
    return artigo.get("conteudo_md") or artigo.get("resumo") or ""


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
    try:
        artigo = repo.buscar_artigo(artigo_id)
        if not artigo:
            raise ValueError(
                f"Artigo {artigo_id} não encontrado ou ainda não está publicado."
            )
        if not artigo["slug"] or not artigo["imagem_url"]:
            raise ValueError("O artigo precisa ter slug e imagem de destaque.")

        url_base = f"https://digitaltech.digital/artigos/{artigo['slug']}"
        parametros = urlencode({
            "utm_source": "linkedin",
            "utm_medium": "organic_social",
            "utm_campaign": f"artigo_{artigo_id}",
            "utm_content": "post_imagem",
        })
        url_artigo = f"{url_base}?{parametros}"

        publicacao_id = repo.reservar_linkedin(
            artigo_id=artigo_id,
            conta_destino=LINKEDIN_PERSON_URN,
            imagem_url=artigo["imagem_url"],
            url_com_utm=url_artigo,
        )

        titulo = _titulo_publicacao(artigo)
        resultado = publicar_post(
            titulo=titulo,
            url=url_artigo,
            resumo=artigo["resumo"] or "",
            conteudo_md=_texto_social(artigo),
            imagem_url=artigo["imagem_url"],
            imagem_alt_text=artigo["imagem_alt"] or titulo,
        )
        repo.marcar_publicado(
            publicacao_id, resultado["post_id"], resultado["texto"]
        )

        post_url = (
            "https://www.linkedin.com/feed/update/"
            + quote(resultado["post_id"], safe=":")
        )
        return {
            "ok": True,
            "artigo_id": artigo_id,
            "titulo": titulo,
            "publicacao_id": publicacao_id,
            "post_id": resultado["post_id"],
            "post_url": post_url,
            "image_urn": resultado["image_urn"],
            "artigo_url": url_artigo,
        }
    except ResultadoPublicacaoIndeterminado as erro:
        if publicacao_id is not None:
            repo.marcar_requer_conferencia(publicacao_id, str(erro))
        raise
    except Exception as erro:
        if publicacao_id is not None:
            repo.marcar_erro(publicacao_id, str(erro))
        raise
    finally:
        db.close()
