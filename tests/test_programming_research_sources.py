import unittest

from agents.pesquisador import (
    _fontes_primarias_tematicas,
    _fontes_secundarias_diretas_por_tema,
)
from services.source_reliability import classificar_confiabilidade


class ProgrammingResearchSourceTests(unittest.TestCase):
    def test_python_typing_uses_official_docs_and_two_independent_publishers(self):
        tema = "Como usar tipagem estática no Python para reduzir erros em APIs"
        primarias = {item["url"] for item in _fontes_primarias_tematicas(tema)}
        secundarias = {item["url"] for item in _fontes_secundarias_diretas_por_tema(tema)}

        self.assertIn("https://docs.python.org/3/library/typing.html", primarias)
        self.assertIn("https://github.com/python/mypy", primarias)
        self.assertIn("https://realpython.com/python-type-checking/", secundarias)
        self.assertIn("https://testdriven.io/blog/python-type-checking/", secundarias)
        self.assertEqual(
            classificar_confiabilidade("https://realpython.com/python-type-checking/")["nivel"],
            "media",
        )
        self.assertEqual(
            classificar_confiabilidade("https://testdriven.io/blog/python-type-checking/")["nivel"],
            "media",
        )

    def test_api_contract_topics_include_official_specs_and_distinct_secondary_sources(self):
        tema = "Como validar contratos de APIs com OpenAPI e ferramentas de teste"
        primarias = {item["url"] for item in _fontes_primarias_tematicas(tema)}
        secundarias = {item["url"] for item in _fontes_secundarias_diretas_por_tema(tema)}

        self.assertIn("https://spec.openapis.org/oas/latest.html", primarias)
        self.assertIn("https://docs.pytest.org/en/stable/", primarias)
        self.assertIn(
            "https://martinfowler.com/articles/microservice-testing/testing-contract-introduction.html",
            secundarias,
        )
        self.assertIn(
            "https://www.infoq.com/articles/contract-driven-development/",
            secundarias,
        )
        self.assertEqual(
            classificar_confiabilidade("https://martinfowler.com/articles/practical-test-pyramid.html")["nivel"],
            "media",
        )
        self.assertEqual(
            classificar_confiabilidade("https://www.infoq.com/articles/contract-driven-development/")["nivel"],
            "media",
        )


if __name__ == "__main__":
    unittest.main()
