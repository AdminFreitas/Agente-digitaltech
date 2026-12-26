"""Publishers do Radar para as APIs oficiais, sem chamadas em import."""
from __future__ import annotations

import requests
import time

from social.radar_content import adaptar_atualizacao


class FalhaPublicacaoTemporaria(RuntimeError):
    """Falha confirmada antes da publicação; pode ser tentada novamente."""


class ResultadoPublicacaoIndeterminado(RuntimeError):
    """A API pode ter publicado, mas a confirmação não chegou; não repetir automaticamente."""


def _erro(response, plataforma: str) -> RuntimeError:
    try:
        detalhe = response.json().get("error", {}).get("message", response.text)
    except ValueError:
        detalhe = response.text
    mensagem = f"{plataforma}: HTTP {response.status_code}: {str(detalhe)[:500]}"
    if response.status_code == 429:
        return FalhaPublicacaoTemporaria(mensagem)
    if response.status_code >= 500:
        return ResultadoPublicacaoIndeterminado(mensagem)
    return RuntimeError(mensagem)


def publicar_linkedin(update: dict, *, requests_module=requests) -> dict:
    from social.linkedin.config import (
        LINKEDIN_ACCESS_TOKEN, LINKEDIN_API_BASE_URL,
        LINKEDIN_API_VERSION, LINKEDIN_PERSON_URN,
    )
    from social.linkedin.publisher import _fazer_upload_imagem, _headers

    if not LINKEDIN_ACCESS_TOKEN or not LINKEDIN_PERSON_URN:
        raise RuntimeError("LinkedIn não configurado para o Radar")
    image_url = str(update.get("imagem_url") or "").strip()
    if not image_url:
        raise ValueError("Radar Tech sem imagem: publicação no LinkedIn bloqueada.")

    # Upload e validação da imagem acontecem antes de criar o post.
    image_urn = _fazer_upload_imagem(image_url)
    if not isinstance(image_urn, str) or not image_urn.startswith("urn:li:image:"):
        raise RuntimeError("LinkedIn não confirmou um Image URN válido para o Radar.")

    alt_text = str(update.get("imagem_alt") or update.get("title") or "Imagem do Radar Tech").strip()
    payload = {
        "author": LINKEDIN_PERSON_URN,
        "commentary": adaptar_atualizacao(update, "linkedin")["texto"],
        "visibility": "PUBLIC",
        "distribution": {
            "feedDistribution": "MAIN_FEED",
            "targetEntities": [],
            "thirdPartyDistributionChannels": [],
        },
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
        "content": {"media": {"id": image_urn, "altText": alt_text}},
    }
    try:
        response = requests_module.post(
            f"{LINKEDIN_API_BASE_URL}/rest/posts",
            headers=_headers(),
            json=payload,
            timeout=30,
        )
    except requests.RequestException as exc:
        raise ResultadoPublicacaoIndeterminado(
            "LinkedIn: conexão interrompida após envio da publicação com imagem; "
            "verificar antes de repetir."
        ) from exc
    if response.status_code not in (200, 201):
        raise _erro(response, "LinkedIn")
    try:
        dados_resposta = response.json()
    except ValueError as exc:
        raise ResultadoPublicacaoIndeterminado(
            "LinkedIn respondeu sucesso ao envio do Radar, mas a resposta não pôde ser interpretada; verificar antes de repetir."
        ) from exc
    post_id = response.headers.get("x-restli-id") or (
        dados_resposta.get("id") if isinstance(dados_resposta, dict) else None
    )
    if not post_id:
        raise ResultadoPublicacaoIndeterminado(
            "LinkedIn não confirmou o identificador da publicação com imagem."
        )
    return {
        "external_id": post_id,
        "external_url": f"https://www.linkedin.com/feed/update/{post_id}",
        "image_urn": image_urn,
    }


def publicar_facebook(update: dict, *, requests_module=requests) -> dict:
    from social.facebook.config import FACEBOOK_ACCESS_TOKEN, FACEBOOK_API_BASE_URL, FACEBOOK_API_VERSION, FACEBOOK_PAGE_ID
    if not FACEBOOK_ACCESS_TOKEN or not FACEBOOK_PAGE_ID:
        raise RuntimeError("Facebook não configurado para o Radar")
    adapted = adaptar_atualizacao(update, "facebook")
    try:
        response = requests_module.post(
            f"{FACEBOOK_API_BASE_URL}/{FACEBOOK_API_VERSION}/{FACEBOOK_PAGE_ID}/feed",
            data={"message": adapted["texto"], "link": adapted["url"], "published": "true", "access_token": FACEBOOK_ACCESS_TOKEN},
            timeout=30,
        )
    except requests.RequestException as exc:
        raise ResultadoPublicacaoIndeterminado("Facebook: conexão interrompida após envio da publicação; verificar antes de repetir") from exc
    if response.status_code != 200:
        raise _erro(response, "Facebook")
    post_id = response.json().get("id")
    if not post_id:
        raise ResultadoPublicacaoIndeterminado("Facebook não confirmou o identificador da publicação")
    page_id, post_reference = str(post_id).split("_", 1) if "_" in str(post_id) else ("", str(post_id))
    external_url = (
        f"https://www.facebook.com/{page_id}/posts/{post_reference}"
        if page_id
        else f"https://www.facebook.com/{post_reference}"
    )
    return {"external_id": post_id, "external_url": external_url}


def publicar_instagram(update: dict, *, requests_module=requests) -> dict:
    from social.instagram.config import INSTAGRAM_ACCESS_TOKEN, INSTAGRAM_API_BASE_URL, INSTAGRAM_API_VERSION, INSTAGRAM_BUSINESS_ACCOUNT_ID
    if not INSTAGRAM_ACCESS_TOKEN or not INSTAGRAM_BUSINESS_ACCOUNT_ID:
        raise RuntimeError("Instagram não configurado para o Radar")
    image_url = str(update.get("imagem_url") or "").strip()
    if not image_url:
        raise RuntimeError("Instagram exige imagem pública para o Radar")
    adapted = adaptar_atualizacao(update, "instagram")
    base = f"{INSTAGRAM_API_BASE_URL}/{INSTAGRAM_API_VERSION}"
    try:
        response = requests_module.post(
            f"{base}/{INSTAGRAM_BUSINESS_ACCOUNT_ID}/media",
            data={"image_url": image_url, "caption": adapted["texto"], "access_token": INSTAGRAM_ACCESS_TOKEN}, timeout=30,
        )
    except requests.RequestException as exc:
        raise FalhaPublicacaoTemporaria("Instagram: falha ao criar o container de mídia") from exc
    if response.status_code != 200:
        raise _erro(response, "Instagram")
    container_id = response.json().get("id")
    if not container_id:
        raise RuntimeError("Instagram não retornou container de mídia")
    status_code = ""
    for tentativa in range(10):
        try:
            status = requests_module.get(
                f"{base}/{container_id}",
                params={"fields": "status_code", "access_token": INSTAGRAM_ACCESS_TOKEN},
                timeout=30,
            )
        except requests.RequestException as exc:
            raise FalhaPublicacaoTemporaria("Instagram: falha ao consultar o processamento da mídia") from exc
        if status.status_code != 200:
            raise _erro(status, "Instagram")
        status_code = status.json().get("status_code", "")
        if status_code == "FINISHED":
            break
        if status_code == "ERROR":
            raise RuntimeError("Instagram reportou erro no processamento da mídia")
        if tentativa < 9:
            time.sleep(3)
    if status_code != "FINISHED":
        raise FalhaPublicacaoTemporaria("Instagram não confirmou o processamento da mídia no prazo")
    try:
        response = requests_module.post(
            f"{base}/{INSTAGRAM_BUSINESS_ACCOUNT_ID}/media_publish",
            data={"creation_id": container_id, "access_token": INSTAGRAM_ACCESS_TOKEN}, timeout=30,
        )
    except requests.RequestException as exc:
        raise ResultadoPublicacaoIndeterminado("Instagram: confirmação de publicação interrompida; verificar antes de repetir") from exc
    if response.status_code != 200:
        raise _erro(response, "Instagram")
    post_id = response.json().get("id")
    if not post_id:
        raise ResultadoPublicacaoIndeterminado("Instagram não confirmou o identificador da publicação")
    try:
        permalink_response = requests_module.get(
            f"{base}/{post_id}",
            params={"fields": "permalink", "access_token": INSTAGRAM_ACCESS_TOKEN},
            timeout=30,
        )
    except requests.RequestException as exc:
        raise ResultadoPublicacaoIndeterminado("Instagram publicou, mas a consulta do permalink foi interrompida") from exc
    if permalink_response.status_code != 200:
        raise ResultadoPublicacaoIndeterminado("Instagram publicou, mas não foi possível confirmar o permalink")
    permalink = permalink_response.json().get("permalink")
    if not permalink:
        raise ResultadoPublicacaoIndeterminado("Instagram publicou, mas não retornou o permalink público")
    return {"external_id": post_id, "external_url": permalink}
