"""Configuração da conta profissional Instagram via Meta Graph API."""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")
INSTAGRAM_ACCESS_TOKEN = os.getenv("INSTAGRAM_ACCESS_TOKEN", "").strip()
INSTAGRAM_BUSINESS_ACCOUNT_ID = os.getenv("INSTAGRAM_BUSINESS_ACCOUNT_ID", "").strip()
META_GRAPH_API_VERSION = os.getenv("META_GRAPH_API_VERSION", "v27.0").strip()
INSTAGRAM_API_BASE_URL = f"https://graph.facebook.com/{META_GRAPH_API_VERSION}"


def validar_configuracao():
    erros = []
    if not INSTAGRAM_ACCESS_TOKEN:
        erros.append("INSTAGRAM_ACCESS_TOKEN ausente.")
    if not INSTAGRAM_BUSINESS_ACCOUNT_ID:
        erros.append("INSTAGRAM_BUSINESS_ACCOUNT_ID ausente.")
    if not META_GRAPH_API_VERSION.startswith("v"):
        erros.append("META_GRAPH_API_VERSION inválida.")
    return {"ok": not erros, "erros": erros}
