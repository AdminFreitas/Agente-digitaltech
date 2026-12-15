"""Descoberta editorial compartilhada a partir do export Last30Days.

O módulo consome apenas o JSON versionado da skill. Não coleta volume de buscas
nem afirma que um tópico é tendência do Google: calcula prioridade editorial
com base nos sinais e evidências efetivamente presentes no export.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

SCHEMA_VERSION = "1.1"
MAX_RESULTS = 30
STOPWORDS = {
    "a", "o", "as", "os", "um", "uma", "de", "da", "do", "das", "dos",
    "em", "no", "na", "nos", "nas", "para", "por", "com", "sem", "e",
    "ou", "que", "como", "mais", "sobre", "the", "and", "for", "with",
    "from", "this", "that", "new", "now", "latest", "technology", "tech",
    "news", "update", "updates", "trending", "trend",
}
CATEGORY_TERMS = {
    "inteligência artificial": {"ia", "ai", "artificial", "intelligence", "llm", "model", "models", "agent", "agents", "machine", "learning"},
    "programação": {"programming", "developer", "developers", "coding", "code", "python", "javascript", "typescript", "rust", "java", "software", "framework"},
    "banco de dados": {"database", "databases", "sql", "postgres", "postgresql", "mysql", "mongodb", "redis", "vector", "query"},
    "cibersegurança": {"security", "cybersecurity", "vulnerability", "vulnerabilities", "malware", "ransomware", "phishing", "privacy", "breach"},
    "cloud e devops": {"cloud", "devops", "kubernetes", "docker", "aws", "azure", "serverless", "infrastructure", "deployment"},
    "desenvolvimento web": {"web", "frontend", "backend", "react", "nextjs", "tanstack", "browser", "api", "javascript"},
    "engenharia de software": {"software", "architecture", "testing", "tests", "engineering", "api", "design", "developer"},
    "open source": {"open", "source", "opensource", "github", "linux", "community", "repository"},
    "carreira": {"career", "jobs", "job", "skills", "developer", "programming", "salary"},
}


def _tokens(value: Any) -> set[str]:
    text = str(value or "").lower()
    words = re.findall(r"[a-z0-9á-ú+#.]{2,}", text)
    return {w.strip(".") for w in words if w not in STOPWORDS and len(w.strip(".")) > 1}


def _public_https_url(value: Any) -> str | None:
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


def _parse_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        result = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if result.tzinfo is None:
        result = result.replace(tzinfo=timezone.utc)
    return result.astimezone(timezone.utc)


def _score_result(result: dict[str, Any]) -> float:
    velocity = result.get("velocity_score")
    if isinstance(velocity, bool) or not isinstance(velocity, (int, float)):
        velocity_norm = 0.0
    else:
        velocity_norm = float(velocity)
        if velocity_norm > 1:
            velocity_norm /= 100.0
        velocity_norm = max(0.0, min(1.0, velocity_norm))

    sources = result.get("sources")
    source_count = len({str(s).strip().lower() for s in sources if str(s).strip()}) if isinstance(sources, list) else 0
    source_norm = min(1.0, source_count / 5.0)

    momentum = str(result.get("momentum") or "").lower()
    momentum_norm = 1.0 if any(x in momentum for x in ("accelerat", "surging", "rapid", "high", "rising", "spiking")) else (
        0.65 if any(x in momentum for x in ("steady", "moderate", "growing", "increasing")) else 0.0
    )
    return round(100 * (0.45 * velocity_norm + 0.30 * source_norm + 0.25 * momentum_norm), 2)


def carregar_topicos_last30days(path: str | Path | None = None, now: datetime | None = None) -> list[dict[str, Any]]:
    """Lê tópicos recentes e evidências; arquivo ausente/falha da skill = lista vazia."""
    source = path or None
    if not source:
        import os
        source = os.getenv("DIGITALTECH_LAST30DAYS_JSON")
    if not source:
        return []
    file_path = Path(source)
    if not file_path.is_file():
        return []
    try:
        payload = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("export_last30days_ilegivel") from exc

    if not isinstance(payload, dict) or payload.get("kind") != "discovery":
        raise ValueError("export_last30days_formato_invalido")
    if str(payload.get("schema_version")) != SCHEMA_VERSION:
        raise ValueError("export_last30days_schema_incompativel")
    if payload.get("outcome") != "ok":
        return []

    generated_at = _parse_datetime(payload.get("generated_at"))
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    current = current.astimezone(timezone.utc)
    if generated_at and (generated_at > current + timedelta(hours=1) or current - generated_at > timedelta(days=32)):
        return []

    results = payload.get("results")
    if not isinstance(results, list):
        raise ValueError("export_last30days_resultados_invalidos")

    topics: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in results[:MAX_RESULTS]:
        if not isinstance(item, dict):
            continue
        topic = " ".join(str(item.get("topic") or "").split())[:180]
        key = topic.casefold()
        if not topic or key in seen:
            continue
        urls_raw = item.get("evidence_urls")
        urls = []
        if isinstance(urls_raw, list):
            urls = list(dict.fromkeys(u for u in (_public_https_url(x) for x in urls_raw[:10]) if u))
        if not urls:
            continue
        seen.add(key)
        sources_raw = item.get("sources")
        sources = list(dict.fromkeys(str(s).strip()[:100] for s in sources_raw if isinstance(s, str) and s.strip())) if isinstance(sources_raw, list) else []
        topics.append({
            "topic": topic,
            "why_spiking": " ".join(str(item.get("why_spiking") or "").split())[:1000],
            "evidence_urls": urls,
            "sources": sources,
            "momentum": str(item.get("momentum") or "")[:60],
            "velocity_score": item.get("velocity_score") if isinstance(item.get("velocity_score"), (int, float)) and not isinstance(item.get("velocity_score"), bool) else None,
            "score": _score_result(item),
            "generated_at": generated_at.isoformat() if generated_at else None,
            "window_days": payload.get("window_days", 30),
        })
    return sorted(topics, key=lambda x: x["score"], reverse=True)


def selecionar_topicos_artigo(topics: list[dict[str, Any]], category: str, limit: int = 5) -> list[dict[str, Any]]:
    """Seleciona sinais alinhados à categoria para inspirar pautas evergreen."""
    category_key = str(category or "").strip().lower()
    terms = CATEGORY_TERMS.get(category_key, _tokens(category_key))
    ranked = []
    for topic in topics:
        topic_terms = _tokens(topic.get("topic")) | _tokens(topic.get("why_spiking"))
        if not topic_terms:
            continue
        overlap = len(terms & topic_terms) / max(1, len(terms))
        if overlap <= 0:
            continue
        ranked.append((float(topic.get("score") or 0) + overlap * 30, topic))
    ranked.sort(key=lambda row: row[0], reverse=True)
    return [item for _, item in ranked[:max(1, limit)]]


def priorizar_pauta_com_tendencias(pauta: list[Any], topics: list[dict[str, Any]]) -> list[Any]:
    """Aplica bônus limitado a notícias alinhadas aos sinais recentes, sem furar filtros."""
    if not pauta or not topics:
        return pauta
    for item in pauta:
        title = getattr(item, "titulo", "") or getattr(item, "title", "")
        summary = getattr(item, "resumo", "") or getattr(item, "summary", "")
        candidate_terms = _tokens(f"{title} {summary}")
        best = 0.0
        for topic in topics:
            topic_terms = _tokens(f"{topic.get('topic', '')} {topic.get('why_spiking', '')}")
            if len(topic_terms) < 2 or not candidate_terms:
                continue
            coverage = len(candidate_terms & topic_terms) / len(topic_terms)
            best = max(best, min(1.0, coverage))
        if best >= 0.25:
            boost = round(min(10.0, best * 10.0), 2)
            item.score = float(item.score) + boost
            components = getattr(item, "componentes_score", None)
            if isinstance(components, dict):
                components["last30days"] = boost
    return sorted(pauta, key=lambda item: float(getattr(item, "score", 0)), reverse=True)
