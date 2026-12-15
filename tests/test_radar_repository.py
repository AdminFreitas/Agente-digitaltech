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


if __name__ == "__main__":
    unittest.main()
