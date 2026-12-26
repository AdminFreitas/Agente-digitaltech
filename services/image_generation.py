"""Geração automática de capas por IA gratuita, usada após esgotar bancos de imagens.

Ordem: Cloudflare Workers AI (cota gratuita) e AI Horde (computação comunitária).
A função retorna bytes; o serviço de capas existente faz upload e validação final.
"""
from __future__ import annotations

import base64
import os
import time
from urllib.parse import quote

import httpx

_TIMEOUT = 45
_HORDE_URL = "https://aihorde.net/api"
_HEADERS = {
    "User-Agent": "DigitalTechBot/2.0 (https://digitaltech.digital/)",
    "Accept": "application/json",
}


def _validar_bytes(conteudo: bytes) -> bool:
    if not conteudo or len(conteudo) < 8:
        return False
    return (
        conteudo.startswith(b"\xff\xd8\xff")
        or conteudo.startswith(b"\x89PNG\r\n\x1a\n")
        or (conteudo[:4] == b"RIFF" and conteudo[8:12] == b"WEBP")
    )


def _prompt(titulo: str, contexto: str = "", categoria: str = "") -> str:
    assunto = " ".join(str(titulo or "").split())[:240]
    contexto = " ".join(str(contexto or "").split())[:500]
    categoria = " ".join(str(categoria or "").split())[:100]
    return (
        "Create an original editorial cover photograph for a Brazilian technology news website. "
        "Wide landscape 16:9 composition, realistic professional photography, visually clear main subject, "
        "natural cinematic lighting, detailed but uncluttered background. "
        f"Main subject: {assunto}. Context: {contexto}. Section: {categoria}. "
        "Do not include words, letters, captions, logos, trademarks, watermarks, signatures, UI text, "
        "brand marks, or recognizable copyrighted characters. No collage, no border."
    )


def _cloudflare(prompt: str) -> tuple[bytes, str] | None:
    habilitado = os.getenv("CLOUDFLARE_FREE_PLAN_ENABLED", "false").strip().casefold() == "true"
    account = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    if not habilitado or not account or not token:
        return None
    url = (
        "https://api.cloudflare.com/client/v4/accounts/"
        f"{account}/ai/run/@cf/black-forest-labs/flux-1-schnell"
    )
    response = httpx.post(
        url,
        headers={**_HEADERS, "Authorization": f"Bearer {token}"},
        json={"prompt": prompt, "steps": 4},
        timeout=120,
    )
    response.raise_for_status()
    payload = response.json()
    image = (payload.get("result") or {}).get("image")
    if not image:
        raise RuntimeError("Cloudflare Workers AI não retornou imagem.")
    content = base64.b64decode(image)
    if not _validar_bytes(content):
        raise RuntimeError("Cloudflare Workers AI retornou arquivo de imagem inválido.")
    return content, "Cloudflare Workers AI — FLUX.1 schnell (cota gratuita)"


def _aihorde(prompt: str) -> tuple[bytes, str] | None:
    headers = {
        **_HEADERS,
        "apikey": os.getenv("AI_HORDE_API_KEY", "0000000000").strip() or "0000000000",
        "Client-Agent": "DigitalTech:2.0: https://digitaltech.digital",
    }
    response = httpx.post(
        f"{_HORDE_URL}/v2/generate/async",
        headers=headers,
        json={
            "prompt": prompt,
            "params": {
                "width": 768,
                "height": 432,
                "steps": 25,
                "n": 1,
                "cfg_scale": 7,
                "sampler_name": "k_euler",
            },
            "nsfw": False,
            "censor_nsfw": True,
            "trusted_workers": False,
            "slow_workers": True,
        },
        timeout=_TIMEOUT,
    )
    response.raise_for_status()
    request_id = response.json().get("id")
    if not request_id:
        raise RuntimeError("AI Horde não retornou ID de geração.")

    deadline = time.monotonic() + 540
    while time.monotonic() < deadline:
        time.sleep(5)
        check = httpx.get(
            f"{_HORDE_URL}/v2/generate/check/{request_id}",
            headers=headers,
            timeout=_TIMEOUT,
        )
        check.raise_for_status()
        status = check.json()
        if status.get("faulted"):
            raise RuntimeError("AI Horde marcou a geração como falha.")
        if status.get("done"):
            result = httpx.get(
                f"{_HORDE_URL}/v2/generate/status/{request_id}",
                headers=headers,
                timeout=_TIMEOUT,
            )
            result.raise_for_status()
            generations = result.json().get("generations") or []
            if not generations:
                raise RuntimeError("AI Horde concluiu sem entregar imagem.")
            image_ref = generations[0].get("img")
            if not image_ref:
                raise RuntimeError("AI Horde não retornou o arquivo gerado.")
            if image_ref.startswith("data:") and "," in image_ref:
                content = base64.b64decode(image_ref.split(",", 1)[1])
            elif image_ref.startswith("https://"):
                download = httpx.get(image_ref, timeout=60, follow_redirects=True)
                download.raise_for_status()
                content = download.content
            else:
                try:
                    content = base64.b64decode(image_ref)
                except Exception as exc:
                    raise RuntimeError("Formato de imagem do AI Horde não reconhecido.") from exc
            if not _validar_bytes(content):
                raise RuntimeError("AI Horde retornou arquivo de imagem inválido.")
            return content, "AI Horde — geração comunitária gratuita"
    raise TimeoutError("AI Horde excedeu o tempo de espera da fila.")


def gerar_imagem_por_ia(
    titulo: str,
    contexto: str = "",
    categoria: str = "",
) -> tuple[bytes, str]:
    """Tenta duas IAs gratuitas; falha de um provedor não impede tentar o próximo."""
    prompt = _prompt(titulo, contexto, categoria)
    erros = []
    provedores = [("AI Horde", _aihorde)]
    # Cloudflare só é chamado quando o operador confirma explicitamente que
    # a conta está no plano Free. Assim, o fallback não gera cobrança acidental.
    if os.getenv("CLOUDFLARE_FREE_PLAN_ENABLED", "false").strip().casefold() == "true":
        provedores.insert(0, ("Cloudflare Workers AI", _cloudflare))
    for nome, gerador in provedores:
        try:
            resultado = gerador(prompt)
            if resultado:
                conteudo, fonte = resultado
                print(f"[Imagem IA] Geração concluída por {nome}.", flush=True)
                return conteudo, fonte
        except Exception as erro:
            erros.append(f"{nome}:{type(erro).__name__}")
            print(
                f"[Imagem IA] Provedor {nome} indisponível | tipo={type(erro).__name__}.",
                flush=True,
            )
    raise RuntimeError("Todos os geradores gratuitos falharam: " + ", ".join(erros))
