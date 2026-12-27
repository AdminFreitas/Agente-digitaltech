import unittest
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import rodar_agente
from services.daily_publication_limits import LimiteDiarioAtingido


class NewsScheduleReliabilityTests(unittest.TestCase):
    @patch("rodar_agente.gerar_e_processar_noticia")
    @patch("rodar_agente._noticia_ja_publicada_hoje", return_value=True)
    def test_retry_is_successful_noop_after_news_was_published(
        self, published_today, generate_news
    ):
        generate_news.side_effect = LimiteDiarioAtingido("quota reached")

        self.assertTrue(rodar_agente.rodar_noticia())

        published_today.assert_called_once_with()

    @patch("rodar_agente.gerar_e_processar_noticia")
    @patch("rodar_agente._noticia_ja_publicada_hoje", return_value=False)
    def test_uncertain_or_reserved_quota_is_not_treated_as_success(
        self, published_today, generate_news
    ):
        generate_news.side_effect = LimiteDiarioAtingido("quota reserved")

        self.assertFalse(rodar_agente.rodar_noticia())

        published_today.assert_called_once_with()

    @patch("rodar_agente.data_local_referencia", return_value=date(2026, 12, 27))
    @patch("rodar_agente.SessionLocal")
    def test_news_quota_check_uses_site_news_and_local_date(
        self, session_factory, local_date
    ):
        db = MagicMock()
        db.execute.return_value.scalar_one.return_value = True
        session_factory.return_value = db

        self.assertTrue(rodar_agente._noticia_ja_publicada_hoje())

        statement, params = db.execute.call_args.args
        sql = str(statement)
        self.assertIn("channel = 'site'", sql)
        self.assertIn("category = 'noticia'", sql)
        self.assertIn("status = 'published'", sql)
        self.assertEqual(params, {"dia": date(2026, 12, 27)})
        db.close.assert_called_once_with()

    def test_workflow_declares_primary_and_recovery_times_in_utc(self):
        workflow = Path(".github/workflows/gerar-noticias.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn('cron: "0 10 * * *"', workflow)
        self.assertIn('cron: "0 11 * * *"', workflow)
        self.assertIn("07:00 BRT (10:00 UTC)", workflow)
        self.assertIn("08:00 BRT (11:00 UTC)", workflow)
        self.assertIn("cancel-in-progress: false", workflow)
        self.assertIn("test_news_schedule_reliability.py", workflow)


if __name__ == "__main__":
    unittest.main()
