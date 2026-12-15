import json
import tempfile
import unittest
from pathlib import Path

from radar.last30days import carregar_sinais_last30days
from radar.analysis import avaliar_tendencia


class Last30DaysRadarTests(unittest.TestCase):
    def _write(self, payload):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "discovery.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def test_converts_only_public_https_evidence_and_preserves_provenance(self):
        path = self._write({
            "schema_version": "1.1",
            "kind": "discovery",
            "generated_at": "2026-12-15T10:00:00Z",
            "window_days": 30,
            "outcome": "ok",
            "results": [{
                "topic": "IA generativa",
                "why_spiking": "Discussão recente em comunidades técnicas.",
                "momentum": "building",
                "velocity_score": 0.82,
                "sources": ["reddit", "hackernews"],
                "evidence_urls": [
                    "https://reddit.com/r/example/1",
                    "http://example.com/insecure",
                    "https://user:pass@example.com/private",
                ],
            }],
        })
        signals = carregar_sinais_last30days(path)
        self.assertEqual(len(signals), 1)
        self.assertEqual(signals[0].topic, "IA generativa")
        self.assertEqual(signals[0].source_type, "last30days")
        self.assertEqual(signals[0].metrics["sources"], ["reddit", "hackernews"])
        self.assertEqual(signals[0].metrics["velocity_score"], 0.82)
        self.assertEqual(signals[0].source_url, "https://reddit.com/r/example/1")
        evaluation = avaliar_tendencia("IA generativa", signals, [{"metrics": {"stars": 100}}])
        self.assertAlmostEqual(evaluation.dimensions["confiabilidade"], 2 / 3, places=3)

    def test_nothing_solid_returns_no_signals(self):
        path = self._write({
            "schema_version": "1.1", "kind": "discovery", "outcome": "nothing-solid", "results": []
        })
        self.assertEqual(carregar_sinais_last30days(path), [])

    def test_missing_file_is_non_fatal(self):
        self.assertEqual(carregar_sinais_last30days("/tmp/arquivo-que-nao-existe.json"), [])

    def test_wrong_contract_is_rejected(self):
        path = self._write({"schema_version": "9.0", "kind": "discovery", "outcome": "ok", "results": []})
        with self.assertRaises(ValueError):
            carregar_sinais_last30days(path)

    def test_duplicate_topic_url_is_removed(self):
        row = {"topic": "Tópico", "evidence_urls": ["https://example.org/post", "https://example.org/post"]}
        path = self._write({"schema_version": "1.1", "kind": "discovery", "outcome": "ok", "results": [row]})
        self.assertEqual(len(carregar_sinais_last30days(path)), 1)


if __name__ == "__main__":
    unittest.main()
