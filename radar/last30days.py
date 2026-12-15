"""Adapta a exportação JSON do Last30Days ao modelo de sinais do Radar Tech.

O mecanismo Last30Days é executado separadamente em Python 3.12+. Este módulo
permanece compatível com o Python 3.11 do agente e apenas consome o JSON gerado.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from radar.models import RadarSignal

DISCOVERY_SCHEMA_VERSION = "1.1"
MAX_RESULTS = 20
MAX_URLS_PER_RESULT = 5


def carregar_sinais_last30days(
    json_path: str | Path | None,
    now: datetime | None = None,
) -> list[RadarSignal]:
    """Carrega evidências verificáveis do export de discovery do Last30Days.

    Arquivo ausente significa integração desabilitada/falha de coleta e não
    interrompe o Radar. Arquivo presente, mas inválido, gera ValueError para
    que o coletor registre a falha sem ocultá-la.
    """
    if not json_path:
        return []
    path = Path(json_path)
    if not path.is_file():
        return []

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("export_json_ilegivel") from exc

    if not isinstance(payload, dict):
        raise ValueError("export_json_formato_invalido")
    if payload.get("kind") != "discovery" or str(payload.get("schema_version")) != DISCOVERY_SCHEMA_VERSION:
        raise ValueError("contrato_last30days_incompativel")
    if payload.get("outcome") != "ok":
        return []

    gerado_em = _parse_datetime(payload.get("generated_at")) or now or datetime.now(timezone.utc)
    if gerado_em.tzinfo is None:
        gerado_em = gerado_em.replace(tzinfo=timezone.utc)
    gerado_em = gerado_em.astimezone(timezone.utc)
    try:
        janela = max(1, min(int(payload.get("window_days", 30)), 365))
    except (TypeError, ValueError):
        janela = 30
    inicio = gerado_em - timedelta(days=janela)

    resultados = payload.get("results")
    if not isinstance(resultados, list):
        raise ValueError("resultados_last30days_invalidos")

    sinais: list[RadarSignal] = []
    vistos: set[tuple[str, str]] = set()
    for resultado in resultados[:MAX_RESULTS]:
        if not isinstance(resultado, dict):
            continue
        topico = _texto(resultado.get("topic"), 180)
        if not topico:
            continue
        urls = resultado.get("evidence_urls")
        if not isinstance(urls, list):
            continue
        fontes = resultado.get("sources")
        fontes = [str(item)[:60] for item in fontes if isinstance(item, str)] if isinstance(fontes, list) else []
        momentum = _texto(resultado.get("momentum"), 40)
        velocidade = _numero(resultado.get("velocity_score"))
        engajamento = resultado.get("engagement")
        if not isinstance(engajamento, dict):
            engajamento = resultado.get("engagement_by_source", {})
        if not isinstance(engajamento, dict):
            engajamento = {}

        for url in urls[:MAX_URLS_PER_RESULT]:
            url_segura = _url_publica(url)
            if not url_segura:
                continue
            chave = (topico.casefold(), url_segura)
            if chave in vistos:
                continue
            vistos.add(chave)
            sinais.append(RadarSignal(
                topic=topico,
                title=_texto(resultado.get("why_spiking"), 240) or topico,
                summary=_texto(resultado.get("why_spiking"), 1000),
                source_type="last30days",
                source_name="Last30Days (pesquisa comunitária)",
                source_url=url_segura,
                observed_at=gerado_em,
                period_start=inicio,
                period_end=gerado_em,
                external_id=f"last30days:{topico.casefold()}:{url_segura}",
                metrics={
                    "momentum": momentum,
                    "velocity_score": velocidade,
                    "sources": fontes,
                    "engagement_by_source": engajamento,
                },
                raw={"provider": "last30days", "schema_version": DISCOVERY_SCHEMA_VERSION},
            ))
    return sinais


def _parse_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None


def _texto(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _numero(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _url_publica(value: Any) -> str | None:
    if not isinstance(value, str) or len(value) > 4096:
        return None
    url = value.strip()
    try:
        parsed = urlsplit(url)
        if parsed.scheme.lower() != "https" or not parsed.hostname:
            return None
        if parsed.username or parsed.password or parsed.port not in (None, 443):
            return None
    except ValueError:
        return None
    return url
