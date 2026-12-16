"""Impede que o CRM apresente conteúdo ou métricas demonstrativas como dados reais."""
from pathlib import Path
import unittest

HTML = (Path(__file__).resolve().parents[1] / "static/index.html").read_text(encoding="utf-8")


class DashboardNoDemoDataTests(unittest.TestCase):
    def test_local_content_fallback_is_empty_until_api_returns_real_data(self):
        self.assertIn("items:[]", HTML)
        self.assertNotIn("pipeline moderno de dados", HTML)
        self.assertNotIn("Novidades do ecossistema de IA", HTML)

    def test_google_module_has_no_simulated_metrics_or_success_toast(self):
        for value in ("48.2k", "12.6k", "R$ 1.420", "3.45%", "3.420", "45.100"):
            self.assertNotIn(value, HTML)
        self.assertIn("Google Analytics Data API (GA4)", HTML)
        self.assertIn("Google Search Console API", HTML)
        self.assertIn("Integrações ainda não configuradas", HTML)
        self.assertNotIn("Sincronizado com APIs do Google com sucesso!", HTML)

    def test_operational_demo_users_comments_and_social_are_removed(self):
        self.assertIn("operational:{users:[],comments:[],social:[]}", HTML)
        for value in ("Ana Souza", "Carlos Lima", "João", "Beatriz"):
            self.assertNotIn(value, HTML)


if __name__ == "__main__":
    unittest.main()
