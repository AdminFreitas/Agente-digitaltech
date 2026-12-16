"""Validação operacional isolada da integração Openverse do Radar Tech.

Não executa pipeline, banco de dados, publicação ou distribuição social.
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import requests
from radar.images import RadarImageError, buscar_imagem_item


def emit(event: dict) -> None:
    print(json.dumps(event, ensure_ascii=False, sort_keys=True), flush=True)


def main() -> int:
    nome = " ".join(os.getenv("OPENVERSE_PRODUCT_NAME", "Raspberry Pi 5").split())
    consulta = " ".join(os.getenv("OPENVERSE_SEARCH_QUERY", "Raspberry Pi 5 product photo").split())
    if not nome or len(nome) > 180:
        raise SystemExit("OPENVERSE_PRODUCT_NAME deve conter entre 1 e 180 caracteres.")
    if not consulta or len(consulta) > 200:
        raise SystemExit("OPENVERSE_SEARCH_QUERY deve conter entre 1 e 200 caracteres.")

    eventos: list[dict] = []
    tentativas_por_termo: dict[str, int] = {}
    primeira_consulta = consulta
    inicio_total = time.monotonic()

    emit({
        "event": "validation_started",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "target": "Openverse public API",
        "operation": "single image lookup",
        "database_enabled": False,
        "publishing_enabled": False,
        "social_distribution_enabled": False,
    })

    def instrumented_get(url: str, **kwargs):
        termo = str((kwargs.get("params") or {}).get("q") or "")
        tentativas_por_termo[termo] = tentativas_por_termo.get(termo, 0) + 1
        tentativa = tentativas_por_termo[termo]
        papel = "primary" if termo == primeira_consulta else "fallback"
        inicio = time.monotonic()
        try:
            response = requests.get(url, **kwargs)
            duracao_ms = round((time.monotonic() - inicio) * 1000)
            evento = {
                "event": "http_response",
                "query_role": papel,
                "attempt": tentativa,
                "http_status": response.status_code,
                "latency_ms": duracao_ms,
            }
            eventos.append(evento)
            emit(evento)
            return response
        except requests.RequestException as exc:
            duracao_ms = round((time.monotonic() - inicio) * 1000)
            evento = {
                "event": "http_exception",
                "query_role": papel,
                "attempt": tentativa,
                "http_status": getattr(getattr(exc, "response", None), "status_code", None),
                "latency_ms": duracao_ms,
                "error_type": type(exc).__name__,
            }
            eventos.append(evento)
            emit(evento)
            raise

    resultado = None
    erro = None
    try:
        resultado = buscar_imagem_item(nome, consulta, http_get=instrumented_get)
    except RadarImageError as exc:
        erro = str(exc)
    except Exception as exc:  # diagnóstico controlado; não expõe mensagem potencialmente sensível
        erro = f"unexpected_{type(exc).__name__}"

    total_ms = round((time.monotonic() - inicio_total) * 1000)
    fallback_usado = any(event["query_role"] == "fallback" for event in eventos)
    status_codes = [event["http_status"] for event in eventos if event.get("http_status") is not None]
    relatorio = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "success": resultado is not None,
        "product_name": nome,
        "primary_query_length": len(consulta),
        "http_requests": len(eventos),
        "http_statuses": status_codes,
        "attempts_by_query_role": {
            "primary": sum(1 for event in eventos if event["query_role"] == "primary"),
            "fallback": sum(1 for event in eventos if event["query_role"] == "fallback"),
        },
        "fallback_used": fallback_usado,
        "total_duration_ms": total_ms,
        "request_events": eventos,
        "error": erro,
        "image": None if resultado is None else {
            "image_url": resultado["imagem_url"],
            "image_host": urlsplit(resultado["imagem_url"]).hostname,
            "alt": resultado["imagem_alt"],
            "author": resultado["imagem_autor"],
            "license": resultado["imagem_licenca"],
            "license_url": resultado["imagem_licenca_url"],
            "source_page": resultado["imagem_credito_url"],
        },
    }

    output = Path(os.getenv("GITHUB_WORKSPACE", str(ROOT))) / "openverse-live-report.json"
    output.write_text(json.dumps(relatorio, ensure_ascii=False, indent=2), encoding="utf-8")
    emit({"event": "validation_summary", **relatorio, "report_file": output.name})
    return 0 if resultado is not None else 1


if __name__ == "__main__":
    raise SystemExit(main())
