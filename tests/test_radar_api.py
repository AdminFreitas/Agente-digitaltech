import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, patch

from fastapi import HTTPException

from app import (
    radar_listar_sinais,
    radar_listar_atualizacoes,
    radar_listar_publicacoes,
    radar_resumo,
)


class RadarApiTests(unittest.TestCase):
    def test_signals_returns_paginated_result_and_passes_filters(self):
        repository = Mock()
        repository.listar_sinais.return_value = ([{"id": 1, "topic": "python"}], 7)
        with patch("app.RadarRepository", return_value=repository):
            result = radar_listar_sinais(
                topic="python", source_type="github", desde=None, ate=None,
                limite=10, offset=20, db=Mock(),
            )
        self.assertEqual(result, {
            "items": [{"id": 1, "topic": "python"}],
            "total": 7, "limit": 10, "offset": 20,
        })
        repository.listar_sinais.assert_called_once_with(
            topic="python", source_type="github", desde=None, ate=None,
            limite=10, offset=20,
        )

    def test_updates_rejects_unknown_status(self):
        with self.assertRaises(HTTPException) as error:
            radar_listar_atualizacoes(
                topic=None, status="inventado", classificacao=None,
                desde=None, ate=None, limite=20, offset=0, db=Mock(),
            )
        self.assertEqual(error.exception.status_code, 422)

    def test_publications_rejects_unknown_platform(self):
        with self.assertRaises(HTTPException) as error:
            radar_listar_publicacoes(
                radar_update_id=None, platform="tiktok", status=None,
                limite=20, offset=0, db=Mock(),
            )
        self.assertEqual(error.exception.status_code, 422)

    def test_summary_returns_repository_aggregates(self):
        expected = {
            "sinais": {"total": 10, "topicos": 4},
            "atualizacoes": {"total": 3, "aprovadas": 2},
            "publicacoes": {"total": 6, "publicadas": 5},
        }
        repository = Mock()
        repository.resumo.return_value = expected
        with patch("app.RadarRepository", return_value=repository):
            result = radar_resumo(db=Mock())
        self.assertEqual(result, expected)


if __name__ == "__main__":
    unittest.main()
