import unittest

from radar.evidence import avaliar_fontes_independentes


class RadarEvidenceRepublicationTests(unittest.TestCase):
    def test_same_extracted_article_republished_on_two_domains_is_not_independent(self):
        body = "A documentação técnica descreve a implementação, os componentes e os requisitos do projeto. " * 4
        sources = [
            {
                "url": "https://project.example/docs",
                "source_type": "github",
                "source_role": "primary",
                "fonte_extraida": True,
                "conteudo_fonte": body,
                "titulo_fonte": "Implementação técnica do projeto",
                "autor_fonte": "Equipe do projeto",
            },
            {
                "url": "https://news.example/report",
                "source_type": "rss",
                "source_role": "independent",
                "fonte_extraida": True,
                "conteudo_fonte": body,
                "titulo_fonte": "Implementação técnica do projeto",
                "autor_fonte": "Equipe do projeto",
            },
        ]
        result = avaliar_fontes_independentes(sources)
        self.assertFalse(result["aprovada"])
        self.assertGreaterEqual(result["fontes_invalidas"], 1)


if __name__ == "__main__":
    unittest.main()
