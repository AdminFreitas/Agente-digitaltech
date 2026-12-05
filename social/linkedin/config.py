"""
config.py — Configuração do publicador LinkedIn.

As credenciais OAuth são opcionais durante a publicação quando já existe
um access token válido. O token e o Person URN são os requisitos operacionais.
"""

import os
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_PATH = PROJECT_ROOT / ".env"
load_dotenv(dotenv_path=ENV_PATH)

LINKEDIN_ACCESS_TOKEN = os.getenv("LINKEDIN_ACCESS_TOKEN", "").strip()
LINKEDIN_PERSON_URN = os.getenv("LINKEDIN_PERSON_URN", "").strip()
LINKEDIN_CLIENT_ID = os.getenv("LINKEDIN_CLIENT_ID", "").strip()
LINKEDIN_CLIENT_SECRET = os.getenv("LINKEDIN_CLIENT_SECRET", "").strip()
LINKEDIN_REDIRECT_URI = os.getenv(
    "LINKEDIN_REDIRECT_URI",
    "http://localhost:8000/auth/linkedin/callback",
).strip()

LINKEDIN_API_BASE_URL = "https://api.linkedin.com"
# Última versão disponível no LinkedIn em 04/12/2026.
LINKEDIN_API_VERSION = os.getenv("LINKEDIN_API_VERSION", "202611").strip()

MAX_POSTS_LINKEDIN_POR_DIA = int(
    os.getenv("MAX_POSTS_LINKEDIN_POR_DIA", "2")
)


def validar_configuracao() -> dict:
    """Valida somente os dados exigidos para publicar com token existente.

    Client ID, Client Secret e Redirect URI pertencem ao fluxo OAuth.
    Não são necessários em cada chamada de publicação.
    """
    erros = []

    if not LINKEDIN_ACCESS_TOKEN:
        erros.append("LINKEDIN_ACCESS_TOKEN não configurado.")

    if not LINKEDIN_PERSON_URN:
        erros.append("LINKEDIN_PERSON_URN não configurado.")
    elif not LINKEDIN_PERSON_URN.startswith("urn:li:person:"):
        erros.append(
            "LINKEDIN_PERSON_URN inválido: esperado urn:li:person:{id}."
        )

    if not LINKEDIN_API_VERSION or len(LINKEDIN_API_VERSION) != 6:
        erros.append(
            "LINKEDIN_API_VERSION inválida: use o formato YYYYMM."
        )

    return {"ok": not erros, "erros": erros}
