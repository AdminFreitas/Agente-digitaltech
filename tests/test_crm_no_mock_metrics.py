from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
INTEGRATION = (ROOT / "static" / "index_integration.js").read_text(encoding="utf-8")


class CRMNoMockMetricsTests(unittest.TestCase):
    def test_google_demo_metrics_and_fake_sync_are_absent(self):
        for value in (
            "48.2k",
            "12.6k",
            "R$ 1.420",
            "Sincronizado com APIs do Google com sucesso",
        ):
            with self.subTest(value=value):
                self.assertNotIn(value, HTML)

    def test_social_financial_and_affiliate_demo_metrics_are_absent(self):
        for value in ("32.4k", "6.2%", "R$ 14.850", "R$ 8.450"):
            with self.subTest(value=value):
                self.assertNotIn(value, HTML)

    def test_demo_users_and_comments_are_not_seeded(self):
        self.assertIn("operational:{users:[],comments:[],social:[]}", HTML)
        self.assertNotIn("Ana Souza", HTML)
        self.assertNotIn("Carlos Lima", HTML)

    def test_unconfigured_modules_show_unavailable_state(self):
        self.assertIn("Integração ainda não configurada", HTML)
        self.assertIn("Fonte financeira não conectada", HTML)
        self.assertIn("Métricas não conectadas", HTML)

    def test_panel_api_uses_same_origin_not_localhost(self):
        self.assertIn("const API_BASE = ''", INTEGRATION)
        self.assertNotIn("http://localhost:8000", INTEGRATION)


if __name__ == "__main__":
    unittest.main()
