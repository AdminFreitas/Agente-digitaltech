import re
import unittest
from pathlib import Path


class InvestigacaoWorkflowSchemaTests(unittest.TestCase):
    def test_workflow_validates_all_five_active_subcategories(self):
        root = Path(__file__).resolve().parents[1]
        workflow = (root / ".github/workflows/gerar-investigacao-digital.yml").read_text(
            encoding="utf-8"
        )
        match = re.search(r"AND c\.slug IN\s*\((.*?)\)", workflow, flags=re.S)
        self.assertIsNotNone(match, "Consulta de subcategorias não encontrada.")

        slugs = set(re.findall(r"'([^']+)'", match.group(1)))
        self.assertEqual(
            slugs,
            {
                "submundo-digital",
                "arquivos-ocultos",
                "laboratorio-hacker",
                "fronteiras-da-tecnologia",
                "teorias-sob-investigacao",
            },
        )
        self.assertIn("if categorias != 5", workflow)


if __name__ == "__main__":
    unittest.main()
