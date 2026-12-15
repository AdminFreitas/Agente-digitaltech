import unittest
from types import SimpleNamespace

from radar.repository import RadarRepository
from tests.test_radar import sinal


class FakeDatabase:
    def __init__(self, inserted=True):
        self.inserted = inserted
        self.statement = ""

    def execute(self, statement, params):
        self.statement = str(statement)
        value = 42 if self.inserted else None
        return SimpleNamespace(scalar_one_or_none=lambda: value)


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
