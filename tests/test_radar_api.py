"""Testes da API de leitura do Radar Tech no roteador central do CRM."""
import unittest
from unittest.mock import Mock

from app import app
from routers.central_api import (
    radar_publications_list,
    radar_signals_list,
    radar_summary,
    radar_updates_list,
)


class FakeResult:
    def __init__(self, *, one=None, all=None):
        self._one = one
        self._all = all or []

    def mappings(self):
        return self

    def one(self):
        return self._one

    def all(self):
        return self._all


class RadarCentralApiTests(unittest.TestCase):
    def test_radar_routes_are_mounted_once_on_main_app(self):
        expected = {
            ("/api/radar/summary", "GET"),
            ("/api/radar/updates", "GET"),
            ("/api/radar/signals", "GET"),
            ("/api/radar/publications", "GET"),
        }
        actual = {
            (route.path, method)
            for route in app.routes
            for method in getattr(route, "methods", set())
        }
        self.assertTrue(expected.issubset(actual), expected - actual)

    def test_summary_returns_real_aggregates_from_three_queries(self):
        db = Mock()
        db.execute.side_effect = [
            FakeResult(one={"total": 3, "aprovados": 2, "rascunhos": 1, "erros": 0, "rejeitados": 0}),
            FakeResult(one={"total": 12}),
            FakeResult(all=[{"platform": "linkedin", "status": "published", "total": 2}]),
        ]

        result = radar_summary(db=db)

        self.assertEqual(result["updates"]["total"], 3)
        self.assertEqual(result["signals"], 12)
        self.assertEqual(result["publications"], [
            {"platform": "linkedin", "status": "published", "total": 2}
        ])
        self.assertEqual(db.execute.call_count, 3)

    def test_updates_apply_status_topic_and_pagination_filters(self):
        db = Mock()
        expected = [{"id": 7, "topic": "python", "status": "aprovado"}]
        db.execute.return_value = FakeResult(all=expected)

        result = radar_updates_list(
            status="aprovado", topic="python", limit=10, offset=20, db=db
        )

        self.assertEqual(result, expected)
        params = db.execute.call_args.args[1]
        self.assertEqual(params, {
            "status": "aprovado", "topic": "python", "limit": 10, "offset": 20
        })

    def test_signals_apply_topic_source_and_pagination_filters(self):
        db = Mock()
        expected = [{"id": 4, "topic": "python", "source_type": "github"}]
        db.execute.return_value = FakeResult(all=expected)

        result = radar_signals_list(
            topic="python", source_type="github", limit=15, offset=5, db=db
        )

        self.assertEqual(result, expected)
        params = db.execute.call_args.args[1]
        self.assertEqual(params, {
            "topic": "python", "source_type": "github", "limit": 15, "offset": 5
        })

    def test_publications_apply_platform_status_and_pagination_filters(self):
        db = Mock()
        expected = [{"id": 9, "platform": "linkedin", "status": "published"}]
        db.execute.return_value = FakeResult(all=expected)

        result = radar_publications_list(
            platform="linkedin", status="published", limit=12, offset=3, db=db
        )

        self.assertEqual(result, expected)
        params = db.execute.call_args.args[1]
        self.assertEqual(params, {
            "platform": "linkedin", "status": "published", "limit": 12, "offset": 3
        })


if __name__ == "__main__":
    unittest.main()
