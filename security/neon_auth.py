"""Validação de JWTs emitidos pelo Neon Auth (Managed Better Auth)."""
from __future__ import annotations

import os
import uuid
from functools import lru_cache
from typing import Any

import jwt
from jwt import PyJWKClient


@lru_cache(maxsize=1)
def _jwks_client() -> PyJWKClient:
    jwks_url = os.getenv("NEON_AUTH_JWKS_URL", "").strip()
    if not jwks_url:
        raise RuntimeError("NEON_AUTH_JWKS_URL não configurada.")
    return PyJWKClient(jwks_url, cache_jwk_set=True, lifespan=300)


def validar_bearer_token(authorization: str | None) -> dict[str, Any]:
    """Valida assinatura, expiração, papel autenticado e UUID do subject."""
    if not authorization:
        raise ValueError("Cabeçalho Authorization ausente.")

    scheme, separator, token = authorization.partition(" ")
    if not separator or scheme.lower() != "bearer" or not token.strip():
        raise ValueError("Bearer token ausente ou malformado.")

    signing_key = _jwks_client().get_signing_key_from_jwt(token.strip())
    claims = jwt.decode(
        token.strip(),
        signing_key.key,
        algorithms=["RS256", "ES256", "EdDSA"],
        options={"verify_aud": False},
        leeway=30,
    )

    if claims.get("role") != "authenticated":
        raise ValueError("Papel JWT não autorizado.")

    try:
        claims["sub"] = str(uuid.UUID(str(claims.get("sub", ""))))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError("Subject JWT inválido.") from exc

    return claims
