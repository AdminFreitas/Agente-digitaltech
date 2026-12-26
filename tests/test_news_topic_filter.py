import unittest
from types import SimpleNamespace

from pipeline.gerar_noticias import _candidato_corresponde_a_pauta


class NewsTopicFilterTests(unittest.TestCase):
    def test_matches_dictionary_title_and_summary(self):
        candidate = {
            "titulo": "Nova ferramenta de segurança",
            "resumo": "Proteção de redes",
            "link": "https://example.com/noticia",
            "fonte": "Fonte Tech",
        }
        self.assertTrue(_candidato_corresponde_a_pauta(candidate, "ferramenta segurança"))

    def test_matches_url_in_dictionary(self):
        candidate = {
            "titulo": "Nova ferramenta",
            "resumo": "Atualização técnica",
            "link": "https://example.com/noticia",
            "fonte": "Fonte Tech",
        }
        self.assertTrue(_candidato_corresponde_a_pauta(candidate, "https://example.com/noticia"))

    def test_rejects_unrelated_dictionary(self):
        candidate = {
            "titulo": "Nova ferramenta de segurança",
            "resumo": "Proteção de redes",
            "link": "https://example.com/noticia",
            "fonte": "Fonte Tech",
        }
        self.assertFalse(_candidato_corresponde_a_pauta(candidate, "mercado imobiliário"))

    def test_supports_legacy_objects(self):
        candidate = SimpleNamespace(
            titulo="Nova ferramenta de segurança",
            resumo="Proteção de redes",
            link="https://example.com/noticia",
            fonte="Fonte Tech",
        )
        self.assertTrue(_candidato_corresponde_a_pauta(candidate, "ferramenta segurança"))


if __name__ == "__main__":
    unittest.main()
