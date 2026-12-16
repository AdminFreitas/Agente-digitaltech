"""Contrato entre a tela Radar Tech do CRM e os endpoints autenticados."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "static/index.html").read_text(encoding="utf-8")
JS = (ROOT / "static/index_integration.js").read_text(encoding="utf-8")


class RadarCrmModuleTests(unittest.TestCase):
    def test_radar_navigation_is_present(self):
        self.assertIn("data-page=\"radar-tech\"", HTML)
        self.assertIn("navigateTo('radar-tech')", HTML)
        self.assertIn("window.loadRadarModule", HTML)

    def test_radar_screen_uses_real_authenticated_api_endpoints(self):
        self.assertIn("window.loadRadarModule = async function()", JS)
        self.assertIn("apiGet('/api/radar/summary')", JS)
        self.assertIn("apiGet('/api/radar/updates?limit=20')", JS)
        self.assertIn("apiGet('/api/radar/publications?limit=20')", JS)
        self.assertIn("safeExternalUrl", JS)

    def test_radar_screen_does_not_offer_unimplemented_write_actions(self):
        self.assertNotIn("/api/radar/approve", JS)
        self.assertNotIn("/api/radar/publish", JS)


if __name__ == "__main__":
    unittest.main()
