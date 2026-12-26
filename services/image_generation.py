"""Geração de imagens editoriais por provedores gratuitos.

A cadeia não usa modelos pagos. AI Horde é a primeira opção (workers voluntários);
Pollinations é o segundo fallback, selecionando exclusivamente modelos com preço zero.
Toda resposta é validada como imagem antes de ser devolvida.
"""
from __future__ import annotations

import os
import time
from urllib.parse import quote

import httpx

TIMEOUT = 30
HORDE_BASE = "https://aihorde.net/api/v2"


def _baixar_imagem(url: str, *, timeout: int = TIMEOUT) -> bytes:
    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        response = client.get(url, headers={"User-Agent": "DigitalTech/1.0"})
        response.raise_for_status()
        content_type = response.headers.get("Content-Type", "").split(";", 1)[0].lower()
        if not content_type.startswith("image/"):
            raise ValueError(f"Resposta do gerador não é imagem: {content_type or 'sem Content-Type'}.")
        if not response.content:
            raise ValueError("O gerador retornou uma imagem vazia.")
        return response.content


def _gerar_ai_horde(prompt: str, timeout_total: int = 60) -> bytes:
    """Usa a rede pública de workers voluntários do AI Horde."""
    headers = {
        "apikey": "0000000000",
        "Client-Agent": "DigitalTech:1.0:contact@digitaltech.digital",
        "Content-Type": "application/json",
    }
    payload = {
        "prompt": prompt,
        "params": {
            "width": 1024,
            "height": 576,
            "steps": 25,
            "cfg_scale": 7.0,
            "sampler_name": "k_euler_a",
            "n": 1,
        },
        "nsfw": False,
        "censor_nsfw": True,
    }
    with httpx.Client(timeout=TIMEOUT, follow_redirects=True) as client:
        response = client.post(f"{HORDE_BASE}/generate/async", headers=headers, json=payload)
        response.raise_for_status()
        request_id = str(response.json().get("id") or "").strip()
        if not request_id:
            raise RuntimeError("AI Horde não retornou o identificador da geração.")

        deadline = time.monotonic() + timeout_total
        while time.monotonic() < deadline:
            status_response = client.get(
                f"{HORDE_BASE}/generate/check/{request_id}",
                headers={"Client-Agent": headers["Client-Agent"]},
            )
            status_response.raise_for_status()
            status = status_response.json()
            if status.get("faulted"):
                raise RuntimeError("AI Horde informou falha na geração.")
            if status.get("done") or int(status.get("finished") or 0) >= 1:
                result_response = client.get(
                    f"{HORDE_BASE}/generate/status/{request_id}",
                    headers={"Client-Agent": headers["Client-Agent"]},
                )
                result_response.raise_for_status()
                generations = result_response.json().get("generations") or []
                if not generations:
                    raise RuntimeError("AI Horde concluiu sem entregar imagem.")
                image_value = str(generations[0].get("img") or "").strip()
                if image_value.startswith(("https://", "http://")):
                    return _baixar_imagem(image_value)
                raise RuntimeError("AI Horde retornou formato de imagem não reconhecido.")
            time.sleep(min(8, max(3, int(status.get("wait_time") or 5))))
    try:
        httpx.delete(
            f"{HORDE_BASE}/generate/status/{request_id}",
            headers=headers,
            timeout=10,
        )
    except Exception:
        pass
    raise TimeoutError("AI Horde excedeu o tempo máximo de espera.")


def _gerar_pollinations(prompt: str) -> bytes:
    """Usa somente modelos Pollinations com preço zero; nunca escolhe modelo pago."""
    api_key = os.getenv("POLLINATIONS_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "POLLINATIONS_API_KEY não configurada; não usar endpoint Classic "
            "com marca d'água como capa editorial."
        )

    modelo_configurado = os.getenv("POLLINATIONS_IMAGE_MODEL", "").strip()
    licenca_configurada = os.getenv("POLLINATIONS_IMAGE_MODEL_LICENSE", "").strip().lower()
    if not modelo_configurado or not licenca_configurada:
        raise RuntimeError(
            "Pollinations exige modelo e licença comercial previamente aprovados "
            "em POLLINATIONS_IMAGE_MODEL e POLLINATIONS_IMAGE_MODEL_LICENSE."
        )
    licencas_comerciais_permitidas = (
        "apache-2.0", "mit", "openrail-m", "creativeml open rail-m",
        "cc0", "cc-by-4.0", "cc by 4.0",
    )
    if not any(item in licenca_configurada for item in licencas_comerciais_permitidas):
        raise RuntimeError("Licença do modelo Pollinations não está na allowlist comercial.")

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Accept": "application/json",
        "User-Agent": "DigitalTech/1.0",
    }
    with httpx.Client(timeout=TIMEOUT, follow_redirects=True) as client:
        catalog_response = client.get(
            "https://gen.pollinations.ai/models",
            params={"free": "true", "category": "image"},
            headers=headers,
        )
        catalog_response.raise_for_status()
        catalog = catalog_response.json()
        if isinstance(catalog, dict):
            catalog = catalog.get("data") or catalog.get("models") or []
        if not isinstance(catalog, list):
            raise ValueError("Catálogo de modelos gratuitos Pollinations inválido.")

        gratuitos = []
        for model in catalog:
            if not isinstance(model, dict):
                continue
            pricing = model.get("pricing")
            if not isinstance(pricing, dict):
                continue
            custos = [
                float(value) for key, value in pricing.items()
                if key != "currency" and isinstance(value, (int, float))
            ]
            if not custos or any(value != 0 for value in custos):
                continue
            if model.get("paid_only") or model.get("required_safety"):
                continue
            nome = str(model.get("id") or model.get("name") or "").strip()
            if nome != modelo_configurado:
                continue
            licenca_catalogo = str(
                model.get("license") or model.get("license_name") or ""
            ).strip().lower()
            if licenca_catalogo and not any(
                item in licenca_catalogo for item in licencas_comerciais_permitidas
            ):
                continue
            if nome:
                gratuitos.append(nome)

        if not gratuitos:
            raise RuntimeError(
                "Modelo Pollinations configurado não está disponível com preço zero "
                "e licença comercial aprovada."
            )

        modelo = gratuitos[0]
        url = f"https://gen.pollinations.ai/image/{quote(prompt, safe='')}"
        response = client.get(
            url,
            params={"model": modelo, "width": 1024, "height": 576},
            headers={
                "Authorization": f"Bearer {api_key}",
                "Accept": "image/jpeg,image/png",
                "User-Agent": "DigitalTech/1.0",
            },
        )
        response.raise_for_status()
        content_type = response.headers.get("Content-Type", "").split(";", 1)[0].lower()
        if not content_type.startswith("image/") or not response.content:
            raise ValueError("Pollinations não retornou um arquivo de imagem válido.")
        return response.content


def gerar_imagem_ia(prompt: str) -> tuple[bytes, str]:
    """Tenta dois geradores gratuitos; retorna bytes e nome do provedor."""
    if not isinstance(prompt, str) or len(prompt.strip()) < 12:
        raise ValueError("Prompt insuficiente para gerar uma capa temática.")
    erros = []
    for provedor, funcao in (
        ("AI Horde", _gerar_ai_horde),
        ("Pollinations (modelo gratuito)", _gerar_pollinations),
    ):
        try:
            dados = funcao(prompt.strip())
            if dados:
                return dados, provedor
        except Exception as erro:
            erros.append(f"{provedor}: {str(erro)[:300]}")
    raise RuntimeError("Todos os geradores gratuitos falharam: " + " | ".join(erros))
