import unittest
from types import SimpleNamespace
from unittest.mock import patch

from services import automatic_publication


class _FakeRows:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows


class _FakeRecoveryDatabase:
    def __init__(self):
        self.committed = False
        self.closed = False
        self.statements = []

    def execute(self, statement, params=None):
        sql = str(statement)
        self.statements.append((sql, params))
        if "SELECT id, content_id, slug, attempts + 1 AS recovery_attempt" in sql:
            return _FakeRows([
                SimpleNamespace(
                    id=81,
                    content_id=163,
                    slug="artigo-pendente",
                    recovery_attempt=3,
                )
            ])
        return SimpleNamespace(rowcount=1)

    def commit(self):
        self.committed = True

    def rollback(self):
        pass

    def close(self):
        self.closed = True


class PublicationRecoveryAuditTests(unittest.TestCase):
    def test_reservation_exposes_next_attempt_number(self):
        db = _FakeRecoveryDatabase()
        with patch.object(automatic_publication, "SessionLocal", return_value=db):
            items = automatic_publication._reservar_pendentes("artigo")

        self.assertEqual(items, [{
            "id": 81,
            "content_id": 163,
            "slug": "artigo-pendente",
            "recovery_attempt": 3,
        }])
        self.assertTrue(db.committed)
        self.assertTrue(db.closed)
        self.assertTrue(any(
            "attempts = attempts + 1" in sql
            for sql, _ in db.statements
        ))

    def test_each_recovery_event_includes_attempt_and_github_correlation(self):
        item = {
            "id": 81,
            "slug": "artigo-pendente",
            "recovery_attempt": 3,
        }
        contexto = {
            "github_run_id": 52358910344,
            "github_run_attempt": 2,
            "github_workflow": "Gerar Artigos DigitalTech",
        }
        with (
            patch.object(
                automatic_publication,
                "contexto_execucao_github",
                return_value=contexto,
            ),
            patch("builtins.print") as output,
        ):
            automatic_publication._registrar_evento_recuperacao(
                "started", "artigo", item
            )
            automatic_publication._registrar_evento_recuperacao(
                "completed", "artigo", item
            )

        self.assertEqual(output.call_count, 2)
        for chamada in output.call_args_list:
            message = chamada.args[0]
            self.assertIn("journal_run_id=81", message)
            self.assertIn("recovery_attempt=3", message)
            self.assertIn("github_run_id=52358910344", message)
            self.assertIn("github_run_attempt=2", message)

    def test_session_creation_failure_is_recorded_as_failed_attempt(self):
        db = _FakeRecoveryDatabase()
        with (
            patch.object(
                automatic_publication,
                "SessionLocal",
                side_effect=[db, RuntimeError("connection setup failed")],
            ),
            patch.object(
                automatic_publication,
                "_registrar_evento_recuperacao",
            ) as registrar,
        ):
            result = automatic_publication.recuperar_publicacoes_pendentes("artigo")

        self.assertEqual(result["recuperadas"], [])
        self.assertEqual(result["falhas"][0]["slug"], "artigo-pendente")
        self.assertEqual(
            [call.args[0] for call in registrar.call_args_list],
            ["started", "failed"],
        )

    def test_failed_event_redacts_secrets(self):
        item = {
            "id": 81,
            "slug": "artigo-pendente",
            "recovery_attempt": 4,
        }
        with (
            patch.object(
                automatic_publication,
                "contexto_execucao_github",
                return_value={},
            ),
            patch("builtins.print") as output,
        ):
            automatic_publication._registrar_evento_recuperacao(
                "failed",
                "artigo",
                item,
                RuntimeError("provider failed api_key=super-secret"),
            )

        message = output.call_args.args[0]
        self.assertIn("publication_recovery_event=failed", message)
        self.assertIn("recovery_attempt=4", message)
        self.assertIn("[REDACTED]", message)
        self.assertNotIn("super-secret", message)


if __name__ == "__main__":
    unittest.main()
