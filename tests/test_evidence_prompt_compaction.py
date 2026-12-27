"""Testes da seleção contextual de evidências enviadas ao LLM."""
import unittest

from agents import revisor
from radar.evidence import compactar_evidencias_para_prompt


class EvidencePromptCompactionTests(unittest.TestCase):
    def test_compaction_preserves_adjacent_negation_and_does_not_mutate_source(self):
        conteudo = (
            "Introdução geral sobre o setor e seu histórico recente. "
            "A empresa apresentou o Projeto Aurora durante o evento anual. "
            "A empresa ainda não confirmou a data de lançamento do projeto. "
            + ("Informação contextual sem relação direta com a pauta. " * 30)
        )
        original = {
            "url": "https://empresa.example/noticia",
            "fonte_extraida": True,
            "conteudo_fonte": conteudo,
        }

        compactada = compactar_evidencias_para_prompt(
            [original],
            "A empresa apresentou o Projeto Aurora e a data de lançamento.",
            limite_por_fonte=300,
        )[0]

        self.assertIn("não confirmou a data de lançamento", compactada["conteudo_fonte"])
        self.assertTrue(compactada["conteudo_compactado_para_prompt"])
        self.assertTrue(compactada["conteudo_truncado_para_prompt"])
        self.assertGreater(
            compactada["conteudo_fonte_caracteres_original"],
            compactada["conteudo_fonte_caracteres_prompt"],
        )
        self.assertEqual(original["conteudo_fonte"], conteudo)

    def test_relevant_sentence_is_kept_when_neighbor_group_exceeds_limit(self):
        frase_relevante = "A empresa anunciou o Projeto Aurora durante o evento anual."
        conteudo = (
            "Introdução geral ao comunicado. "
            + ("Contexto extenso anterior sem relação direta com a pauta " * 5)
            + ". "
            + frase_relevante
            + " "
            + ("Contexto extenso posterior sem relação direta com a pauta " * 5)
            + "."
        )
        compactada = compactar_evidencias_para_prompt(
            [{
                "url": "https://empresa.example/noticia",
                "fonte_extraida": True,
                "conteudo_fonte": conteudo,
            }],
            "empresa anunciou Projeto Aurora evento",
            limite_por_fonte=300,
        )[0]

        self.assertIn(frase_relevante, compactada["conteudo_fonte"])

    def test_compaction_is_deterministic_for_identical_inputs(self):
        evidencias = [{
            "url": "https://empresa.example/noticia",
            "fonte_extraida": True,
            "conteudo_fonte": (
                "Abertura da fonte. "
                "A empresa anunciou o Projeto Aurora. "
                "A data ainda não foi confirmada. "
                + ("Conteúdo de contexto. " * 40)
            ),
        }]
        referencia = "empresa Projeto Aurora data confirmada"

        primeira = compactar_evidencias_para_prompt(evidencias, referencia)
        segunda = compactar_evidencias_para_prompt(evidencias, referencia)

        self.assertEqual(primeira, segunda)

    def test_verification_prompt_discloses_compaction_and_extraction_truncation(self):
        artigo = {
            "titulo": "Projeto Aurora",
            "conteudo_markdown": "A empresa anunciou o Projeto Aurora.",
            "evidencias": [{
                "url": "https://empresa.example/noticia",
                "titulo_fonte": "Comunicado sobre o Projeto Aurora",
                "fonte_extraida": True,
                "conteudo_fonte": (
                    "A empresa anunciou o Projeto Aurora. "
                    + ("Detalhes adicionais do comunicado. " * 40)
                ),
                "conteudo_fonte_truncado": True,
            }],
        }

        prompt = revisor._montar_prompt_verificacao(artigo)

        self.assertIn("Conteúdo compactado para o prompt: sim", prompt)
        self.assertIn("Conteúdo truncado na extração original: sim", prompt)
        self.assertIn("Caracteres enviados:", prompt)


if __name__ == "__main__":
    unittest.main()
