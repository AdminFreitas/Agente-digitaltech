"""
config.py — Configuração do publicador LinkedIn

Responsabilidade:
- Carregar credenciais e configurações do LinkedIn.
- Não publica conteúdo.
- Não gera conteúdo.
- Não interfere no GitHub ou no blog.
"""

import os
from pathlib import Path

from dotenv import load_dotenv


# ---------------------------------------------------------------------------
# Localização do .env
# ---------------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_PATH = PROJECT_ROOT / ".env"

load_dotenv(dotenv_path=ENV_PATH)


# ---------------------------------------------------------------------------
# Credenciais LinkedIn
# ---------------------------------------------------------------------------

LINKEDIN_ACCESS_TOKEN = os.getenv("LINKEDIN_ACCESS_TOKEN", "").strip()

LINKEDIN_PERSON_URN = os.getenv("LINKEDIN_PERSON_URN", "").strip()

LINKEDIN_CLIENT_ID = os.getenv("LINKEDIN_CLIENT_ID", "").strip()

LINKEDIN_CLIENT_SECRET = os.getenv("LINKEDIN_CLIENT_SECRET", "").strip()

LINKEDIN_REDIRECT_URI = os.getenv(
    "LINKEDIN_REDIRECT_URI",
    "http://localhost:8000/auth/linkedin/callback",
).strip()


# ---------------------------------------------------------------------------
# Configurações da API
# ---------------------------------------------------------------------------

LINKEDIN_API_BASE_URL = "https://api.linkedin.com"

LINKEDIN_API_VERSION = "202601"


# ---------------------------------------------------------------------------
# Limite diário
# ---------------------------------------------------------------------------

MAX_POSTS_LINKEDIN_POR_DIA = int(
    os.getenv("MAX_POSTS_LINKEDIN_POR_DIA", "2")
)


def validar_configuracao() -> dict:
    """
    Verifica se as configurações mínimas para publicação estão disponíveis.

    O Person URN é obrigatório para publicar.
    Client ID/Secret e Redirect URI são utilizados no fluxo OAuth,
    não na publicação normal quando já possuímos o Access Token.
    """

    erros = []

    if not LINKEDIN_ACCESS_TOKEN:
        erros.append("LINKEDIN_ACCESS_TOKEN não configurado.")

    if not LINKEDIN_PERSON_URN:
        erros.append(
            "LINKEDIN_PERSON_URN não configurado. "
            "Ainda é necessário descobrir o Person URN."
        )

    if not LINKEDIN_CLIENT_ID:
        erros.append("LINKEDIN_CLIENT_ID não configurado.")

    if not LINKEDIN_CLIENT_SECRET:
        erros.append("LINKEDIN_CLIENT_SECRET não configurado.")

    return {
        "ok": len(erros) == 0,
        "erros": erros,
    }