"""Impede que o CRM apresente conteúdo ou métricas demonstrativas como dados reais."""
from pathlib import Path
import unittest

HTML = (Path(__file__).resolve().parents[1] / "static/index.html").read_text(encoding="utf-8")


class DashboardNoDemoDataTests(unittest.TestCase):
    def test_local_content_fallback_is_empty_until_api_returns_real_data(self):
        self.assertIn("items:[]", HTML)
        start = HTML.index("const state=")
        end = HTML.index("function renderDashboard", start)
        state = HTML[start:end]
        self.assertNotIn("pipeline moderno de dados", state)
        self.assertNotIn("Novidades do ecossistema de IA", state)

    def test_google_module_has_no_simulated_metrics_or_success_toast(self):
        start = HTML.index("function renderGoogleToolsModule")
        end = HTML.index("function renderModulePlaceholder", start)
        google_module = HTML[start:end]
        for value in ("48.2k", "12.6k", "R$ 1.420", "3.45%", "3.420", "45.100"):
            self.assertNotIn(value, google_module)
        self.assertIn("Google Analytics Data API (GA4)", google_module)
        self.assertIn("Google Search Console API", google_module)
        self.assertIn("Integrações ainda não configuradas", google_module)
        self.assertNotIn("Sincronizado com APIs do Google com sucesso!", google_module)

    def test_social_module_does_not_show_simulated_reach_or_scheduled_posts(self):
        start = HTML.index("function renderSocialModule")
        end = HTML.index("function initSocialChart", start)
        social_module = HTML[start:end]
        for value in ("32.4k", "6.2%", "+840", "Agendado", "Dicas de produtividade"):
            self.assertNotIn(value, social_module)
        self.assertIn("Validação de credenciais pendente", social_module)
        self.assertIn("Pinterest, X e TikTok", social_module)

    def test_operational_demo_users_comments_social_and_notifications_are_removed(self):
        self.assertIn("operational:{users:[],comments:[],social:[]}", HTML)
        self.assertIn("const realtimeNotifications=[];", HTML)
        for value in ("Ana Souza", "Carlos Lima", "João", "Beatriz"):
            self.assertNotIn(value, HTML)


if __name__ == "__main__":
    unittest.main()
