"""
publisher.py — Publicador de conteúdo no LinkedIn

Responsabilidade única:
- Publicar no perfil pessoal do LinkedIn.
- Fazer upload das imagens usadas nas publicações.

Não é responsabilidade deste módulo:
- Gerar artigos.
- Gerar notícias.
- Publicar no GitHub.
- Fazer deploy do blog.
- Alterar o banco de dados.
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


# ---------------------------------------------------------------------------
# Headers
# ---------------------------------------------------------------------------

def _headers() -> dict:
    """
    Headers utilizados nas requisições JSON da API do LinkedIn.
    """

    if not LINKEDIN_ACCESS_TOKEN:
        raise RuntimeError(
            "LINKEDIN_ACCESS_TOKEN não configurado."
        )

    return {
        "Authorization": f"Bearer {LINKEDIN_ACCESS_TOKEN}",
        "Content-Type": "application/json",
        "X-Restli-Protocol-Version": "2.0.0",
        "LinkedIn-Version": LINKEDIN_API_VERSION,
    }


# ---------------------------------------------------------------------------
# Preparação da imagem
# ---------------------------------------------------------------------------

def _preparar_imagem(
    conteudo: bytes,
    content_type: str,
) -> tuple[bytes, str]:
    """
    Garante que a imagem enviada ao LinkedIn esteja em formato suportado.

    JPG, PNG e GIF são mantidos quando possível.
    Outros formatos, como WebP, são convertidos para PNG.
    """

    content_type = (
        content_type or ""
    ).lower().split(";")[0].strip()

    formatos_suportados = {
        "image/jpeg": "image/jpeg",
        "image/jpg": "image/jpeg",
        "image/png": "image/png",
        "image/gif": "image/gif",
    }

    if content_type in formatos_suportados:
        return conteudo, formatos_suportados[content_type]

    try:
        imagem = Image.open(io.BytesIO(conteudo))

        if imagem.mode not in ("RGB", "RGBA"):
            imagem = imagem.convert("RGBA")

        buffer = io.BytesIO()
        imagem.save(buffer, format="PNG")

        return buffer.getvalue(), "image/png"

    except Exception as erro:
        raise RuntimeError(
            f"Não foi possível preparar a imagem para o LinkedIn: {erro}"
        ) from erro


# ---------------------------------------------------------------------------
# Upload da imagem
# ---------------------------------------------------------------------------

def _fazer_upload_imagem(url_imagem: str) -> str:
    """
    Baixa a imagem pública e envia para o LinkedIn.

    Retorna o URN da imagem, por exemplo:
        urn:li:image:XXXXXXXX
    """

    if not url_imagem or not url_imagem.strip():
        raise ValueError(
            "O artigo não possui imagem de destaque."
        )

    if not LINKEDIN_PERSON_URN:
        raise RuntimeError(
            "LINKEDIN_PERSON_URN não configurado."
        )

    # -----------------------------------------------------------------------
    # 1. Baixar imagem
    # -----------------------------------------------------------------------

    try:
        imagem_response = requests.get(
            url_imagem.strip(),
            timeout=30,
        )
        imagem_response.raise_for_status()

    except requests.RequestException as erro:
        raise RuntimeError(
            f"Não foi possível baixar a imagem do artigo: {erro}"
        ) from erro

    imagem_bytes, content_type = _preparar_imagem(
        imagem_response.content,
        imagem_response.headers.get("Content-Type", ""),
    )

    # -----------------------------------------------------------------------
    # 2. Inicializar upload no LinkedIn
    # -----------------------------------------------------------------------

    endpoint = (
        f"{LINKEDIN_API_BASE_URL}/rest/images"
        "?action=initializeUpload"
    )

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
            erro = response.json()
        except ValueError:
            erro = response.text

        raise RuntimeError(
            "Erro ao inicializar upload da imagem no LinkedIn. "
            f"HTTP {response.status_code}: {erro}"
        )

    try:
        dados = response.json()["value"]
        upload_url = dados["uploadUrl"]
        image_urn = dados["image"]

    except (KeyError, TypeError, ValueError) as erro:
        raise RuntimeError(
            "Resposta inesperada da Images API do LinkedIn: "
            f"{response.text}"
        ) from erro

    # -----------------------------------------------------------------------
    # 3. Enviar bytes da imagem
    # -----------------------------------------------------------------------

    upload_response = requests.put(
        upload_url,
        headers={
            "Content-Type": content_type,
        },
        data=imagem_bytes,
        timeout=60,
    )

    if upload_response.status_code not in (200, 201):
        try:
            erro = upload_response.json()
        except ValueError:
            erro = upload_response.text

        raise RuntimeError(
            "Erro ao enviar imagem para o LinkedIn. "
            f"HTTP {upload_response.status_code}: {erro}"
        )

    return image_urn


# ---------------------------------------------------------------------------
# Publicação
# ---------------------------------------------------------------------------

def publicar_post(
    titulo: str,
    url: str,
    resumo: str = "",
    imagem_url: str | None = None,
) -> dict:
    """
    Publica um artigo do DigitalTech no LinkedIn.

    O artigo recebe:
    - título;
    - resumo;
    - URL;
    - imagem de destaque hospedada no LinkedIn.
    """

    if not LINKEDIN_PERSON_URN:
        raise RuntimeError(
            "LINKEDIN_PERSON_URN não configurado. "
            "Descubra primeiro o Person URN através do OAuth."
        )

    if not titulo.strip():
        raise ValueError("O título não pode estar vazio.")

    if not url.strip():
        raise ValueError("A URL do artigo não pode estar vazia.")

    # -----------------------------------------------------------------------
    # Upload da imagem
    # -----------------------------------------------------------------------

    image_urn = _fazer_upload_imagem(imagem_url)

    # -----------------------------------------------------------------------
    # Commentary
    # -----------------------------------------------------------------------

    texto = titulo.strip()

    if resumo.strip():
        texto += f"\n\n{resumo.strip()}"

    texto += "\n\nLeia o artigo completo."

    # -----------------------------------------------------------------------
    # Payload do Article Post
    # -----------------------------------------------------------------------

    payload = {
        "author": LINKEDIN_PERSON_URN,
        "commentary": texto,
        "visibility": "PUBLIC",
        "distribution": {
            "feedDistribution": "MAIN_FEED",
            "targetEntities": [],
            "thirdPartyDistributionChannels": [],
        },
        "content": {
            "article": {
                "source": url.strip(),
                "title": titulo.strip(),
                "description": resumo.strip(),
                "thumbnail": image_urn,
            }
        },
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }

    endpoint = (
        f"{LINKEDIN_API_BASE_URL}/rest/posts"
    )

    response = requests.post(
        endpoint,
        headers=_headers(),
        json=payload,
        timeout=30,
    )

    if response.status_code not in (200, 201):
        try:
            erro = response.json()
        except ValueError:
            erro = response.text

        raise RuntimeError(
            "Erro ao publicar no LinkedIn. "
            f"HTTP {response.status_code}: {erro}"
        )

    post_id = response.headers.get("x-restli-id")

    return {
        "ok": True,
        "post_id": post_id,
        "image_urn": image_urn,
        "status_code": response.status_code,
        "mensagem": "Publicação criada no LinkedIn com sucesso.",
    }


# ---------------------------------------------------------------------------
# Teste de configuração
# ---------------------------------------------------------------------------

def testar_configuracao() -> dict:
    """
    Retorna o estado da configuração sem realizar publicação.
    """

    resultado = validar_configuracao()

    return {
        "ok": resultado["ok"],
        "access_token": bool(LINKEDIN_ACCESS_TOKEN),
        "person_urn": bool(LINKEDIN_PERSON_URN),
        "client_id": bool(
            __import__(
                "social.linkedin.config",
                fromlist=["LINKEDIN_CLIENT_ID"],
            ).LINKEDIN_CLIENT_ID
        ),
        "client_secret": bool(
            __import__(
                "social.linkedin.config",
                fromlist=["LINKEDIN_CLIENT_SECRET"],
            ).LINKEDIN_CLIENT_SECRET
        ),
        "erros": resultado["erros"],
    }
