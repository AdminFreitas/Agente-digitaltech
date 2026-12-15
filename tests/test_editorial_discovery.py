import json
import tempfile
import unittest
from pathlib import Path

from editorial.discovery import (
    carregar_topicos_last30days,
    priorizar_pauta_com_tendencias,
    selecionar_topicos_artigo,
)


def payload(results, generated_at="2026-12-15T12:00:00Z"):
    return {
        "kind": "discovery",
        "schema_version": "1.1",
        "outcome": "ok",
        "generated_at": generated_at,
        "window_days": 30,
        "results": results,
    }


class Topic:
    def __init__(self, title, summary, score):
        self.titulo = title
        self.resumo = summary
        self.score = score
        self.componentes_score = {}


class EditorialDiscoveryTests(unittest.TestCase):
    def _load(self, data):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "discovery.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            return carregar_topicos_last30days(path, now=__import__("datetime").datetime(2026, 12, 15, 13, tzinfo=__import__("datetime").timezone.utc))

    def test_loads_only_topics_with_public_https_evidence(self):
        topics = self._load(payload([
            {"topic": "PostgreSQL vector search", "why_spiking": "Developers discuss vector search",
             "evidence_urls": ["https://example.com/post", "http://unsafe.example/post"],
             "sources": ["Hacker News", "GitHub"], "momentum": "rising", "velocity_score": 80},
            {"topic": "No evidence", "evidence_urls": ["javascript:alert(1)"]},
        ]))
        self.assertEqual(len(topics), 1)
        self.assertEqual(topics[0]["topic"], "PostgreSQL vector search")
        self.assertEqual(topics[0]["evidence_urls"], ["https://example.com/post"])

    def test_rejects_incompatible_schema(self):
        with self.assertRaises(ValueError):
            self._load({"kind": "discovery", "schema_version": "9", "outcome": "ok", "results": []})

    def test_article_topics_are_filtered_by_category(self):
        topics = self._load(payload([
            {"topic": "PostgreSQL vector search", "why_spiking": "database developers", "evidence_urls": ["https://example.com/db"], "sources": ["GitHub"], "velocity_score": 70},
            {"topic": "AI image generators", "why_spiking": "creative tools", "evidence_urls": ["https://example.com/ai"], "sources": ["HN"], "velocity_score": 90},
        ]))
        selected = selecionar_topicos_artigo(topics, "Banco de Dados")
        self.assertEqual([x["topic"] for x in selected], ["PostgreSQL vector search"])

    def test_news_trend_bonus_is_limited_and_preserves_unmatched_order(self):
        pauta = [Topic("PostgreSQL adds vector search", "Database release", 60), Topic("New smartphone camera", "Consumer device", 70)]
        topics = [{"topic": "PostgreSQL vector search", "why_spiking": "database developers", "score": 80}]
        ranked = priorizar_pauta_com_tendencias(pauta, topics)
        self.assertEqual(ranked[0].titulo, "PostgreSQL adds vector search")
        self.assertGreater(ranked[0].score, 60)
        self.assertEqual(ranked[1].score, 70)

    def test_missing_topics_leave_news_queue_unchanged(self):
        pauta = [Topic("First", "Summary", 10)]
        self.assertIs(priorizar_pauta_com_tendencias(pauta, []), pauta)


if __name__ == "__main__":
    unittest.main()
