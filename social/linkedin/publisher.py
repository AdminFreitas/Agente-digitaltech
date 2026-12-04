"""
publisher.py — Publicador de posts com imagem no LinkedIn.

Responsabilidade:
- Baixar e preparar a imagem de destaque do artigo.
- Enviar a imagem para a Images API.
- Criar um post de imagem pela Posts API.
- Inserir o link do artigo no texto da publicação.

Este módulo não gera artigos, não grava no banco e não agenda publicações.
"""

import io

import requests
from PIL import Image

from .config import (
    LINKEDIN_ACCESS_TOKEN,
    LINKEDIN_PERSON_URN,
    LINKEDIN_API_BASE_URL,
    LINKEDIN_API_VERSION,
    validar_configuracao,
)


def _headers() -> dict:
    """Headers exigidos pelos endpoints versionados do LinkedIn."""
    if not LINKEDIN_ACCESS_TOKEN:
        raise RuntimeError("LINKEDIN_ACCESS_TOKEN não configurado.")

    return {
        "Authorization": f"Bearer {LINKEDIN_ACCESS_TOKEN}",
        "Content-Type": "application/json",
        "X-Restli-Protocol-Version": "2.0.0",
        "LinkedIn-Version": LINKEDIN_API_VERSION,
    }


def _preparar_imagem(
    conteudo: bytes,
    content_type: str,
) -> tuple[bytes, str]:
    """Mantém JPG/PNG/GIF e converte formatos não suportados para PNG."""
    content_type = (content_type or "").lower().split(";")[0].strip()

    formatos_suportados = {
        "image/jpeg": "image/jpeg",
        "image/jpg": "image/jpeg",
        "image/png": "image/png",
        "image/gif": "image/gif",
    }

    if content_type in formatos_suportados:
        return conteudo, formatos_suportados[content_type]

    try:
        with Image.open(io.BytesIO(conteudo)) as imagem:
            if imagem.mode not in ("RGB", "RGBA"):
                imagem = imagem.convert("RGBA")

            buffer = io.BytesIO()
            imagem.save(buffer, format="PNG")
            return buffer.getvalue(), "image/png"
    except Exception as erro:
        raise RuntimeError(
            f"Não foi possível preparar a imagem para o LinkedIn: {erro}"
        ) from erro


def _fazer_upload_imagem(url_imagem: str) -> str:
    """Envia a imagem pública para o LinkedIn e retorna seu Image URN."""
    if not url_imagem or not url_imagem.strip():
        raise ValueError("O artigo não possui imagem de destaque.")

    if not LINKEDIN_PERSON_URN:
        raise RuntimeError("LINKEDIN_PERSON_URN não configurado.")

    try:
        imagem_response = requests.get(url_imagem.strip(), timeout=30)
        imagem_response.raise_for_status()
    except requests.RequestException as erro:
        raise RuntimeError(
            f"Não foi possível baixar a imagem do artigo: {erro}"
        ) from erro

    imagem_bytes, content_type = _preparar_imagem(
        imagem_response.content,
        imagem_response.headers.get("Content-Type", ""),
    )

    endpoint = f"{LINKEDIN_API_BASE_URL}/rest/images?action=initializeUpload"
    payload = {
        "initializeUploadRequest": {
            "owner": LINKEDIN_PERSON_URN,
        }
    }

    response = requests.post(
        endpoint,
        headers=_headers(),
        json=payload,
        timeout=30,
    )

    if response.status_code != 200:
        try:
            detalhe = response.json()
        except ValueError:
            detalhe = response.text
        raise RuntimeError(
            "Erro ao inicializar upload da imagem no LinkedIn. "
            f"HTTP {response.status_code}: {detalhe}"
        )

    try:
        dados = response.json()["value"]
        upload_url = dados["uploadUrl"]
        image_urn = dados["image"]
    except (KeyError, TypeError, ValueError) as erro:
        raise RuntimeError(
            f"Resposta inesperada da Images API do LinkedIn: {response.text}"
        ) from erro

    upload_response = requests.put(
        upload_url,
        headers={"Content-Type": content_type},
        data=imagem_bytes,
        timeout=60,
    )

    if upload_response.status_code not in (200, 201):
        try:
            detalhe = upload_response.json()
        except ValueError:
            detalhe = upload_response.text
        raise RuntimeError(
            "Erro ao enviar imagem para o LinkedIn. "
            f"HTTP {upload_response.status_code}: {detalhe}"
        )

    return image_urn


def montar_payload_post(
    titulo: str,
    url: str,
    resumo: str,
    image_urn: str,
    image_alt_text: str | None = None,
) -> dict:
    """Monta o payload de post de imagem sem fazer chamadas externas."""
    if not titulo or not titulo.strip():
        raise ValueError("O título não pode estar vazio.")
    if not url or not url.strip():
        raise ValueError("A URL do artigo não pode estar vazia.")
    if not image_urn or not image_urn.strip():
        raise ValueError("O Image URN não pode estar vazio.")

    partes = [titulo.strip()]
    if resumo and resumo.strip():
        partes.append(resumo.strip())
    partes.append(f"Leia o artigo completo: {url.strip()}")

    media = {"id": image_urn.strip()}
    if image_alt_text and image_alt_text.strip():
        media["altText"] = image_alt_text.strip()

    return {
        "author": LINKEDIN_PERSON_URN,
        "commentary": "\n\n".join(partes),
        "visibility": "PUBLIC",
        "distribution": {
            "feedDistribution": "MAIN_FEED",
            "targetEntities": [],
            "thirdPartyDistributionChannels": [],
        },
        "content": {"media": media},
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }


def publicar_post(
    titulo: str,
    url: str,
    resumo: str = "",
    imagem_url: str | None = None,
    imagem_alt_text: str | None = None,
) -> dict:
    """Publica um artigo como post de imagem nativa no LinkedIn."""
    if not LINKEDIN_PERSON_URN:
        raise RuntimeError("LINKEDIN_PERSON_URN não configurado.")

    image_urn = _fazer_upload_imagem(imagem_url or "")
    payload = montar_payload_post(
        titulo=titulo,
        url=url,
        resumo=resumo,
        image_urn=image_urn,
        image_alt_text=imagem_alt_text,
    )

    response = requests.post(
        f"{LINKEDIN_API_BASE_URL}/rest/posts",
        headers=_headers(),
        json=payload,
        timeout=30,
    )

    if response.status_code not in (200, 201):
        try:
            detalhe = response.json()
        except ValueError:
            detalhe = response.text
        raise RuntimeError(
            f"Erro ao publicar no LinkedIn. HTTP {response.status_code}: {detalhe}"
        )

    post_id = response.headers.get("x-restli-id")
    if not post_id:
        # A API pode ter aceitado o post mesmo sem devolver o identificador.
        # Não sinalizar sucesso evita registrar uma publicação sem ID externo.
        raise RuntimeError(
            "O LinkedIn respondeu com sucesso, mas não retornou x-restli-id. "
            "Resultado indeterminado: conferir a conta antes de tentar novamente."
        )

    return {
        "ok": True,
        "post_id": post_id,
        "image_urn": image_urn,
        "status_code": response.status_code,
        "mensagem": "Publicação criada no LinkedIn com sucesso.",
    }


def testar_configuracao() -> dict:
    """Retorna o estado da configuração sem realizar publicação."""
    resultado = validar_configuracao()
    return {
        "ok": resultado["ok"],
        "access_token": bool(LINKEDIN_ACCESS_TOKEN),
        "person_urn": bool(LINKEDIN_PERSON_URN),
        "api_version": LINKEDIN_API_VERSION,
        "erros": resultado["erros"],
    }
