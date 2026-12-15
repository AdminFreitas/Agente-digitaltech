"""Autenticação explícita para operações administrativas."""
from __future__ import annotations

import hmac
import os

from dotenv import load_dotenv

load_dotenv()


def _enabled() -> bool:
    return os.getenv("REQUIRE_API_KEY", "true").strip().lower() in {"1", "true", "yes", "on"}


def _allowed_keys() -> list[str]:
    return [item.strip() for item in os.getenv("ALLOWED_API_KEYS", "").split(",") if item.strip()]


def validar_api_key(value: str | None) -> tuple[bool, int, str]:
    if not _enabled():
        return True, 200, "disabled_by_configuration"
    keys = _allowed_keys()
    if not keys:
        return False, 503, "API administrativa sem chave configurada"
    if not value or not any(hmac.compare_digest(value, key) for key in keys):
        return False, 401, "Credencial administrativa inválida ou ausente"
    return True, 200, "ok"
