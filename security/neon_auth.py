"""Validação estrita de JWTs emitidos pelo Neon Auth (Better Auth)."""
from __future__ import annotations

import os
import uuid
from functools import lru_cache
from typing import Any

import jwt
from jwt import PyJWKClient

_ALLOWED_ALGORITHMS = ("RS256", "ES256", "EdDSA")


def _required_setting(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} não configurada.")
    return value


@lru_cache(maxsize=1)
def _jwks_client() -> PyJWKClient:
    jwks_url = _required_setting("NEON_AUTH_JWKS_URL")
    return PyJWKClient(jwks_url, cache_jwk_set=True, lifespan=300)


def validar_bearer_token(authorization: str | None) -> dict[str, Any]:
    """Valida assinatura, expiração, issuer, audience, role e subject UUID."""
    if not authorization:
        raise ValueError("Cabeçalho Authorization ausente.")

    scheme, separator, token = authorization.partition(" ")
    if not separator or scheme.lower() != "bearer" or not token.strip():
        raise ValueError("Bearer token ausente ou malformado.")

    issuer = _required_setting("NEON_AUTH_ISSUER")
    audience = _required_setting("NEON_AUTH_AUDIENCE")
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
            "require": ["exp", "sub", "iss", "aud"],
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
