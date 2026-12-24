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

    def test_google_sign_in_redirect_is_not_an_independent_source(self):
        body = "Página de autenticação para entrar na conta e continuar para o serviço. " * 3
        sources = [
            {
                "url": "https://github.com/acme/project",
                "source_type": "github",
                "source_role": "primary",
                "fonte_extraida": True,
                "conteudo_fonte": "README técnico com detalhes suficientes sobre a implementação. " * 3,
                "titulo_fonte": "Projeto",
            },
            {
                "url": "https://accounts.google.com/v3/signin/",
                "source_type": "hackernews",
                "source_role": "independent",
                "fonte_extraida": True,
                "conteudo_fonte": body,
                "titulo_fonte": "Sign in",
            },
        ]
        result = avaliar_fontes_independentes(sources)
        self.assertFalse(result["aprovada"])
        self.assertIn("fonte_independente_extraida_ausente", result["problemas"])


if __name__ == "__main__":
    unittest.main()
