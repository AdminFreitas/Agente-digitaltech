import unittest
from unittest.mock import patch

from services import image_audit


class FakeDB:
    def __init__(self):
        self.executed = None
        self.committed = False
        self.rolled_back = False
        self.closed = False

    def execute(self, statement, params):
        self.executed = (str(statement), params)

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True


class ImageAuditTests(unittest.TestCase):
    def test_persists_event_in_dedicated_image_audit_table(self):
        db = FakeDB()
        with patch.object(image_audit, "SessionLocal", return_value=db):
            image_audit.registrar_evento_imagem(
                "capa_gerada_ia",
                "guia-python",
                "sucesso",
                {"modelo": "gemini-image", "bytes": 1200},
                artigo_id=42,
            )

        statement, params = db.executed
        self.assertIn("public.imagem_auditoria", statement)
        self.assertEqual(params["artigo_id"], 42)
        self.assertEqual(params["etapa"], "capa_gerada_ia")
        self.assertEqual(params["slug"], "guia-python")
        self.assertEqual(params["estado"], "sucesso")
        self.assertIn("gemini-image", params["detalhes"])
        self.assertTrue(db.committed)
        self.assertTrue(db.closed)
        self.assertFalse(db.rolled_back)

    def test_rolls_back_and_propagates_audit_failure(self):
        class BrokenDB(FakeDB):
            def execute(self, statement, params):
                raise RuntimeError("database unavailable")

        db = BrokenDB()
        with patch.object(image_audit, "SessionLocal", return_value=db):
            with self.assertRaisesRegex(RuntimeError, "database unavailable"):
                image_audit.registrar_evento_imagem(
                    "capa_geracao_iniciada", "guia-python", "iniciado", {}
                )

        self.assertTrue(db.rolled_back)
        self.assertTrue(db.closed)


if __name__ == "__main__":
    unittest.main()
