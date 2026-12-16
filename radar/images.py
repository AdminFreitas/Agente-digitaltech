"""Imagens editoriais do Radar Tech, com busca específica por item visual.

Este módulo é exclusivo do Radar Tech. Não altera o serviço de imagens dos
artigos/notícias. Usa a API pública e gratuita do Openverse; não usa geração
de imagem nem chaves de serviços pagos.
"""
from __future__ import annotations

import logging
import math
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import re
import time
import unicodedata
from typing import Any
from urllib.parse import urlsplit

import requests

OPENVERSE_API = "https://api.openverse.org/v1/images/"
TIMEOUT = 12
REQUEST_ATTEMPTS = 2
RETRY_DELAY_SECONDS = 0.5
MAX_RETRY_AFTER_SECONDS = 30
MAX_VISUAL_ITEMS = 8
LICENCAS_PERMITIDAS = {"cc0", "pdm", "by", "by-sa", "by-nd"}
STOPWORDS = {
    "de", "da", "do", "das", "dos", "e", "com", "para", "modelo",
    "celular", "smartphone", "produto", "foto", "imagem", "oficial",
    "the", "and", "for", "with", "photo", "image",
}

logger = logging.getLogger(__name__)


class RadarImageError(ValueError):
    """Imagem específica não encontrada ou não validável."""


def _normalizar_texto(value: str) -> str:
    texto = unicodedata.normalize("NFKD", str(value or ""))
    return "".join(char for char in texto if not unicodedata.combining(char)).casefold()


def _tokens(value: str) -> set[str]:
    texto = _normalizar_texto(value)
    return {
        token
        for token in re.findall(r"[\w]+", texto, flags=re.UNICODE)
        if (len(token) > 1 or token.isdigit()) and token not in STOPWORDS
    }


def _corresponde_ao_item(tokens: set[str], encontrados: set[str]) -> tuple[bool, int]:
    """Aceita pequenas variações descritivas, mas exige identificadores de modelo."""
    if not tokens:
        return False, 0

    identificadores = {token for token in tokens if any(char.isdigit() for char in token)}
    if not identificadores.issubset(encontrados):
        return False, 0

    minimo = 1 if len(tokens) == 1 else 2 if len(tokens) == 2 else math.ceil(len(tokens) * 0.75)
    cobertura = len(tokens.intersection(encontrados))
    return cobertura >= minimo, cobertura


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


def _status_http(exc: Exception) -> int | None:
    response = getattr(exc, "response", None)
    status = getattr(response, "status_code", None)
    return status if isinstance(status, int) else None


def _erro_repetivel(exc: Exception) -> bool:
    if isinstance(exc, (requests.exceptions.Timeout, requests.exceptions.ConnectionError)):
        return True
    status = _status_http(exc)
    if status == 429 or (status is not None and 500 <= status <= 599):
        return True
    # Resposta temporariamente truncada/inválida: uma nova tentativa pode recuperá-la.
    return isinstance(exc, ValueError)



def _tempo_espera_retry(exc: Exception, tentativa: int) -> float:
    """Respeita Retry-After em 429, limitando a espera a 30 segundos."""
    if _status_http(exc) == 429:
        response = getattr(exc, "response", None)
        headers = getattr(response, "headers", {}) or {}
        retry_after = headers.get("Retry-After")
        if retry_after is not None:
            try:
                segundos = float(retry_after)
            except (TypeError, ValueError):
                try:
                    data_retry = parsedate_to_datetime(str(retry_after))
                    if data_retry.tzinfo is None:
                        data_retry = data_retry.replace(tzinfo=timezone.utc)
                    segundos = (data_retry - datetime.now(timezone.utc)).total_seconds()
                except (TypeError, ValueError, OverflowError):
                    segundos = RETRY_DELAY_SECONDS * tentativa
            return min(MAX_RETRY_AFTER_SECONDS, max(0.0, segundos))
    return RETRY_DELAY_SECONDS * tentativa


def _consultar_openverse(termo: str, http_get) -> list[dict[str, Any]]:
    """Consulta o Openverse com retry limitado e diagnóstico sem dados sensíveis."""
    for tentativa in range(1, REQUEST_ATTEMPTS + 1):
        inicio = time.monotonic()
        try:
            response = http_get(
                OPENVERSE_API,
                params={"q": termo, "page_size": 40, "mature": "false"},
                headers={"Accept": "application/json", "User-Agent": "DigitalTechRadar/1.0"},
                timeout=TIMEOUT,
            )
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
                raise ValueError("resposta_openverse_formato_invalido")
            return payload["results"]
        except Exception as exc:
            status = _status_http(exc)
            duracao_ms = round((time.monotonic() - inicio) * 1000)
            logger.warning(
                "Falha na consulta Openverse: tipo=%s status_http=%s tentativa=%s/%s duracao_ms=%s",
                type(exc).__name__,
                status if status is not None else "indisponivel",
                tentativa,
                REQUEST_ATTEMPTS,
                duracao_ms,
            )
            if tentativa >= REQUEST_ATTEMPTS or not _erro_repetivel(exc):
                raise
            time.sleep(_tempo_espera_retry(exc, tentativa))
    raise RuntimeError("fluxo_de_retry_openverse_invalido")


def buscar_imagem_item(nome: str, consulta: str, http_get=requests.get) -> dict[str, str]:
    """Retorna a melhor imagem licenciada que identifica o produto/assunto."""
    nome = " ".join(str(nome or "").split())[:180]
    consulta = " ".join(str(consulta or nome).split())[:240]
    tokens = _tokens(nome)
    if not nome or not tokens:
        raise RadarImageError("item_visual_sem_identificacao")

    consultas = list(dict.fromkeys([consulta, nome]))
    melhor: tuple[tuple[int, int], dict[str, str]] | None = None
    erro_servico: Exception | None = None

    for termo in consultas:
        try:
            results = _consultar_openverse(termo, http_get)
        except Exception as exc:
            erro_servico = exc
            status = _status_http(exc)
            # Erros HTTP permanentes (4xx exceto 429) não melhoram com outra consulta.
            if status is not None and not _erro_repetivel(exc):
                raise RadarImageError("servico_de_imagens_indisponivel") from exc
            continue

        for item in results:
            if not isinstance(item, dict):
                continue
            url = _https_publica(item.get("url") or item.get("thumbnail"))
            if not url:
                continue
            licenca = str(item.get("license") or "").strip().lower()
            if licenca not in LICENCAS_PERMITIDAS:
                continue

            texto = " ".join(
                str(item.get(key) or "")
                for key in ("title", "alt", "description")
            )
            encontrados = _tokens(texto)
            corresponde, cobertura = _corresponde_ao_item(tokens, encontrados)
            if not corresponde:
                continue

            credito_url = _https_publica(item.get("foreign_landing_url"))
            licenca_url = _https_publica(item.get("license_url"))
            imagem = {
                "produto": nome,
                "imagem_url": url,
                "imagem_alt": str(item.get("alt") or item.get("title") or nome)[:300],
                "imagem_fonte": "Openverse",
                "imagem_autor": str(item.get("creator") or "Autor não informado")[:180],
                "imagem_credito_url": credito_url or "https://openverse.org/",
                "imagem_licenca": licenca,
                "imagem_licenca_url": licenca_url or "https://creativecommons.org/licenses/",
            }
            # Prioriza metadados que identificam mais termos do nome solicitado.
            pontuacao = (cobertura, int(bool(_tokens(str(item.get("title") or "")) & tokens)))
            if cobertura == len(tokens):
                return imagem
            if melhor is None or pontuacao > melhor[0]:
                melhor = (pontuacao, imagem)

    if melhor is not None:
        return melhor[1]
    if erro_servico is not None:
        raise RadarImageError("servico_de_imagens_indisponivel") from erro_servico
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
        chave = _normalizar_texto(nome)
        if not nome or chave in nomes:
            raise RadarImageError("item_visual_vazio_ou_duplicado")
        nomes.add(chave)
        try:
            imagens.append(buscar_imagem_item(nome, consulta, http_get=http_get))
        except RadarImageError:
            raise
        except Exception as exc:
            raise RadarImageError("servico_de_imagens_indisponivel") from exc
    if len(imagens) != len(itens):
        raise RadarImageError("quantidade_de_imagens_incompleta")
    return imagens
