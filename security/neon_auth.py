"""Validação estrita de JWTs emitidos pelo Neon Auth (Managed Better Auth)."""
from __future__ import annotations

import os
import uuid
from functools import lru_cache
from typing import Any
from urllib.parse import urlparse

import jwt
from jwt import PyJWKClient

# Managed Better Auth no Neon assina os JWTs com EdDSA/Ed25519.
_ALLOWED_ALGORITHMS = ("EdDSA",)


def _required_setting(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} não configurada.")
    return value


def _neon_auth_origin() -> str:
    """Retorna somente a origem do Auth URL; iss e aud não incluem /neondb/auth."""
    base_url = _required_setting("NEON_AUTH_BASE_URL")
    parsed = urlparse(base_url)
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
        raise RuntimeError("NEON_AUTH_BASE_URL deve ser uma URL HTTPS válida.")
    return f"{parsed.scheme}://{parsed.netloc}"


@lru_cache(maxsize=1)
def _jwks_client() -> PyJWKClient:
    jwks_url = _required_setting("NEON_AUTH_JWKS_URL")
    return PyJWKClient(jwks_url, cache_jwk_set=True, lifespan=300)


def validar_bearer_token(authorization: str | None) -> dict[str, Any]:
    """Valida assinatura EdDSA, expiração, issuer, audience, role e subject UUID."""
    if not authorization:
        raise ValueError("Cabeçalho Authorization ausente.")

    scheme, separator, token = authorization.partition(" ")
    if not separator or scheme.lower() != "bearer" or not token.strip():
        raise ValueError("Bearer token ausente ou malformado.")

    # Neon Managed Better Auth define iss e aud como a origem do Auth URL.
    # Os overrides são aceitos apenas quando coincidem com esse valor oficial.
    expected_origin = _neon_auth_origin()
    issuer = os.getenv("NEON_AUTH_ISSUER", "").strip() or expected_origin
    audience = os.getenv("NEON_AUTH_AUDIENCE", "").strip() or expected_origin
    if issuer != expected_origin:
        raise RuntimeError("NEON_AUTH_ISSUER deve ser a origem HTTPS de NEON_AUTH_BASE_URL.")
    if audience != expected_origin:
        raise RuntimeError("NEON_AUTH_AUDIENCE deve ser a origem HTTPS de NEON_AUTH_BASE_URL.")

    encoded = token.strip()
    signing_key = _jwks_client().get_signing_key_from_jwt(encoded)
    claims = jwt.decode(
        encoded,
        signing_key.key,
        algorithms=list(_ALLOWED_ALGORITHMS),
        issuer=issuer,
        audience=audience,
        options={
            "verify_signature": True,
            "verify_exp": True,
            "verify_iss": True,
            "verify_aud": True,
            "require": ["exp", "sub", "iss", "aud", "role"],
        },
        leeway=30,
    )

    if claims.get("role") != "authenticated":
        raise ValueError("Papel JWT não autorizado.")

    try:
        claims["sub"] = str(uuid.UUID(str(claims.get("sub", ""))))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError("Subject JWT inválido.") from exc

    return claims
