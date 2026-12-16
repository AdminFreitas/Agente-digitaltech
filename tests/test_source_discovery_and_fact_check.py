import unittest
from types import SimpleNamespace
from unittest.mock import patch

from agents.pesquisador import _termos_busca_artigo
from agents.revisor import _interpretar_resposta_verificacao


class SourceDiscoveryAndFactCheckTests(unittest.TestCase):
    def test_expande_termos_tecnicos_portugues_para_ingles(self):
        termos = _termos_busca_artigo(
            "migração de monólito Java para microsserviços com Spring Boot"
        )
        self.assertIn("migration", termos)
        self.assertIn("monolith", termos)
        self.assertIn("microservices", termos)
        self.assertIn("java", termos)
        self.assertIn("spring", termos)

    def test_aceita_null_apenas_em_afirmacao_nao_suportada(self):
        resultado = _interpretar_resposta_verificacao(
            '{"afirmacoes":[{"texto":"A afirmação não foi confirmada",'
            '"suportada":false,"fonte":null}]}',
            {"https://example.com/fonte"},
        )
        self.assertEqual(resultado["estado"], "ok")
        self.assertFalse(resultado["aprovada"])
        self.assertEqual(resultado["afirmacoes"][0]["fonte"], "")

    def test_nao_aceita_null_em_afirmacao_marcada_como_suportada(self):
        with self.assertRaisesRegex(ValueError, "afirmacao_suportada_sem_fonte"):
            _interpretar_resposta_verificacao(
                '{"afirmacoes":[{"texto":"Fato alegado",'
                '"suportada":true,"fonte":null}]}',
                {"https://example.com/fonte"},
            )

    def test_nao_aceita_url_que_nao_esteja_nas_evidencias(self):
        with self.assertRaisesRegex(ValueError, "fonte_nao_presente_nas_evidencias"):
            _interpretar_resposta_verificacao(
                '{"afirmacoes":[{"texto":"Fato alegado",'
                '"suportada":true,"fonte":"https://evil.example/fonte"}]}',
                {"https://example.com/fonte"},
            )

    @patch("agents.pesquisador.extrair_conteudo_fonte")
    @patch("feedparser.parse")
    def test_prioriza_google_news_antes_dos_feeds_gerais(self, parse_feed, extrair):
        google_entry = SimpleNamespace(
            title="Guia sobre microsserviços",
            summary="Conteúdo técnico relacionado ao tema",
            link="https://example.com/google-news",
        )
        feed_entry = SimpleNamespace(
            title="Microsserviços em produção",
            summary="Outro conteúdo técnico",
            link="https://example.com/feed-geral",
        )

        def parse_por_url(url):
            if "news.google.com/rss/search" in url:
                return SimpleNamespace(entries=[google_entry])
            if "techcrunch.com" in url:
                return SimpleNamespace(entries=[feed_entry])
            return SimpleNamespace(entries=[])

        parse_feed.side_effect = parse_por_url
        extrair.return_value = {
            "fonte_extraida": True,
            "conteudo_fonte": "Conteúdo integral extraído",
            "titulo_fonte": "Título confirmado",
        }

        from agents.pesquisador import _descobrir_e_extrair_fontes

        evidencias, erros = _descobrir_e_extrair_fontes(
            "microsserviços Java", max_fontes=1
        )

        self.assertTrue(parse_feed.call_args_list[0].args[0].startswith(
            "https://news.google.com/rss/search?"
        ))
        self.assertEqual(len(evidencias), 1)
        self.assertEqual(evidencias[0]["url"], "https://example.com/google-news")
        self.assertEqual(erros, [])
        extrair.assert_called_once_with("https://example.com/google-news")

    @patch("agents.pesquisador.extrair_conteudo_fonte")
    @patch("feedparser.parse")
    def test_falha_no_google_news_nao_interrompe_feeds_gerais(self, parse_feed, extrair):
        feed_entry = SimpleNamespace(
            title="Segurança de aplicações",
            summary="Análise técnica de segurança",
            link="https://example.com/feed-fallback",
        )

        def parse_por_url(url):
            if "news.google.com/rss/search" in url:
                raise RuntimeError("Google News indisponível")
            if "techcrunch.com" in url:
                return SimpleNamespace(entries=[feed_entry])
            return SimpleNamespace(entries=[])

        parse_feed.side_effect = parse_por_url
        extrair.return_value = {
            "fonte_extraida": True,
            "conteudo_fonte": "Conteúdo integral extraído",
            "titulo_fonte": "Título confirmado",
        }

        from agents.pesquisador import _descobrir_e_extrair_fontes

        evidencias, erros = _descobrir_e_extrair_fontes("segurança de aplicações")

        self.assertEqual(len(evidencias), 1)
        self.assertEqual(evidencias[0]["url"], "https://example.com/feed-fallback")
        self.assertIn("falha_na_descoberta_de_fontes", erros)
        extrair.assert_called_once_with("https://example.com/feed-fallback")


if __name__ == "__main__":
    unittest.main()
