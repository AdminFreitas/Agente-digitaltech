"""
Facade de distribuição social.
O fluxo operacional do LinkedIn exige artigo_id explícito e nunca publica em lote.
"""
from social.linkedin.manual_publish import publicar_artigo_no_linkedin


def publicar_artigo_linkedin(artigo_id: int) -> dict:
    """Publica um único artigo selecionado no LinkedIn."""
    return publicar_artigo_no_linkedin(artigo_id)


def publicar_artigos_pendentes(limite: int = 2) -> list[dict]:
    """Desativa o publicador legado em lote para impedir disparos acidentais."""
    raise RuntimeError(
        "Publicação automática em lote desativada. "
        "Use publicar_artigo_linkedin(artigo_id) para selecionar um único artigo."
    )
