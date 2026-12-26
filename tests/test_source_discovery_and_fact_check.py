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
        self.assertIn('"java"', consulta)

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

    def test_consulta_zero_day_expande_termos_e_remove_palavras_de_enfase(self):
        from agents.pesquisador import _descobrir_e_extrair_fontes

        with patch(
            "agents.pesquisador._baixar_e_parsear_feed",
            return_value=SimpleNamespace(entries=[]),
        ) as parse_feed:
            _descobrir_e_extrair_fontes(
                "Zero-Day: o mercado oculto onde uma falha no seu celular vale milhões",
                max_fontes=1,
            )

        consulta = parse_qs(urlparse(parse_feed.call_args_list[0].args[0]).query)["q"][0]
        self.assertIn('"zero-day" OR "zero day"', consulta)
        self.assertIn('"falha" OR "vulnerability"', consulta)
        self.assertIn('"celular" OR "mobile"', consulta)
        self.assertNotIn('"mercado"', consulta)
        self.assertNotIn('"oculto"', consulta)
        self.assertNotIn('"milhões"', consulta)

    def test_zero_day_mobile_topic_adds_official_primary_sources(self):
        from agents.pesquisador import _fontes_primarias_tematicas

        fontes = _fontes_primarias_tematicas(
            "Como funcionam vulnerabilidades zero-day em celulares"
        )
        urls = {fonte["url"] for fonte in fontes}

        self.assertIn("https://www.cisa.gov/known-exploited-vulnerabilities-catalog", urls)
        self.assertIn("https://nvd.nist.gov/vuln/search", urls)
        self.assertIn("https://source.android.com/docs/security/bulletin", urls)
        self.assertIn("https://support.apple.com/en-us/100100", urls)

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
        self.assertEqual(extrair.call_count, 2)
        self.assertEqual(extrair.call_args_list[0].args[0], "https://example.com/google-news")
        self.assertEqual(extrair.call_args_list[1].args[0], "https://example.com/feed-geral")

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


    def test_selecao_resgata_fonte_primaria_depois_de_varias_secundarias(self):
        from agents.pesquisador import _selecionar_evidencias_diversas

        evidencias = [
            {"url": "https://reuters.com/a", "url_canonica_fonte": "https://reuters.com/a", "conteudo_fonte": "A"},
            {"url": "https://apnews.com/b", "url_canonica_fonte": "https://apnews.com/b", "conteudo_fonte": "B"},
            {"url": "https://bbc.com/c", "url_canonica_fonte": "https://bbc.com/c", "conteudo_fonte": "C"},
            {"url": "https://arstechnica.com/d", "url_canonica_fonte": "https://arstechnica.com/d", "conteudo_fonte": "D"},
            {"url": "https://techcrunch.com/e", "url_canonica_fonte": "https://techcrunch.com/e", "conteudo_fonte": "E"},
            {"url": "https://www.nist.gov/f", "url_canonica_fonte": "https://www.nist.gov/f", "conteudo_fonte": "F"},
        ]

        selecionadas = _selecionar_evidencias_diversas(evidencias, max_fontes=2)

        self.assertEqual(len(selecionadas), 2)
        self.assertEqual(selecionadas[0]["url"], "https://www.nist.gov/f")
        self.assertEqual(selecionadas[1]["url"], "https://reuters.com/a")

    @patch("agents.pesquisador.extrair_conteudo_fonte")
    @patch("agents.pesquisador._baixar_e_parsear_feed")
    def test_coleta_varios_resultados_para_encontrar_fonte_primaria(self, parse_feed, extrair):
        from agents.pesquisador import _descobrir_e_extrair_fontes

        dominios = [
            "reuters.com", "apnews.com", "bbc.com", "arstechnica.com",
            "techcrunch.com", "nist.gov",
        ]
        entries = [
            SimpleNamespace(
                title="Microsserviços e segurança",
                summary="Análise técnica do tema",
                link=f"https://{dominio}/artigo",
                source=SimpleNamespace(title=dominio),
            )
            for dominio in dominios
        ]

        def parse_por_url(url, _feedparser=None):
            if "news.google.com/rss/search" in url:
                return SimpleNamespace(entries=entries)
            return SimpleNamespace(entries=[])

        parse_feed.side_effect = parse_por_url

        def extrair_por_url(url):
            return {
                "fonte_extraida": True,
                "conteudo_fonte": "Conteúdo técnico extraído com sucesso.",
                "titulo_fonte": "Artigo técnico",
                "url_canonica_fonte": url,
            }

        extrair.side_effect = extrair_por_url

        evidencias, erros = _descobrir_e_extrair_fontes(
            "microsserviços e segurança", max_fontes=2
        )

        self.assertEqual(extrair.call_count, 6)
        self.assertEqual(len(evidencias), 2)
        self.assertEqual(evidencias[0]["url_canonica_fonte"], "https://nist.gov/artigo")
        self.assertEqual(evidencias[1]["url_canonica_fonte"], "https://reuters.com/artigo")
        self.assertEqual(erros, [])



    def test_classifica_blogs_oficiais_dos_fornecedores_como_fontes_primarias(self):
        from services.source_reliability import classificar_confiabilidade

        self.assertEqual(
            classificar_confiabilidade("https://www.microsoft.com/security/blog")["nivel"],
            "alta",
        )
        self.assertEqual(
            classificar_confiabilidade("https://github.blog/security")["nivel"],
            "alta",
        )



    @patch("agents.pesquisador.extrair_conteudo_fonte")
    @patch("agents.pesquisador._baixar_e_parsear_feed")
    def test_usa_busca_or_quando_consulta_exata_nao_retorna_resultados(self, parse_feed, extrair):
        from agents.pesquisador import _descobrir_e_extrair_fontes

        entrada = SimpleNamespace(
            title="Análise sobre roteadores expostos",
            summary="Pesquisa técnica sobre vulnerabilidades em redes domésticas",
            link="https://reuters.com/security/router-exposure",
            source=SimpleNamespace(title="Reuters"),
        )
        consultas_google = []

        def parse_por_url(url, _feedparser=None):
            if "news.google.com/rss/search" in url:
                consultas_google.append(parse_qs(urlparse(url).query)["q"][0])
                if len(consultas_google) == 1:
                    return SimpleNamespace(entries=[])
                return SimpleNamespace(entries=[entrada])
            return SimpleNamespace(entries=[])

        parse_feed.side_effect = parse_por_url
        extrair.return_value = {
            "fonte_extraida": True,
            "conteudo_fonte": "A reportagem descreve a exposição de roteadores.",
            "titulo_fonte": "Análise sobre roteadores expostos",
            "url_canonica_fonte": "https://reuters.com/security/router-exposure",
        }

        evidencias, erros = _descobrir_e_extrair_fontes(
            "Como investigar vulnerabilidades de roteadores expostos em redes domésticas",
            max_fontes=1,
        )

        self.assertEqual(len(consultas_google), 2)
        self.assertNotEqual(consultas_google[0], consultas_google[1])
        self.assertIn(" OR ", consultas_google[1])
        self.assertEqual(len(evidencias), 1)
        self.assertEqual(evidencias[0]["url_canonica_fonte"], "https://reuters.com/security/router-exposure")
        self.assertEqual(erros, [])



    def test_fontes_primarias_tematicas_sao_incluidas_para_osint_e_certificados(self):
        from agents.pesquisador import _fontes_primarias_tematicas

        fontes = _fontes_primarias_tematicas(
            "Como usar OSINT para mapear a superfície de ataque digital a partir de metadados de certificados digitais"
        )
        urls = {item["url"] for item in fontes}
        self.assertIn(
            "https://letsencrypt.org/docs/ct-logs/",
            urls,
        )
        self.assertIn(
            "https://www.rfc-editor.org/rfc/rfc9162.html",
            urls,
        )
        self.assertIn(
            "https://docs.censys.com/docs/platform-certificate-dataset",
            urls,
        )
        self.assertTrue(any("owasp.github.io" in url for url in urls))
        self.assertEqual(len(urls), len(fontes))

    @patch("agents.pesquisador.extrair_conteudo_fonte")
    @patch("agents.pesquisador._baixar_e_parsear_feed")
    def test_extrai_fontes_primarias_tematicas_antes_dos_agregadores(self, parse_feed, extrair):
        from agents.pesquisador import _descobrir_e_extrair_fontes

        parse_feed.return_value = SimpleNamespace(entries=[])
        extrair.side_effect = lambda url: {
            "fonte_extraida": True,
            "conteudo_fonte": "Documentação técnica oficial sobre certificados e transparência.",
            "titulo_fonte": "Referência técnica",
            "url_canonica_fonte": url,
        }

        evidencias, erros = _descobrir_e_extrair_fontes(
            "OSINT para mapear superfície de ataque por metadados de certificados TLS",
            max_fontes=5,
        )

        urls_tentadas = [chamada.args[0] for chamada in extrair.call_args_list]
        self.assertIn("https://letsencrypt.org/docs/ct-logs/", urls_tentadas)
        self.assertIn("https://www.rfc-editor.org/rfc/rfc9162.html", urls_tentadas)
        self.assertEqual(urls_tentadas[0].split("/")[2], "owasp.github.io")
        self.assertEqual(len(evidencias), 5)
        self.assertEqual(erros, [])

    def test_classifica_referencias_primarias_de_certificados_e_osint(self):
        from services.source_reliability import classificar_confiabilidade

        urls = [
            "https://letsencrypt.org/docs/ct-logs/",
            "https://www.rfc-editor.org/rfc/rfc9162.html",
            "https://docs.censys.com/docs/platform-certificate-dataset",
            "https://chromium.googlesource.com/chromium/src/+/master/net/docs/certificate-transparency.md",
            "https://owasp.github.io/www-project-web-security-testing-guide/latest/",
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(classificar_confiabilidade(url)["nivel"], "alta")


    def test_research_publishers_and_technical_press_are_classified_as_independent(self):
        from services.source_reliability import classificar_confiabilidade

        for url in (
            "https://www.thoughtworks.com/insights/blog/example",
            "https://projectzero.google/2026/research.html",
            "https://anmolkabra.com/blog/research/",
            "https://www.bleepingcomputer.com/news/security/example/",
        ):
            with self.subTest(url=url):
                self.assertEqual(classificar_confiabilidade(url)["nivel"], "media")

    def test_rss_de_documentacao_oficial_e_primario_e_imprensa_e_independente(self):
        from agents.pesquisador import _papel_fonte_por_url

        self.assertEqual(
            _papel_fonte_por_url("https://learn.microsoft.com/security/blog/feed/"),
            "primary",
        )
        self.assertEqual(
            _papel_fonte_por_url("https://www.reuters.com/technology/example/"),
            "independent",
        )

    def test_dominio_sem_classificacao_nao_e_promovido_a_fonte_independente(self):
        from agents.pesquisador import _papel_fonte_por_url

        self.assertEqual(
            _papel_fonte_por_url("https://unknown-blog.example/article"),
            "unclassified",
        )

if __name__ == "__main__":
    unittest.main()
