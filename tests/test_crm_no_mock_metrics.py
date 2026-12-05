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
        self.assertIn("Indisponível", HTML)
        self.assertIn("Fonte financeira não conectada", HTML)
        self.assertIn("Métricas não conectadas", HTML)

    def test_panel_api_uses_same_origin_not_localhost(self):
        self.assertIn("const API_BASE = ''", INTEGRATION)
        self.assertNotIn("http://localhost:8000", INTEGRATION)

    def test_agent_status_is_not_claimed_without_health_check(self):
        self.assertIn("Status não verificado", HTML)
        self.assertNotIn("Agente online", HTML)
        self.assertNotIn("Todos os serviços operando normalmente", HTML)
        self.assertNotIn("setInterval(()=>{const pending=state.items", HTML)

    def test_financial_and_marketing_charts_have_no_seeded_series(self):
        self.assertIn("Dados financeiros indisponíveis", HTML)
        self.assertIn("Dados de marketing indisponíveis", HTML)
        for value in ("2180,2460,2310", "860,920,880", "5800,6720,7010"):
            with self.subTest(value=value):
                self.assertNotIn(value, HTML)

    def test_report_exports_do_not_contain_demo_rows(self):
        self.assertIn("available:false", HTML)
        self.assertIn("rows:[]", HTML)
        for value in ("244800", "6420", "88100", "7480", "8120"):
            with self.subTest(value=value):
                self.assertNotIn(value, HTML)

    def test_notifications_do_not_claim_services_are_online(self):
        self.assertIn("const realtimeNotifications=[];", HTML)
        self.assertNotIn("Monitoramento ativo", HTML)
        self.assertNotIn("API, banco e Chart.js respondendo normalmente", HTML)


if __name__ == "__main__":
    unittest.main()
