"""Imagens editoriais do Radar Tech, com busca específica por item visual.

Este módulo é exclusivo do Radar Tech. Não altera o serviço de imagens dos
artigos/notícias. Usa a API pública e gratuita do Openverse; não usa geração
de imagem nem chaves de serviços pagos.
"""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

import requests

OPENVERSE_API = "https://api.openverse.org/v1/images/"
TIMEOUT = 12
MAX_VISUAL_ITEMS = 8
LICENCAS_PERMITIDAS = {"cc0", "pdm", "by", "by-sa", "by-nd"}
STOPWORDS = {"de", "da", "do", "das", "dos", "e", "com", "para", "modelo", "celular", "smartphone", "produto"}


class RadarImageError(ValueError):
    """Imagem específica não encontrada ou não validável."""


def _tokens(value: str) -> set[str]:
    return {
        token.lower()
        for token in re.findall(r"[\w]+", value, flags=re.UNICODE)
        if len(token) > 1 and token.lower() not in STOPWORDS
    }


def _https_publica(value: Any) -> str | None:
    if not isinstance(value, str) or len(value) > 4096:
        return None
    try:
        parsed = urlsplit(value.strip())
        if parsed.scheme.lower() != "https" or not parsed.hostname:
            return None
        if parsed.username or parsed.password or parsed.port not in (None, 443):
            return None
    except ValueError:
        return None
    return value.strip()


def buscar_imagem_item(nome: str, consulta: str, http_get=requests.get) -> dict[str, str]:
    """Retorna imagem licenciada cujo título/alt identifica o item pesquisado."""
    nome = " ".join(str(nome or "").split())[:180]
    consulta = " ".join(str(consulta or nome).split())[:240]
    tokens = _tokens(nome)
    if not nome or not tokens:
        raise RadarImageError("item_visual_sem_identificacao")

    response = http_get(
        OPENVERSE_API,
        params={"q": consulta, "page_size": 20, "mature": "false"},
        headers={"Accept": "application/json", "User-Agent": "DigitalTechRadar/1.0"},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    payload = response.json()
    results = payload.get("results", []) if isinstance(payload, dict) else []
    for item in results:
        if not isinstance(item, dict):
            continue
        url = _https_publica(item.get("url") or item.get("thumbnail"))
        if not url:
            continue
        licenca = str(item.get("license") or "").strip().lower()
        if licenca not in LICENCAS_PERMITIDAS:
            continue
        texto = " ".join(str(item.get(key) or "") for key in ("title", "alt", "description"))
        encontrados = _tokens(texto)
        # Não aceita imagem genérica: os termos distintivos do modelo precisam
        # aparecer nos metadados da própria imagem.
        if not tokens.issubset(encontrados):
            continue
        return {
            "produto": nome,
            "imagem_url": url,
            "imagem_alt": str(item.get("alt") or item.get("title") or nome)[:300],
            "imagem_fonte": "Openverse",
            "imagem_autor": str(item.get("creator") or "Autor não informado")[:180],
            "imagem_credito_url": _https_publica(item.get("foreign_landing_url")) or "https://openverse.org/",
            "imagem_licenca": licenca,
            "imagem_licenca_url": _https_publica(item.get("license_url")) or "https://creativecommons.org/licenses/",
        }
    raise RadarImageError(f"imagem_especifica_nao_encontrada:{nome}")


def buscar_imagens_radar(itens: list[dict[str, Any]], http_get=requests.get) -> list[dict[str, str]]:
    """Exige uma imagem correspondente para cada item visual declarado."""
    if not isinstance(itens, list) or not itens or len(itens) > MAX_VISUAL_ITEMS:
        raise RadarImageError("lista_de_itens_visuais_invalida")
    imagens = []
    nomes = set()
    for item in itens:
        if not isinstance(item, dict):
            raise RadarImageError("item_visual_invalido")
        nome = " ".join(str(item.get("nome") or "").split())
        consulta = " ".join(str(item.get("consulta") or nome).split())
        chave = nome.casefold()
        if not nome or chave in nomes:
            raise RadarImageError("item_visual_vazio_ou_duplicado")
        nomes.add(chave)
        try:
            imagens.append(buscar_imagem_item(nome, consulta, http_get=http_get))
        except RadarImageError:
            raise
        except Exception as exc:
            raise RadarImageError("servico_de_imagens_indisponivel") from exc
    return imagens
