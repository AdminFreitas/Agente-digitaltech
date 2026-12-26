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


if __name__ == "__main__":
    unittest.main()
