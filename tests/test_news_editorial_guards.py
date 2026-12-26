import unittest
from unittest.mock import patch

from agents import pesquisador, revisor
from agents.pesquisador import CandidatoNoticia
from pipeline.gerar_noticias import SemNoticiaNova, gerar_e_processar_noticia


class NewsEditorialGuardTests(unittest.TestCase):
    def test_pipeline_sends_broad_candidate_pool_to_editor_in_chief(self):
        with patch(
            "pipeline.gerar_noticias.pesquisador.pesquisar_noticias",
            return_value=[],
        ) as pesquisar:
            with self.assertRaises(SemNoticiaNova):
                gerar_e_processar_noticia()

        pesquisar.assert_called_once_with(max_itens=None)

    def test_multiple_sources_do_not_upgrade_unverified_claim_to_reported_fact(self):
        principal = CandidatoNoticia(
            titulo="Empresa anuncia nova plataforma de inteligência artificial",
            resumo="Anúncio publicado pela empresa.",
            fonte="Fonte Primária",
            link="https://empresa.example/noticia",
            guid="primary",
            publicado_em="2026-12-26T10:00:00+00:00",
            recencia_horas=1,
            classificacao_veracidade="nao_verificado",
        )
        independente = CandidatoNoticia(
            titulo="Empresa anuncia nova plataforma de inteligência artificial",
            resumo="Veículo independente relata o anúncio.",
            fonte="Veículo Independente",
            link="https://veiculo.example/tecnologia",
            guid="secondary",
            publicado_em="2026-12-26T10:10:00+00:00",
            recencia_horas=1,
            classificacao_veracidade="fato_reportado",
        )

        agrupados = pesquisador._agrupar_fontes([principal, independente])

        self.assertEqual(len(agrupados), 1)
        self.assertEqual(agrupados[0].classificacao_veracidade, "nao_verificado")
        self.assertEqual(len(agrupados[0].fontes_adicionais), 1)

    def test_factual_reviewer_distinguishes_source_limits_from_universal_absence(self):
        prompt = revisor._montar_prompt_verificacao({
            "titulo": "Exemplo de notícia",
            "excerpt": "Resumo factual.",
            "conteudo_markdown": "O anúncio foi publicado pela empresa.",
            "evidencias": [{
                "url": "https://empresa.example/noticia",
                "titulo_fonte": "Comunicado oficial",
                "fonte_extraida": True,
                "conteudo_fonte": "A empresa publicou o anúncio.",
            }],
        })

        self.assertIn("ausência de informação nas fontes consultadas", prompt)
        self.assertIn("não existem dados oficiais", prompt)
        self.assertIn("alcance", prompt)


if __name__ == "__main__":
    unittest.main()
