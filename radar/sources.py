from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import requests

from agents.pesquisador import FEEDS_NOTICIAS_TECH
from radar.config import RADAR_GITHUB_QUERIES, RADAR_HN_QUERIES, RADAR_LOOKBACK_DAYS, RADAR_SOURCE_TIMEOUT
from radar.models import RadarSignal


@dataclass
class SourceCollection:
    signals: list[RadarSignal] = field(default_factory=list)
    errors: list[dict[str, str]] = field(default_factory=list)


def _normalizar_topico(value: str) -> str:
    value = re.sub(r"[^\w\s-]", " ", (value or "").lower())
    return re.sub(r"\s+", " ", value).strip()[:180]


class RadarCollector:
    """Coleta fontes públicas gratuitas e integra resultados opcionais do Last30Days."""

    def __init__(
        self,
        fetch_json: Callable[[str], Any] | None = None,
        fetch_feed: Callable[[str], Any] | None = None,
        last30days_json: str | None = None,
    ):
        self.fetch_json = fetch_json or self._fetch_json
        self.fetch_feed = fetch_feed or self._fetch_feed
        self.last30days_json = last30days_json if last30days_json is not None else os.getenv("RADAR_LAST30DAYS_JSON")

    def collect(self, now: datetime | None = None) -> SourceCollection:
        agora = now or datetime.now(timezone.utc)
        result = SourceCollection()
        for query in RADAR_GITHUB_QUERIES:
            try:
                result.signals.extend(self._github_signals(query, agora))
            except Exception as exc:
                result.errors.append({"source": "github", "query": query, "error": type(exc).__name__})
        for feed_url in FEEDS_NOTICIAS_TECH:
            try:
                result.signals.extend(self._rss_signals(feed_url, agora))
            except Exception as exc:
                result.errors.append({"source": feed_url, "error": type(exc).__name__})
        for query in RADAR_HN_QUERIES:
            try:
                result.signals.extend(self._hackernews_signals(query, agora))
            except Exception as exc:
                result.errors.append({"source": "hackernews", "query": query, "error": type(exc).__name__})

        if self.last30days_json:
            try:
                from radar.last30days import carregar_sinais_last30days

                result.signals.extend(carregar_sinais_last30days(self.last30days_json, agora))
            except Exception as exc:
                result.errors.append({"source": "last30days", "error": type(exc).__name__})
        return result

    def _fetch_json(self, url: str) -> dict[str, Any]:
        response = requests.get(
            url,
            timeout=RADAR_SOURCE_TIMEOUT,
            headers={"Accept": "application/json", "User-Agent": "DigitalTechRadar/1.0"},
        )
        response.raise_for_status()
        return response.json()

    def _fetch_feed(self, url: str) -> Any:
        import feedparser

        response = requests.get(url, timeout=RADAR_SOURCE_TIMEOUT, headers={"User-Agent": "DigitalTechRadar/1.0"})
        response.raise_for_status()
        return feedparser.parse(response.content)

    def _github_signals(self, query: str, now: datetime) -> list[RadarSignal]:
        from urllib.parse import quote_plus

        endpoint = (
            "https://api.github.com/search/repositories?q=" + quote_plus(query)
            + "&sort=updated&order=desc&per_page=10"
        )
        data = self.fetch_json(endpoint)
        signals = []
        period_start = now - timedelta(days=RADAR_LOOKBACK_DAYS)
        for item in data.get("items", [])[:10]:
            full_name = str(item.get("full_name", "")).strip()
            url = str(item.get("html_url", "")).strip()
            if not full_name or not url:
                continue
            topic = _normalizar_topico(query)
            signals.append(RadarSignal(
                topic=topic,
                title=full_name,
                summary=str(item.get("description", "") or "").strip(),
                source_type="github",
                source_name="GitHub public API",
                source_url=url,
                observed_at=now,
                period_start=period_start,
                period_end=now,
                external_id=str(item.get("id", "") or full_name),
                metrics={
                    "stars": item.get("stargazers_count"),
                    "forks": item.get("forks_count"),
                    "open_issues": item.get("open_issues_count"),
                    "pushed_at": item.get("pushed_at"),
                    "created_at": item.get("created_at"),
                    "language": item.get("language"),
                    "topics": item.get("topics") if isinstance(item.get("topics"), list) else [],
                },
                raw={
                    "query": query,
                    "full_name": full_name,
                    "metadata": {
                        "description": str(item.get("description") or "").strip(),
                        "language": str(item.get("language") or "").strip(),
                        "topics": item.get("topics") if isinstance(item.get("topics"), list) else [],
                    },
                },
            ))
        return signals

    def _hackernews_signals(self, query: str, now: datetime) -> list[RadarSignal]:
        """Descobre artigos externos citados em histórias recentes do Hacker News."""
        from urllib.parse import quote_plus, urlsplit

        endpoint = (
            "https://hn.algolia.com/api/v1/search_by_date?query="
            + quote_plus(query)
            + "&tags=story&hitsPerPage=20"
        )
        data = self.fetch_json(endpoint)
        hits = data.get("hits", []) if isinstance(data, dict) else []
        inicio = now - timedelta(days=RADAR_LOOKBACK_DAYS)
        sinais = []
        for item in hits[:20]:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            title = str(item.get("title") or "").strip()
            try:
                parsed = urlsplit(url)
            except ValueError:
                continue
            host = (parsed.hostname or "").lower().rstrip(".")
            if (
                parsed.scheme.lower() not in {"http", "https"}
                or not host
                or host in {"news.ycombinator.com", "github.com", "reddit.com"}
                or not title
            ):
                continue
            try:
                timestamp = int(item.get("created_at_i") or 0)
                published = datetime.fromtimestamp(timestamp, tz=timezone.utc) if timestamp else now
            except (TypeError, ValueError, OSError):
                published = now
            if published < inicio or published > now + timedelta(minutes=5):
                continue
            sinais.append(RadarSignal(
                topic=_normalizar_topico(query),
                title=title,
                summary=str(item.get("story_text") or "").strip()[:1000],
                source_type="hackernews",
                source_name="Hacker News (Algolia)",
                source_url=url,
                observed_at=now,
                period_start=inicio,
                period_end=now,
                external_id=str(item.get("objectID") or url),
                metrics={
                    "points": item.get("points"),
                    "comments": item.get("num_comments"),
                    "published_at": published.isoformat(),
                },
                raw={
                    "provider": "hackernews_algolia",
                    "discussion_url": f"https://news.ycombinator.com/item?id={item.get('objectID')}",
                },
            ))
        return sinais

    def _rss_signals(self, feed_url: str, now: datetime) -> list[RadarSignal]:
        feed = self.fetch_feed(feed_url)
        source_name = str(getattr(feed.feed, "title", "") or feed_url)
        signals = []
        period_start = now - timedelta(days=RADAR_LOOKBACK_DAYS)
        for entry in getattr(feed, "entries", [])[:20]:
            title = str(entry.get("title", "") or "").strip()
            url = str(entry.get("link", "") or "").strip()
            if not title or not url.startswith(("http://", "https://")):
                continue
            published = str(entry.get("published", "") or entry.get("updated", "") or "")
            signals.append(RadarSignal(
                topic=_normalizar_topico(title),
                title=title,
                summary=re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(entry.get("summary", "") or ""))).strip()[:1000],
                source_type="rss",
                source_name=source_name,
                source_url=url,
                observed_at=now,
                period_start=period_start,
                period_end=now,
                external_id=str(entry.get("id", "") or url),
                metrics={"published": published},
                raw={"feed_url": feed_url},
            ))
        return signals