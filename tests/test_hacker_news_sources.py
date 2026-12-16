import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from agents import pesquisador


class HackerNewsSourceTests(unittest.TestCase):
    def test_uses_official_public_api_and_deduplicates_story_ids(self):
        now = int(datetime.now(timezone.utc).timestamp())
        payloads = {
            "newstories": [101, 102],
            "topstories": [102, 103],
            101: {"id": 101, "type": "story", "title": "Python database tooling", "url": "https://example.com/python-db", "time": now - 3600, "score": 42, "descendants": 12},
            102: {"id": 102, "type": "story", "title": "Deleted story", "url": "https://example.com/deleted", "time": now - 1800, "deleted": True},
            103: {"id": 103, "type": "comment", "title": "Not a story", "time": now - 900},
        }

        def fake_get(url, **kwargs):
            key = url.rsplit("/", 1)[-1].replace(".json", "")
            data = payloads.get(key)
            if data is None:
                data = payloads[int(key)]
            response = type("Response", (), {
                "json": lambda self: data,
                "raise_for_status": lambda self: None,
            })()
            return response

        with patch("agents.pesquisador.requests.get", side_effect=fake_get) as get:
            candidatos = pesquisador._buscar_candidatos_hacker_news(max_itens=10)

        self.assertEqual(len(candidatos), 1)
        candidato = candidatos[0]
        self.assertEqual(candidato.fonte, "Hacker News")
        self.assertEqual(candidato.guid, "hn:101")
        self.assertEqual(candidato.link, "https://example.com/python-db")
        self.assertIn("42 pontos", candidato.resumo)
        self.assertIn("12 comentários", candidato.resumo)
        self.assertTrue(all(call.kwargs["timeout"] == 8 for call in get.call_args_list))
        self.assertEqual(sum("/item/" in call.args[0] for call in get.call_args_list), 3)

    def test_falls_back_to_hacker_news_item_url_when_story_has_no_external_url(self):
        now = int(datetime.now(timezone.utc).timestamp())
        def fake_get(url, **kwargs):
            if "/newstories" in url:
                data = [501]
            elif "/topstories" in url:
                data = []
            else:
                data = {"id": 501, "type": "story", "title": "PostgreSQL indexing for developers", "time": now}
            return type("Response", (), {"json": lambda self: data, "raise_for_status": lambda self: None})()

        with patch("agents.pesquisador.requests.get", side_effect=fake_get):
            candidatos = pesquisador._buscar_candidatos_hacker_news(max_itens=5)
        self.assertEqual(len(candidatos), 1)
        self.assertEqual(candidatos[0].link, "https://news.ycombinator.com/item?id=501")

    def test_parses_iso_timestamp_with_fractional_seconds(self):
        published = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat(timespec="milliseconds")
        recencia = pesquisador._calcular_recencia_horas(published)
        self.assertGreaterEqual(recencia, 1.9)
        self.assertLessEqual(recencia, 2.1)

    def test_source_catalog_contains_curated_security_feeds(self):
        self.assertIn("https://www.microsoft.com/en-us/security/blog/feed/", pesquisador.FEEDS_NOTICIAS_TECH)
        self.assertIn("https://aws.amazon.com/blogs/security/feed/", pesquisador.FEEDS_NOTICIAS_TECH)
        self.assertIn("https://github.blog/category/security/feed/", pesquisador.FEEDS_NOTICIAS_TECH)
        self.assertIn("https://projectzero.google/feed.xml", pesquisador.FEEDS_NOTICIAS_TECH)
        self.assertIn("https://isc.sans.edu/rssfeed.xml", pesquisador.FEEDS_NOTICIAS_TECH)

    def test_hacker_news_candidates_keep_going_when_api_is_unavailable(self):
        with patch("agents.pesquisador.requests.get", side_effect=TimeoutError("timeout")):
            candidatos = pesquisador._buscar_candidatos_hacker_news()
        self.assertEqual(candidatos, [])


if __name__ == "__main__":
    unittest.main()
