import re
import unittest
from pathlib import Path


class ArticlesWorkflowExecutionGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = Path(".github/workflows/gerar-artigos.yml").read_text(
            encoding="utf-8"
        )
        match = re.search(
            r"(?ms)^  gerar:\n    needs: validar\n    if: \$\{\{ (.*?) \}\}",
            cls.workflow,
        )
        if match is None:
            raise AssertionError("Condição do job gerar não encontrada.")
        cls.gate = match.group(1)

    def test_generation_is_restricted_to_main(self):
        self.assertIn("github.ref == 'refs/heads/main'", self.gate)

    def test_only_expected_production_events_are_allowed(self):
        expected = (
            "github.ref == 'refs/heads/main' && "
            "(github.event_name == 'push' || "
            "github.event_name == 'schedule' || "
            "github.event_name == 'workflow_dispatch')"
        )
        self.assertEqual(self.gate, expected)

    def test_pull_request_cannot_run_generation(self):
        self.assertNotIn("pull_request", self.gate)

    def test_push_does_not_depend_on_commit_message_marker(self):
        self.assertNotIn("production-publish", self.gate)
        self.assertNotIn("github.event.head_commit.message", self.gate)

    def test_generation_still_depends_on_validation_job(self):
        self.assertRegex(
            self.workflow,
            r"(?m)^  gerar:\n    needs: validar$",
        )

    def test_schedule_and_manual_dispatch_triggers_remain_configured(self):
        self.assertRegex(self.workflow, r"(?m)^  schedule:$")
        self.assertRegex(self.workflow, r"(?m)^  workflow_dispatch:$")

    def test_tests_and_workflow_only_changes_do_not_trigger_production_push(self):
        pull_request = re.search(
            r"(?ms)^  pull_request:\\n(.*?)(?=^  push:)",
            self.workflow,
        )
        push = re.search(
            r"(?ms)^  push:\\n(.*?)(?=^  # Permite una ejecución|^  schedule:)",
            self.workflow,
        )
        self.assertIsNotNone(pull_request)
        self.assertIsNotNone(push)
        self.assertIn('"tests/**"', pull_request.group(1))
        self.assertIn('".github/workflows/gerar-artigos.yml"', pull_request.group(1))
        self.assertNotIn('"tests/**"', push.group(1))
        self.assertNotIn('".github/workflows/gerar-artigos.yml"', push.group(1))

    def test_automatic_and_manual_paths_keep_existing_pipeline_entrypoints(self):
        self.assertIn("run: python rodar_agente.py --artigo", self.workflow)
        self.assertIn("gerar_e_processar_artigo(", self.workflow)
        self.assertIn('publicar_imediatamente=True', self.workflow)


if __name__ == "__main__":
    unittest.main()
