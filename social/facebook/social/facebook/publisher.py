"""
publisher.py — Publicador de conteúdo na Página do Facebook

Responsabilidade única:
- Publicar posts de link no feed da Página do Facebook (via Meta Graph API).

Não é responsabilidade deste módulo:
- Gerar artigos.
- Gerar notícias.
- Publicar no GitHub.
- Fazer deploy do blog.
- Alterar o banco de dados.

Ao contrário do Instagram, o Facebook aceita link clicável direto no
post e gera a prévia (imagem, título, descrição) automaticamente a
partir das tags Open Graph da própria URL do artigo -- não precisamos
fazer upload de imagem nem usar fluxo de container em duas etapas.
"""

import requests

from .config import (
    FACEBOOK_ACCESS_TOKEN,
    FACEBOOK_PAGE_ID,
    FACEBOOK_API_BASE_URL,
    FACEBOOK_API_VERSION,
    validar_configuracao,
)


def _endpoint(caminho: str) -> str:
    return f"{FACEBOOK_API_BASE_URL}/{FACEBOOK_API_VERSION}/{caminho}"


# ---------------------------------------------------------------------------
# Mensagem
# ---------------------------------------------------------------------------

def _montar_mensagem(titulo: str, resumo: str = "") -> str:
    """
    O Facebook não tem um limite curto como o Instagram (o teto é de
    ~63.000 caracteres), então título + resumo cabem tranquilamente sem
    precisar truncar.
    """

    titulo = titulo.strip()
    resumo = resumo.strip()

    if resumo:
        return f"{titulo}\n\n{resumo}"

    return titulo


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
    Publica um artigo do DigitalTech como post de link na Página do Facebook.

    `imagem_url` é recebido por consistência de assinatura com os outros
    publishers, mas não é enviado à API -- o Facebook busca a imagem de
    prévia sozinho a partir das tags Open Graph da própria `url`. Se o
    artigo não tiver og:image configurado no HTML publicado, o post sai
    sem imagem de prévia (isso não é um erro deste módulo).
    """

    if not FACEBOOK_PAGE_ID:
        raise RuntimeError("FACEBOOK_PAGE_ID não configurado.")

    if not FACEBOOK_ACCESS_TOKEN:
        raise RuntimeError("FACEBOOK_ACCESS_TOKEN não configurado.")

    if not titulo.strip():
        raise ValueError("O título não pode estar vazio.")

    if not url.strip():
        raise ValueError("A URL do artigo não pode estar vazia.")

    mensagem = _montar_mensagem(titulo, resumo)

    response = requests.post(
        _endpoint(f"{FACEBOOK_PAGE_ID}/feed"),
        data={
            "message": mensagem,
            "link": url.strip(),
            "access_token": FACEBOOK_ACCESS_TOKEN,
        },
        timeout=30,
    )

    if response.status_code != 200:
        try:
            erro = response.json()
        except ValueError:
            erro = response.text

        raise RuntimeError(
            "Erro ao publicar na Página do Facebook. "
            f"HTTP {response.status_code}: {erro}"
        )

    try:
        post_id = response.json()["id"]
    except (KeyError, ValueError) as erro:
        raise RuntimeError(
            f"Resposta inesperada ao publicar no Facebook: {response.text}"
        ) from erro

    return {
        "ok": True,
        "post_id": post_id,
        "mensagem": "Publicação criada na Página do Facebook com sucesso.",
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
        "access_token": bool(FACEBOOK_ACCESS_TOKEN),
        "page_id": bool(FACEBOOK_PAGE_ID),
        "erros": resultado["erros"],
    }
