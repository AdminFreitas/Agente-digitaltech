import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

from agents import pesquisador


class GdeltCollectorTests(unittest.TestCase):
    @patch("agents.pesquisador.requests.get")
    def test_collects_recent_portuguese_coverage_without_api_key(self, get):
        published = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        response = Mock()
        response.json.return_value = {
            "articles": [{
                "title": "Nova atualização de segurança do Linux",
                "url": "https://example.com/linux-security",
                "domain": "example.com",
                "seendate": published,
            }]
        }
        get.return_value = response

        candidates = pesquisador._buscar_candidatos_gdelt()

        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0].fonte, "example.com")
        self.assertLessEqual(candidates[0].recencia_horas, 1)
        self.assertEqual(candidates[0].confiabilidade, 65)
        self.assertEqual(get.call_args.kwargs["params"]["timespan"], "72h")

    @patch("agents.pesquisador.time.sleep")
    @patch("agents.pesquisador.requests.get")
    def test_retries_transient_rate_limit_before_returning_results(self, get, sleep):
        published = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        limited = Mock(status_code=429)
        available = Mock(status_code=200)
        available.json.return_value = {
            "articles": [{
                "title": "Correção de segurança em software",
                "url": "https://example.org/security-update",
                "domain": "example.org",
                "seendate": published,
            }]
        }
        get.side_effect = [limited, available]

        candidates = pesquisador._buscar_candidatos_gdelt()

        self.assertEqual(len(candidates), 1)
        self.assertEqual(get.call_count, 2)
        sleep.assert_called_once_with(2)

    @patch("agents.pesquisador.requests.get")
    def test_ignores_non_https_and_unparseable_dates(self, get):
        response = Mock()
        response.json.return_value = {
            "articles": [
                {"title": "Unsafe", "url": "http://example.com", "seendate": "20261215T000000Z"},
                {"title": "Unknown date", "url": "https://example.com/unknown", "seendate": "not-a-date"},
            ]
        }
        get.return_value = response

        self.assertEqual(pesquisador._buscar_candidatos_gdelt(), [])


if __name__ == "__main__":
    unittest.main()
