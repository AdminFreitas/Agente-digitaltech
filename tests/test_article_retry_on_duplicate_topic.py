import unittest
from unittest.mock import patch

import rodar_agente


class ArticleRetryOnDuplicateTopicTests(unittest.TestCase):
    @patch("rodar_agente.random.choice", return_value="Desenvolvimento Web")
    @patch("rodar_agente._buscar_temas_recentes", return_value=[])
    @patch("rodar_agente.carregar_topicos_last30days", return_value=[])
    @patch("rodar_agente.selecionar_topicos_artigo", return_value=[])
    @patch(
        "rodar_agente.pesquisador.sugerir_tema",
        side_effect=["Pauta inicial", "Pauta já publicada", "Pauta alternativa inédita"],
    )
    @patch(
        "rodar_agente.gerar_e_processar_artigo",
        side_effect=[
            RuntimeError("pesquisa_insuficiente: fontes_tematicamente_insuficientes"),
            RuntimeError("pauta_repetida_antes_da_geracao: tema semelhante já publicado"),
            {"status": "publicado"},
        ],
    )
    def test_duplicate_topic_does_not_stop_remaining_research_attempts(
        self,
        gerar,
        sugerir,
        selecionar,
        carregar,
        recentes,
        categoria,
    ):
        self.assertTrue(rodar_agente.rodar_artigo(publicar=True))
        self.assertEqual(gerar.call_count, 3)
        self.assertEqual(sugerir.call_count, 3)


if __name__ == "__main__":
    unittest.main()
