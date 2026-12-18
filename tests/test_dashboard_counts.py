import unittest
from unittest.mock import Mock, patch

from app import painel_dashboard


class DashboardCountTests(unittest.TestCase):
    def _result(self, row):
        result = Mock()
        result.mappings.return_value.one.return_value = row
        return result

    def test_dashboard_uses_database_aggregates_for_articles_and_news(self):
        db = Mock()
        db.execute.side_effect = [
            self._result({"total": 12, "revisao": 3, "publicados": 8, "arquivados": 1}),
            self._result({"total": 25, "revisao": 5, "publicados": 18, "arquivados": 2}),
        ]

        with patch("app.NoticiaRepository") as repository:
            result = painel_dashboard(db)

        self.assertEqual(
            result,
            {"artigos": 12, "noticias": 25, "revisao": 8, "publicados": 26, "artigos_publicados": 8, "artigos_rascunho": 3, "noticias_publicadas": 18, "noticias_rascunho": 5, "arquivados": 3},
        )
        self.assertEqual(db.execute.call_count, 2)
        repository.assert_not_called()


if __name__ == "__main__":
    unittest.main()
