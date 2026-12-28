import unittest

from radar.images import (
    _consultas_visuais,
    _corresponde_ao_item,
    _tokens,
)


class TestRadarImageQueryFallback(unittest.TestCase):
    def test_api_documentation_has_semantic_fallback_queries(self):
        nome = "Como documentar APIs backend com OpenAPI e exemplos práticos"
        consultas = _consultas_visuais(
            nome,
            "documentar APIs backend OpenAPI exemplos práticos technology workspace office",
        )

        self.assertLessEqual(len(consultas), 4)
        self.assertIn("OpenAPI Swagger API documentation interface", consultas)
        self.assertIn("backend API documentation code editor", consultas)

    def test_api_documentation_visual_requires_semantic_relevance(self):
        nome = "Como documentar APIs backend com OpenAPI e exemplos práticos"
        consulta = "API documentation software interface"

        corresponde, cobertura = _corresponde_ao_item(
            _tokens(nome),
            _tokens("Swagger API documentation interface"),
            consulta,
        )

        self.assertTrue(corresponde)
        self.assertGreaterEqual(cobertura, 2)

    def test_generic_software_photo_is_not_accepted_as_api_documentation(self):
        nome = "Como documentar APIs backend com OpenAPI e exemplos práticos"
        consulta = "API documentation software interface"

        corresponde, _ = _corresponde_ao_item(
            _tokens(nome),
            _tokens("office desk laptop coffee cup"),
            consulta,
        )

        self.assertFalse(corresponde)


if __name__ == "__main__":
    unittest.main()
