import unittest
from types import SimpleNamespace
from unittest.mock import patch

from agents.pesquisador import _termos_busca_artigo
from agents.revisor import _interpretar_resposta_verificacao
from pipeline.gerar_noticias import _sanitizar_detalhe_verificacao
from urllib.parse import parse_qs, urlparse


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

    def test_consulta_google_news_prioriza_conceitos_centrais_em_temas_longos(self):
        from agents.pesquisador import _descobrir_e_extrair_fontes

        with patch("agents.pesquisador._baixar_e_parsear_feed", return_value=SimpleNamespace(entries=[])) as parse_feed:
            _descobrir_e_extrair_fontes(
                "Como planejar e executar a migração de um monólito Java legacy "
                "para arquitetura de microsserviços com Spring Boot, Docker e "
                "estratégias de zero downtime",
                max_fontes=1,
            )

        url = parse_feed.call_args_list[0].args[0]
        consulta = parse_qs(urlparse(url).query)["q"][0]
        self.assertIn('("migração" OR "migration")', consulta)
        self.assertIn('"monólito" OR "monolith"', consulta)
        self.assertIn('"microsserviços" OR "microservices"', consulta)
        self.assertNotIn('"legacy"', consulta)
        self.assertNotIn('"java"', consulta)

    def test_consulta_google_news_mantem_conceitos_tecnicos_de_temas_curto(self):
        from agents.pesquisador import _descobrir_e_extrair_fontes

        with patch("agents.pesquisador._baixar_e_parsear_feed", return_value=SimpleNamespace(entries=[])) as parse_feed:
            _descobrir_e_extrair_fontes(
                "migração de monólito Java para microsserviços", max_fontes=1
            )

        url = parse_feed.call_args_list[0].args[0]
        consulta = parse_qs(urlparse(url).query)["q"][0]
        self.assertIn('("migração" OR "migration")', consulta)
        self.assertIn('"monólito" OR "monolith"', consulta)
        self.assertIn('"java"', consulta)
        self.assertIn('("microsserviços" OR "microservices")', consulta)

    def test_sanitiza_detalhes_externos_antes_do_log(self):
        detalhe = (
            "Falha Bearer abc.def.ghi api_key=segredo "
            "https://api.example.com/erro?token=privado\n"
        )
        resultado = _sanitizar_detalhe_verificacao(detalhe)
        self.assertNotIn("abc.def.ghi", resultado)
        self.assertNotIn("segredo", resultado)
        self.assertNotIn("token=privado", resultado)
        self.assertIn("[REDACTED]", resultado)
        self.assertNotIn("\n", resultado)

    def test_limita_tamanho_do_detalhe_de_log(self):
        resultado = _sanitizar_detalhe_verificacao("x" * 500, limite=40)
        self.assertEqual(len(resultado), 41)
        self.assertTrue(resultado.endswith("…"))

    @patch("agents.pesquisador.extrair_conteudo_fonte")
    @patch("agents.pesquisador._baixar_e_parsear_feed")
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

        def parse_por_url(url, _feedparser=None):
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
    @patch("agents.pesquisador._baixar_e_parsear_feed")
    def test_falha_no_google_news_nao_interrompe_feeds_gerais(self, parse_feed, extrair):
        feed_entry = SimpleNamespace(
            title="Segurança de aplicações",
            summary="Análise técnica de segurança",
            link="https://example.com/feed-fallback",
        )

        def parse_por_url(url, _feedparser=None):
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
