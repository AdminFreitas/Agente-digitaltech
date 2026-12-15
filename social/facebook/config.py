"""Configuração do publicador da Página via Meta Graph API."""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

FACEBOOK_ACCESS_TOKEN = os.getenv("FACEBOOK_ACCESS_TOKEN", "").strip()
FACEBOOK_PAGE_ID = os.getenv("FACEBOOK_PAGE_ID", "").strip()
FACEBOOK_API_BASE_URL = "https://graph.facebook.com"
FACEBOOK_API_VERSION = os.getenv("META_GRAPH_API_VERSION", "v27.0").strip()
