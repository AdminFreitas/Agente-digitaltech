"""Configuração do publicador de Página Facebook via Meta Graph API."""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")
FACEBOOK_ACCESS_TOKEN = os.getenv("FACEBOOK_ACCESS_TOKEN", "").strip()
FACEBOOK_PAGE_ID = os.getenv("FACEBOOK_PAGE_ID", "").strip()
META_GRAPH_API_VERSION = os.getenv("META_GRAPH_API_VERSION", "v27.0").strip()
FACEBOOK_API_BASE_URL = f"https://graph.facebook.com/{META_GRAPH_API_VERSION}"


def validar_configuracao():
    erros = []
    if not FACEBOOK_ACCESS_TOKEN:
        erros.append("FACEBOOK_ACCESS_TOKEN ausente.")
    if not FACEBOOK_PAGE_ID:
        erros.append("FACEBOOK_PAGE_ID ausente.")
    if not META_GRAPH_API_VERSION.startswith("v"):
        erros.append("META_GRAPH_API_VERSION inválida.")
    return {"ok": not erros, "erros": erros}
