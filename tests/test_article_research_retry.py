import unittest
from unittest.mock import patch

import rodar_agente
from agents import pesquisador


class ArticleResearchRecoveryTests(unittest.TestCase):
    def test_accented_category_selects_its_curated_alternative_topics(self):
        primeiro = pesquisador._fallback_sugerir_tema("Programação")
        segundo = pesquisador._fallback_sugerir_tema(
            "Programação",
            temas_recentes=[primeiro],
        )

        self.assertEqual(
            primeiro,
            "Como estruturar testes de integração para APIs RESTful",
        )
        self.assertEqual(
            segundo,
            "Como validar contratos de APIs com OpenAPI e ferramentas de teste",
        )
        self.assertNotEqual(primeiro, segundo)

    @patch("rodar_agente.random.choice", return_value="Carreira")
    @patch("rodar_agente._buscar_temas_recentes", return_value=[])
    @patch("rodar_agente.carregar_topicos_last30days", return_value=[])
    @patch("rodar_agente.selecionar_topicos_artigo", return_value=[])
    @patch(
        "rodar_agente.pesquisador.sugerir_tema",
        side_effect=[
            "Como montar um portfólio backend com projetos documentados",
            "Como documentar APIs backend com OpenAPI",
        ],
    )
    @patch(
        "rodar_agente.gerar_e_processar_artigo",
        side_effect=[
            RuntimeError("pesquisa_insuficiente: fontes_tematicamente_insuficientes:1/2"),
            {"status": "publicado", "id": 999, "slug": "api-openapi"},
        ],
    )
    def test_retries_alternate_topic_only_after_research_failure(
        self, gerar, sugerir, *_mocks
    ):
        self.assertTrue(rodar_agente.rodar_artigo(publicar=True))
        self.assertEqual(gerar.call_count, 2)
        self.assertEqual(sugerir.call_count, 2)
        self.assertEqual(gerar.call_args_list[1].args[0], "Como documentar APIs backend com OpenAPI")
        self.assertIn(
            "Como montar um portfólio backend com projetos documentados",
            sugerir.call_args_list[1].kwargs["temas_recentes"],
        )

    @patch("rodar_agente.random.choice", return_value="Carreira")
    @patch("rodar_agente._buscar_temas_recentes", return_value=[])
    @patch("rodar_agente.carregar_topicos_last30days", return_value=[])
    @patch("rodar_agente.selecionar_topicos_artigo", return_value=[])
    @patch("rodar_agente.pesquisador.sugerir_tema", return_value="Tema inicial")
    @patch(
        "rodar_agente.gerar_e_processar_artigo",
        side_effect=RuntimeError("verificacao_factual_final_falhou"),
    )
    def test_does_not_retry_after_editorial_or_publication_failure(
        self, gerar, *_mocks
    ):
        self.assertFalse(rodar_agente.rodar_artigo(publicar=True))
        gerar.assert_called_once()

    @staticmethod
    def _evidencias_sem_metadado_de_confiabilidade():
        trecho = (
            "O documento descreve o funcionamento do DNS, os registros e os "
            "limites técnicos da resolução de nomes. A evidência apresenta "
            "definições, contexto operacional e informações verificáveis. "
        ) * 4
        return [
            {
                "url": "https://www.rfc-editor.org/info/rfc1035/",
                "titulo_fonte": "RFC 1035: Domain names",
                "conteudo_fonte": trecho,
            },
            {
                "url": "https://unit42.paloaltonetworks.com/connecting-the-dots-in-cyber-threat-campaigns-part-2-passive-dns/",
                "titulo_fonte": "Connecting the Dots: Passive DNS",
                "conteudo_fonte": trecho,
            },
        ]

    def test_deterministic_briefing_classifies_sources_from_their_urls(self):
        evidencias = self._evidencias_sem_metadado_de_confiabilidade()

        briefing = pesquisador._briefing_deterministico_de_evidencias(
            "Como analisar registros DNS passivos",
            "Segurança",
            evidencias,
        )

        self.assertIsNotNone(briefing)
        self.assertEqual(briefing.estado_pesquisa, "ok")
        self.assertTrue(briefing.pergunta_principal)
        self.assertTrue(briefing.angulo)
        self.assertGreaterEqual(len(briefing.pontos_chave), 3)

    @patch.object(pesquisador, "gerar_json_com_metadados", side_effect=RuntimeError("quota HTTP 429"))
    @patch.object(pesquisador, "compactar_evidencias_para_prompt", side_effect=lambda evidencias, _tema: evidencias)
    @patch.object(
        pesquisador,
        "_descobrir_e_extrair_fontes",
        side_effect=lambda _tema: (ArticleResearchRecoveryTests._evidencias_sem_metadado_de_confiabilidade(), []),
    )
    def test_llm_quota_uses_deterministic_briefing_without_repeating_provider_chain(
        self, _descobrir, _compactar, gerar_json
    ):
        resultado = pesquisador.pesquisar_tema(
            "Como analisar registros DNS passivos",
            "Segurança",
        )

        self.assertEqual(resultado["estado_pesquisa"], "ok")
        self.assertEqual(gerar_json.call_count, 1)
        self.assertGreaterEqual(len(resultado["pontos_chave"]), 3)
        self.assertTrue(resultado["pergunta_principal"])
        self.assertTrue(resultado["angulo"])


if __name__ == "__main__":
    unittest.main()
