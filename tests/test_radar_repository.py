import unittest
from datetime import datetime, timezone

from radar.models import RadarSignal
from radar.repository import RadarRepository


class FakeDB:
    def __init__(self):
        self.statement = ""

    def execute(self, statement, params):
        self.statement = str(statement)
        self.params = params


class RadarRepositoryTests(unittest.TestCase):
    def test_salvar_sinal_e_idempotente_por_id_externo_ou_url(self):
        db = FakeDB()
        repo = RadarRepository(db)
        now = datetime.now(timezone.utc)
        signal = RadarSignal(
            topic="developer tools",
            title="Repo",
            summary="Resumo",
            source_type="github",
            source_name="GitHub",
            source_url="https://github.com/example/repo",
            external_id="repo-1",
            observed_at=now,
            period_start=now,
            period_end=now,
            metrics={"stars": 10},
            raw={},
        )

        repo.salvar_sinal(signal)

        self.assertIn("NOT EXISTS", db.statement)
        self.assertIn("ON CONFLICT DO NOTHING", db.statement)
        self.assertEqual(db.params["external_id"], "repo-1")

    def test_external_id_vazio_permanece_string_vazia_para_respeitar_not_null(self):
        db = FakeDB()
        repo = RadarRepository(db)
        now = datetime.now(timezone.utc)
        signal = RadarSignal(
            topic="rss topic",
            title="RSS item",
            summary="Resumo",
            source_type="rss",
            source_name="RSS",
            source_url="https://feed.example.test/item/1",
            external_id="",
            observed_at=now,
            period_start=now,
            period_end=now,
            metrics={},
            raw={},
        )

        repo.salvar_sinal(signal)

        self.assertEqual(db.params["external_id"], "")


if __name__ == "__main__":
    unittest.main()
