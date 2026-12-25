"""Publicação de imagem/link em Página Facebook pela Graph API oficial."""
from social.meta_publisher import publicar_facebook


def publicar_post(titulo: str, url: str, resumo: str = "",
                  imagem_url: str | None = None, **kwargs) -> dict:
    return publicar_facebook(titulo=titulo, url=url, resumo=resumo,
                             imagem_url=imagem_url)
