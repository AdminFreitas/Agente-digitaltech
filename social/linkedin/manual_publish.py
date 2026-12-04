"""
Publicação isolada de um único artigo no LinkedIn.
"""
from config.database import SessionLocal
from repositories.social_publication_repository import SocialPublicationRepository
from social.linkedin.config import LINKEDIN_PERSON_URN
from social.linkedin.publisher import publicar_post, ResultadoPublicacaoIndeterminado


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
        url_artigo = f"https://digitaltech.digital/artigos/{artigo['slug']}"

        publicacao_id = repo.reservar_linkedin(
            artigo_id=artigo_id,
            conta_destino=LINKEDIN_PERSON_URN,
            imagem_url=artigo["imagem_url"],
        )
        resultado = publicar_post(
            titulo=artigo["titulo"],
            url=url_artigo,
            resumo=artigo["resumo"] or "",
            conteudo_md=artigo["conteudo_md"] or "",
            imagem_url=artigo["imagem_url"],
            imagem_alt_text=artigo["imagem_alt"] or artigo["titulo"],
        )
        repo.marcar_publicado(
            publicacao_id, resultado["post_id"], resultado["texto"]
        )
        return {
            "ok": True,
            "artigo_id": artigo_id,
            "publicacao_id": publicacao_id,
            "post_id": resultado["post_id"],
            "image_urn": resultado["image_urn"],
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
