import unittest
from datetime import datetime, timezone
from types import SimpleNamespace

from radar.repository import RadarRepository
from radar.models import RadarSignal


class FakeDatabase:
    def __init__(self, inserted=True):
        self.inserted = inserted
        self.statement = ""

    def execute(self, statement, params):
        self.statement = str(statement)
        value = 42 if self.inserted else None
        return SimpleNamespace(scalar_one_or_none=lambda: value)


def sinal():
    now = datetime.now(timezone.utc)
    return RadarSignal(
        topic="developer tools",
        title="acme/tool",
        summary="Ferramenta técnica",
        source_type="github",
        source_name="GitHub public API",
        source_url="https://github.com/acme/tool",
        observed_at=now,
        period_start=now,
        period_end=now,
        metrics={"stars": 150},
        external_id="1",
    )


class RadarRepositoryTests(unittest.TestCase):
    def test_signal_insert_uses_conflict_safe_persistence(self):
        db = FakeDatabase(inserted=True)
        inserted = RadarRepository(db).salvar_sinal(sinal())
        self.assertTrue(inserted)
        self.assertIn("ON CONFLICT DO NOTHING", db.statement)

    def test_duplicate_signal_is_reported_as_not_inserted(self):
        db = FakeDatabase(inserted=False)
        inserted = RadarRepository(db).salvar_sinal(sinal())
        self.assertFalse(inserted)


if __name__ == "__main__":
    unittest.main()
