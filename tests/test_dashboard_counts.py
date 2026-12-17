import unittest
from unittest.mock import Mock, patch

from routers.central_api import painel_dashboard


class DashboardCountTests(unittest.TestCase):
    def _result(self, row):
        result = Mock()
        result.mappings.return_value.one.return_value = row
        return result

    def test_dashboard_uses_database_aggregates_for_articles_and_news(self):
        db = Mock()
        db.execute.side_effect = [
            self._result({"total": 12, "revisao": 3, "publicados": 8}),
            self._result({"total": 25, "revisao": 5, "publicados": 18}),
        ]

        with patch("routers.central_api.NoticiaRepository") as repository:
            result = painel_dashboard(db)

        self.assertEqual(
            result,
            {"artigos": 12, "noticias": 25, "revisao": 8, "publicados": 26},
        )
        self.assertEqual(db.execute.call_count, 2)
        repository.assert_not_called()


if __name__ == "__main__":
    unittest.main()
