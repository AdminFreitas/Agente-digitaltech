"""Valida tokens e IDs Meta sem criar containers ou publicar conteúdo."""
import sys
import requests


def _consultar(endpoint: str, token: str, fields: str, rede: str) -> dict:
    try:
        response = requests.get(
            endpoint,
            params={"access_token": token, "fields": fields},
            timeout=25,
        )
    except requests.RequestException as erro:
        raise RuntimeError(f"{rede}: falha de conexão durante validação.") from erro
    try:
        payload = response.json()
    except ValueError:
        payload = {}
    if not response.ok:
        erro = payload.get("error", {}) if isinstance(payload, dict) else {}
        mensagem = erro.get("message", "A Meta recusou a consulta.")
        raise RuntimeError(f"{rede}: HTTP {response.status_code}: {mensagem}")
    return payload


def validar_facebook() -> dict:
    from social.facebook.config import (
        FACEBOOK_ACCESS_TOKEN, FACEBOOK_PAGE_ID, FACEBOOK_API_BASE_URL,
    )
    if not FACEBOOK_ACCESS_TOKEN or not FACEBOOK_PAGE_ID:
        raise RuntimeError("Configure FACEBOOK_ACCESS_TOKEN e FACEBOOK_PAGE_ID.")
    dados = _consultar(
        f"{FACEBOOK_API_BASE_URL}/{FACEBOOK_PAGE_ID}",
        FACEBOOK_ACCESS_TOKEN, "id,name", "Facebook",
    )
    if str(dados.get("id")) != FACEBOOK_PAGE_ID:
        raise RuntimeError("O token não corresponde ao FACEBOOK_PAGE_ID configurado.")
    return {"rede": "facebook", "token_validado": True,
            "page_id": dados["id"], "page_name": dados.get("name")}


def validar_instagram() -> dict:
    from social.instagram.config import (
        INSTAGRAM_ACCESS_TOKEN, INSTAGRAM_BUSINESS_ACCOUNT_ID,
        INSTAGRAM_API_BASE_URL,
    )
    if not INSTAGRAM_ACCESS_TOKEN or not INSTAGRAM_BUSINESS_ACCOUNT_ID:
        raise RuntimeError(
            "Configure INSTAGRAM_ACCESS_TOKEN e INSTAGRAM_BUSINESS_ACCOUNT_ID."
        )
    dados = _consultar(
        f"{INSTAGRAM_API_BASE_URL}/{INSTAGRAM_BUSINESS_ACCOUNT_ID}",
        INSTAGRAM_ACCESS_TOKEN, "id,username,account_type", "Instagram",
    )
    if str(dados.get("id")) != INSTAGRAM_BUSINESS_ACCOUNT_ID:
        raise RuntimeError("O token não corresponde ao INSTAGRAM_BUSINESS_ACCOUNT_ID.")
    tipo = str(dados.get("account_type") or "").upper()
    if tipo and tipo not in {"BUSINESS", "MEDIA_CREATOR", "CREATOR"}:
        raise RuntimeError(f"Conta Instagram não profissional (account_type={tipo}).")
    return {"rede": "instagram", "token_validado": True,
            "instagram_id": dados["id"], "username": dados.get("username"),
            "account_type": tipo or "não informado"}


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in {"facebook", "instagram"}:
        raise SystemExit("Uso: python -m social.meta_preflight facebook|instagram")
    resultado = validar_facebook() if sys.argv[1] == "facebook" else validar_instagram()
    print(resultado, flush=True)
