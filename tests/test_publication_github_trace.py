import unittest

from services.automatic_publication import contexto_execucao_github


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


if __name__ == "__main__":
    unittest.main()
