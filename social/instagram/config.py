"""Configuração do publicador da conta profissional via Meta Graph API."""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

INSTAGRAM_ACCESS_TOKEN = os.getenv("INSTAGRAM_ACCESS_TOKEN", "").strip()
INSTAGRAM_BUSINESS_ACCOUNT_ID = os.getenv("INSTAGRAM_BUSINESS_ACCOUNT_ID", "").strip()
INSTAGRAM_API_BASE_URL = "https://graph.facebook.com"
INSTAGRAM_API_VERSION = os.getenv("META_GRAPH_API_VERSION", "v27.0").strip()
