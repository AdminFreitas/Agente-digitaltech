"""Smoke tests de integração real com fontes públicas; sem credenciais e sem escrita."""

import os
import unittest

import feedparser
import requests

from agents.pesquisador import FEEDS_NOTICIAS_TECH


@unittest.skipUnless(os.getenv("RUN_LIVE_SOURCE_TESTS") == "1", "Integrações externas são executadas em etapa separada.")
class LiveSourceConnectivityTests(unittest.TestCase):
    def test_google_news_rss_returns_results_for_article_failure_topic(self):
        from urllib.parse import quote_plus

        query = (
            '("migration" OR "migração") '
            '("monolith" OR "monólito") '
            '("microservices" OR "microsserviços")'
        )
        url = (
            "https://news.google.com/rss/search?q=" + quote_plus(query)
            + "&hl=pt-BR&gl=BR&ceid=BR:pt-419"
        )
        response = requests.get(
            url,
            timeout=15,
            headers={"User-Agent": "DigitalTechSourceCheck/1.0", "Accept": "application/rss+xml, application/xml, text/xml"},
        )
        response.raise_for_status()
        parsed = feedparser.parse(response.content)
        self.assertTrue(
            parsed.entries,
            "Google News RSS não retornou fontes para o tema que falhou na rotina de Artigos",
        )

    def test_hacker_news_public_api_returns_live_story(self):
        base = "https://hacker-news.firebaseio.com/v0"
        response = requests.get(
            f"{base}/newstories.json",
            timeout=15,
            headers={"Accept": "application/json", "User-Agent": "DigitalTechSourceCheck/1.0"},
        )
        response.raise_for_status()
        ids = response.json()
        self.assertIsInstance(ids, list)
        self.assertTrue(ids, "Hacker News newstories retornou lista vazia")

        item_response = requests.get(
            f"{base}/item/{ids[0]}.json",
            timeout=15,
            headers={"Accept": "application/json", "User-Agent": "DigitalTechSourceCheck/1.0"},
        )
        item_response.raise_for_status()
        item = item_response.json()
        self.assertIsInstance(item, dict, "Hacker News não retornou um objeto de história.")
        self.assertEqual(item.get("type"), "story")
        self.assertTrue(item.get("title"))

    def test_gdelt_public_api_returns_parseable_article_list(self):
        params = {
            "query": "(technology OR artificial intelligence OR cybersecurity OR software OR cloud)",
            "mode": "ArtList",
            "format": "json",
            "maxrecords": 5,
            "sort": "DateDesc",
            "timespan": "72h",
        }
        response = requests.get(
            "https://api.gdeltproject.org/api/v2/doc/doc",
            params=params,
            timeout=20,
            headers={"User-Agent": "DigitalTechSourceCheck/1.0", "Accept": "application/json"},
        )
        if response.status_code == 429:
            self.skipTest(
                "GDELT respondeu HTTP 429: serviço alcançado, mas a consulta foi "
                "limitada por taxa; conteúdo não foi validado nesta execução."
            )
        response.raise_for_status()
        payload = response.json()
        self.assertIsInstance(payload, dict)
        self.assertIsInstance(payload.get("articles"), list, "GDELT não retornou a lista de artigos.")

    def test_every_configured_rss_feed_returns_parseable_entries(self):
        falhas = []
        for url in FEEDS_NOTICIAS_TECH:
            try:
                response = requests.get(
                    url,
                    timeout=15,
                    headers={"User-Agent": "DigitalTechSourceCheck/1.0", "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml"},
                )
                response.raise_for_status()
                parsed = feedparser.parse(response.content)
                if not parsed.entries:
                    falhas.append(f"{url}: feed sem entradas")
            except Exception as exc:
                falhas.append(f"{url}: {type(exc).__name__}")
        self.assertEqual(falhas, [], "Falhas em feeds RSS:\n" + "\n".join(falhas))


if __name__ == "__main__":
    unittest.main()
