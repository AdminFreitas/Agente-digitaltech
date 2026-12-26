from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class RadarWorkflowContractTests(unittest.TestCase):
    def test_keeps_one_daily_radar_run_and_one_update_per_run(self):
        workflow = (ROOT / ".github/workflows/gerar-radar.yml").read_text(encoding="utf-8")
        self.assertIn('cron: "13 8 * * *"', workflow)
        self.assertIn('RADAR_MAX_UPDATES_PER_RUN: "1"', workflow)

    def test_passes_optional_free_image_provider_credentials(self):
        workflow = (ROOT / ".github/workflows/gerar-radar.yml").read_text(encoding="utf-8")
        self.assertIn("OPENVERSE_CLIENT_ID: ${{ secrets.OPENVERSE_CLIENT_ID }}", workflow)
        self.assertIn("OPENVERSE_CLIENT_SECRET: ${{ secrets.OPENVERSE_CLIENT_SECRET }}", workflow)
        self.assertIn("PEXELS_API_KEY: ${{ secrets.PEXELS_API_KEY }}", workflow)
