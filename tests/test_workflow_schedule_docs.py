import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class WorkflowScheduleDocumentationTests(unittest.TestCase):
    def test_documentacao_corresponde_ao_agendamento_de_noticias(self):
        workflow = (ROOT / ".github/workflows/gerar-noticias.yml").read_text(encoding="utf-8")
        documentacao = (ROOT / "docs/automacao-producao.md").read_text(encoding="utf-8")

        self.assertIn('cron: "27 10 * * *"', workflow)
        self.assertIn("10:27 UTC (07:27 em Brasília)", documentacao)
        self.assertIn("uma execução agendada por dia", documentacao)

    def test_documentacao_corresponde_ao_agendamento_diario_de_artigos_com_retentativa(self):
        workflow = (ROOT / ".github/workflows/gerar-artigos.yml").read_text(encoding="utf-8")
        documentacao = (ROOT / "docs/automacao-producao.md").read_text(encoding="utf-8")

        self.assertIn('cron: "41 12 * * *"', workflow)
        self.assertIn('cron: "41 15 * * *"', workflow)
        self.assertIn("12:41 UTC (09:41 em Brasília)", documentacao)
        self.assertIn("15:41 UTC (12:41 em Brasília)", documentacao)
        self.assertIn("segunda tentativa de recuperação no mesmo dia", documentacao)

    def test_documentacao_nao_anuncia_janelas_antigas(self):
        documentacao = (ROOT / "docs/automacao-producao.md").read_text(encoding="utf-8")

        self.assertNotIn("04:07", documentacao)
        self.assertNotIn("06:17", documentacao)
        self.assertNotIn("14:17", documentacao)
        self.assertNotIn("16:07", documentacao)


if __name__ == "__main__":
    unittest.main()
