"""Orquestra publicação Meta usando a persistência social única do Neon."""
from urllib.parse import urlencode
import os
from config.database import SessionLocal
from repositories.social_publication_repository import SocialPublicationRepository
from social.meta_publisher import (
    publicar_facebook, publicar_instagram, ResultadoPublicacaoIndeterminado, MetaAPIError,
)


def publicar_artigo_meta(artigo_id: int, rede: str) -> dict:
    if rede not in {"facebook", "instagram"}:
        raise ValueError("Rede Meta inválida.")
    if os.getenv("SOCIAL_KILL_SWITCH", "false").lower() in {"1", "true", "yes"}:
        raise RuntimeError("SOCIAL_KILL_SWITCH ativo: publicação bloqueada.")
    if not isinstance(artigo_id, int) or artigo_id <= 0:
        raise ValueError("Informe um artigo_id inteiro e positivo.")
    if SessionLocal is None:
        raise RuntimeError("DATABASE_URL não configurado.")

    if rede == "facebook":
        from social.facebook.config import FACEBOOK_ACCESS_TOKEN, FACEBOOK_PAGE_ID
        token, conta = FACEBOOK_ACCESS_TOKEN, FACEBOOK_PAGE_ID
        publicar = publicar_facebook
    else:
        from social.instagram.config import INSTAGRAM_ACCESS_TOKEN, INSTAGRAM_BUSINESS_ACCOUNT_ID
        token, conta = INSTAGRAM_ACCESS_TOKEN, INSTAGRAM_BUSINESS_ACCOUNT_ID
        publicar = publicar_instagram

    if not token or not conta:
        raise RuntimeError(f"Credenciais de {rede} incompletas; publicação não iniciada.")

    db = SessionLocal()
    repo = SocialPublicationRepository(db)
    publicacao_id = None
    try:
        artigo = repo.buscar_artigo(artigo_id)
        if not artigo:
            raise ValueError("Artigo inexistente ou ainda não publicado no Neon.")
        if not artigo["slug"] or not artigo["imagem_url"]:
            raise ValueError("Artigo sem slug ou capa; publicação bloqueada.")
        if not repo.rede_ativa(rede):
            raise RuntimeError(
                f"{rede} está desativado no circuit breaker social_redes. "
                "Ative somente após homologar as permissões da Meta."
            )

        url_base = f"https://digitaltech.digital/artigos/{artigo['slug']}"
        utm = urlencode({"utm_source": rede, "utm_medium": "organic_social",
                         "utm_campaign": f"artigo_{artigo_id}", "utm_content": "post_imagem"})
        url_artigo = f"{url_base}?{utm}"
        titulo = (artigo["titulo"] or "").strip()
        resumo = (artigo["resumo"] or "").strip()
        if not titulo or not resumo:
            raise ValueError("Título e resumo são obrigatórios para distribuição social.")

        publicacao_id = repo.reservar_publicacao(
            rede, artigo_id, conta, artigo["imagem_url"], url_artigo
        )
        if rede == "facebook":
            resultado = publicar(titulo, url_artigo, resumo, artigo["imagem_url"])
        else:
            resultado = publicar(titulo, url_artigo, resumo, artigo["imagem_url"],
                                 artigo.get("imagem_alt") or titulo)

        repo.marcar_publicado(publicacao_id, resultado["post_id"],
                              resultado["texto"], resultado.get("post_url"))
        return {"ok": True, "rede": rede, "artigo_id": artigo_id,
                "publicacao_id": publicacao_id, **resultado}
    except ResultadoPublicacaoIndeterminado as erro:
        if publicacao_id is not None:
            repo.marcar_requer_conferencia(publicacao_id, str(erro))
        raise
    except MetaAPIError as erro:
        if publicacao_id is not None:
            repo.marcar_erro(publicacao_id, str(erro))
        if erro.status_code in (401, 403):
            from sqlalchemy import text
            motivo = f"Meta HTTP {erro.status_code}: credencial/permissão"
            rede_id = db.execute(text("""
                UPDATE social_redes SET ativa=FALSE, motivo_pausa=:motivo,
                    pausada_em=NOW() WHERE codigo=:rede RETURNING id
            """), {"motivo": motivo, "rede": rede}).scalar()
            if rede_id:
                db.execute(text("""
                    INSERT INTO social_auditoria (rede_id, evento, detalhe)
                    VALUES (:rede_id, 'rede_pausada_por_auth', CAST(:detalhe AS JSONB))
                """), {"rede_id": rede_id,
                      "detalhe": __import__("json").dumps({"http_status": erro.status_code})})
            db.commit()
        raise
    except Exception as erro:
        if publicacao_id is not None:
            repo.marcar_erro(publicacao_id, str(erro))
        raise
    finally:
        db.close()
