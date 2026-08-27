"""
publisher.py — Publicador de conteúdo no LinkedIn

Responsabilidade única:
- Publicar no perfil pessoal do LinkedIn.

Não é responsabilidade deste módulo:
- Gerar artigos.
- Gerar notícias.
- Publicar no GitHub.
- Fazer deploy do blog.
- Alterar o banco de dados.
"""

import requests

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
    Headers utilizados nas requisições à API do LinkedIn.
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
# Publicação
# ---------------------------------------------------------------------------

def publicar_post(
    titulo: str,
    url: str,
    resumo: str = "",
) -> dict:
    """
    Publica um artigo do DigitalTech no LinkedIn.

    O conteúdo já deve existir no blog.

    Parâmetros:
        titulo:
            Título do artigo.

        url:
            URL pública do artigo no DigitalTech.

        resumo:
            Texto curto apresentado junto ao link.

    Retorna:
        dict contendo o resultado da publicação.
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

    texto = titulo.strip()

    if resumo.strip():
        texto += f"\n\n{resumo.strip()}"

    texto += f"\n\nLeia o artigo completo:\n{url.strip()}"

    payload = {
        "author": LINKEDIN_PERSON_URN,
        "commentary": texto,
        "visibility": "PUBLIC",
        "distribution": {
            "feedDistribution": "MAIN_FEED",
            "targetEntities": [],
            "thirdPartyDistributionChannels": [],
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
            f"Erro ao publicar no LinkedIn. "
            f"HTTP {response.status_code}: {erro}"
        )

    post_id = response.headers.get("x-restli-id")

    return {
        "ok": True,
        "post_id": post_id,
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