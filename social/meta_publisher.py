"""Clientes de publicação Meta. Apenas endpoints oficiais da Graph API."""
import os
import requests

from social.facebook.config import (
    FACEBOOK_ACCESS_TOKEN, FACEBOOK_PAGE_ID, FACEBOOK_API_BASE_URL,
)
from social.instagram.config import (
    INSTAGRAM_ACCESS_TOKEN, INSTAGRAM_BUSINESS_ACCOUNT_ID,
    INSTAGRAM_API_BASE_URL,
)


class ResultadoPublicacaoIndeterminado(RuntimeError):
    """A Meta pode ter aceitado a publicação; não repetir sem reconciliação."""


class MetaAPIError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


def _erro_api(response, rede: str):
    try:
        payload = response.json()
        detalhe = payload.get("error", {}).get("message") or str(payload)
    except ValueError:
        detalhe = response.text[:1000]
    if response.status_code >= 500:
        raise ResultadoPublicacaoIndeterminado(
            f"{rede}: HTTP {response.status_code}; confirmar na conta antes de qualquer nova tentativa."
        )
    raise MetaAPIError(f"{rede}: HTTP {response.status_code}: {detalhe}",
                       response.status_code)


def _post(url: str, token: str, data: dict, rede: str):
    payload = dict(data)
    payload["access_token"] = token
    try:
        response = requests.post(url, data=payload, timeout=40)
    except requests.RequestException as erro:
        raise ResultadoPublicacaoIndeterminado(
            f"{rede}: conexão interrompida durante publicação; resultado incerto. "
            "Conferir a conta antes de tentar novamente."
        ) from erro
    if response.status_code not in (200, 201):
        _erro_api(response, rede)
    try:
        result = response.json()
    except ValueError as erro:
        raise ResultadoPublicacaoIndeterminado(
            f"{rede}: resposta sem JSON após envio; resultado incerto."
        ) from erro
    return result


def _validar_imagem_publica(url: str, formatos_permitidos: set[str] | None = None):
    if not isinstance(url, str) or not url.startswith("https://"):
        raise ValueError("A imagem precisa ter URL HTTPS pública.")
    try:
        response = requests.get(url, stream=True, timeout=25)
        response.raise_for_status()
        content_type = response.headers.get("Content-Type", "").lower()
        mime = content_type.split(";")[0].strip()
        formatos = formatos_permitidos or {
            "image/jpeg", "image/png", "image/gif", "image/bmp", "image/tiff"
        }
        if mime not in formatos:
            raise ValueError(
                "Formato de imagem não suportado para esta rede: " + mime
            )
        response.close()
    except requests.RequestException as erro:
        raise RuntimeError(f"Não foi possível validar a capa pública: {erro}") from erro


def _texto(titulo: str, resumo: str, url: str, limite: int) -> str:
    partes = [titulo.strip()]
    if resumo and resumo.strip():
        partes.append(resumo.strip())
    partes.append(f"Leia no DigitalTech: {url}")
    texto = "\n\n".join(partes)
    if len(texto) > limite:
        texto = texto[:limite - 1].rstrip() + "…"
    return texto


def publicar_facebook(titulo: str, url: str, resumo: str,
                      imagem_url: str | None) -> dict:
    if not FACEBOOK_ACCESS_TOKEN or not FACEBOOK_PAGE_ID:
        raise RuntimeError("Configure FACEBOOK_ACCESS_TOKEN e FACEBOOK_PAGE_ID.")
    if not imagem_url:
        raise ValueError("Facebook exige imagem de capa válida.")
    _validar_imagem_publica(imagem_url)
    caption = _texto(titulo, resumo, url, 60000)
    endpoint = f"{FACEBOOK_API_BASE_URL}/{FACEBOOK_PAGE_ID}/photos"
    result = _post(endpoint, FACEBOOK_ACCESS_TOKEN,
                   {"url": imagem_url, "caption": caption, "published": "true"},
                   "Facebook")
    post_id = result.get("post_id") or result.get("id")
    if not post_id:
        raise ResultadoPublicacaoIndeterminado(
            "Facebook respondeu sem identificador da publicação; conferir a Página."
        )
    return {"post_id": str(post_id), "post_url": f"https://www.facebook.com/{post_id}",
            "texto": caption, "raw_id": result.get("id")}


def publicar_instagram(titulo: str, url: str, resumo: str,
                       imagem_url: str | None,
                       imagem_alt_text: str | None = None) -> dict:
    if not INSTAGRAM_ACCESS_TOKEN or not INSTAGRAM_BUSINESS_ACCOUNT_ID:
        raise RuntimeError(
            "Configure INSTAGRAM_ACCESS_TOKEN e INSTAGRAM_BUSINESS_ACCOUNT_ID."
        )
    if not imagem_url:
        raise ValueError("Instagram exige imagem de capa válida.")
    _validar_imagem_publica(imagem_url, {"image/jpeg"})
    caption = _texto(titulo, resumo, url, 2200)
    base = f"{INSTAGRAM_API_BASE_URL}/{INSTAGRAM_BUSINESS_ACCOUNT_ID}"
    container = _post(
        f"{base}/media", INSTAGRAM_ACCESS_TOKEN,
        {"image_url": imagem_url, "caption": caption,
         **({"alt_text": imagem_alt_text[:1000]} if imagem_alt_text else {})},
        "Instagram - criação do container",
    )
    creation_id = container.get("id")
    if not creation_id:
        raise ResultadoPublicacaoIndeterminado(
            "Instagram não retornou ID do container; verificar a conta antes de repetir."
        )
    published = _post(
        f"{base}/media_publish", INSTAGRAM_ACCESS_TOKEN,
        {"creation_id": creation_id}, "Instagram - publicação do container",
    )
    media_id = published.get("id")
    if not media_id:
        raise ResultadoPublicacaoIndeterminado(
            "Instagram não retornou ID da mídia publicada; conferir a conta antes de repetir."
        )
    permalink = f"https://www.instagram.com/"
    try:
        response = requests.get(
            f"{INSTAGRAM_API_BASE_URL}/{media_id}",
            params={"fields": "permalink", "access_token": INSTAGRAM_ACCESS_TOKEN},
            timeout=20,
        )
        if response.ok:
            permalink = response.json().get("permalink") or permalink
    except (requests.RequestException, ValueError):
        pass
    return {"post_id": str(media_id), "post_url": permalink, "texto": caption,
            "creation_id": str(creation_id)}
