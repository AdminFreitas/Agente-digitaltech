"""Publicação de imagem no Instagram profissional pela Graph API oficial."""
from social.meta_publisher import publicar_instagram


def publicar_post(titulo: str, url: str, resumo: str = "",
                  imagem_url: str | None = None, imagem_alt_text: str | None = None,
                  **kwargs) -> dict:
    return publicar_instagram(titulo=titulo, url=url, resumo=resumo,
                              imagem_url=imagem_url, imagem_alt_text=imagem_alt_text)
