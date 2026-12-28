import unittest
from unittest.mock import patch

from services import automatic_publication
from services.automatic_publication import contexto_execucao_github


class _FakeResult:
    def __init__(self, row=(42,), scalar=7):
        self.row = row
        self.scalar = scalar

    def fetchone(self):
        return self.row

    def scalar_one(self):
        return self.scalar


class _FakeDatabase:
    def __init__(self, scalar=7):
        self.scalar = scalar
        self.statement = ""
        self.parameters = None
        self.committed = False

    def execute(self, statement, parameters=None):
        self.statement = str(statement)
        self.parameters = parameters
        return _FakeResult(scalar=self.scalar)

    def commit(self):
        self.committed = True


class PublicationGithubTraceTests(unittest.TestCase):
    def test_context_captures_non_secret_execution_identifiers(self):
        contexto = contexto_execucao_github({
            "GITHUB_RUN_ID": "52163750264",
            "GITHUB_RUN_ATTEMPT": "2",
            "GITHUB_WORKFLOW": "Gerar Artigos DigitalTech",
            "GITHUB_EVENT_NAME": "schedule",
            "GITHUB_SHA": "a" * 40,
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_REPOSITORY": "AdminFreitas/Agente-digitaltech",
        })

        self.assertEqual(contexto, {
            "github_run_id": 52163750264,
            "github_run_attempt": 2,
            "github_workflow": "Gerar Artigos DigitalTech",
            "github_event_name": "schedule",
            "github_sha": "a" * 40,
            "github_ref": "refs/heads/main",
            "github_repository": "AdminFreitas/Agente-digitaltech",
        })

    def test_context_is_empty_outside_github_actions(self):
        self.assertEqual(contexto_execucao_github({}), {})
        self.assertEqual(contexto_execucao_github({"GITHUB_RUN_ID": "not-a-number"}), {})

    def test_invalid_attempt_is_normalized(self):
        contexto = contexto_execucao_github({
            "GITHUB_RUN_ID": "123",
            "GITHUB_RUN_ATTEMPT": "0",
        })
        self.assertEqual(contexto["github_run_id"], 123)
        self.assertEqual(contexto["github_run_attempt"], 1)

    def test_schema_detection_requires_all_trace_columns(self):
        self.assertTrue(
            automatic_publication._rastreabilidade_github_disponivel(
                _FakeDatabase(scalar=7)
            )
        )
        self.assertFalse(
            automatic_publication._rastreabilidade_github_disponivel(
                _FakeDatabase(scalar=6)
            )
        )

    def test_journal_uses_legacy_insert_before_migration(self):
        db = _FakeDatabase()
        contexto = {"github_run_id": 123, "github_run_attempt": 1}
        with patch.object(automatic_publication, "contexto_execucao_github", return_value=contexto), patch.object(
            automatic_publication, "_rastreabilidade_github_disponivel", return_value=False
        ):
            run_id = automatic_publication.iniciar_execucao(db, "artigo", "artigo-teste")

        self.assertEqual(run_id, 42)
        self.assertTrue(db.committed)
        self.assertNotIn("github_run_id", db.statement)
        self.assertEqual(db.parameters, {"tipo": "artigo", "slug": "artigo-teste"})

    def test_journal_persists_github_context_after_migration(self):
        db = _FakeDatabase()
        contexto = {
            "github_run_id": 123,
            "github_run_attempt": 2,
            "github_workflow": "Gerar Artigos DigitalTech",
            "github_event_name": "schedule",
            "github_sha": "a" * 40,
            "github_ref": "refs/heads/main",
            "github_repository": "AdminFreitas/Agente-digitaltech",
        }
        with patch.object(automatic_publication, "contexto_execucao_github", return_value=contexto), patch.object(
            automatic_publication, "_rastreabilidade_github_disponivel", return_value=True
        ):
            run_id = automatic_publication.iniciar_execucao(db, "artigo", "artigo-teste")

        self.assertEqual(run_id, 42)
        self.assertTrue(db.committed)
        self.assertIn("github_run_id", db.statement)
        self.assertEqual(db.parameters["github_run_id"], 123)
        self.assertEqual(db.parameters["github_run_attempt"], 2)
        self.assertEqual(db.parameters["github_repository"], "AdminFreitas/Agente-digitaltech")

    def test_journal_classifies_quota_error_and_redacts_tokens(self):
        resultado = automatic_publication._sanitizar_erro(
            RuntimeError(
                "Your account or project has exceeded the quota. token=secret-value"
            )
        )
        self.assertIn("neon_quota_exceeded:", resultado)
        self.assertNotIn("secret-value", resultado)
        self.assertIn("[REDACTED]", resultado)


if __name__ == "__main__":
    unittest.main()
