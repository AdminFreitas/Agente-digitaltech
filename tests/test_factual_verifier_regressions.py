"""Regressões semânticas e estruturais do verificador factual."""
import json
import unittest

from agents import revisor


def artigo_com_evidencia(conteudo):
    return {
        "titulo": "Projeto Aurora: anúncio da empresa",
        "excerpt": "A empresa apresentou o projeto.",
        "conteudo_markdown": "A empresa apresentou o Projeto Aurora.",
        "evidencias": [{
            "url": "https://empresa.example/noticia",
            "url_canonica_fonte": "https://empresa.example/noticia",
            "titulo_fonte": "Empresa anuncia Projeto Aurora, mas não confirma data de lançamento",
            "fonte_extraida": True,
            "conteudo_fonte": conteudo,
            "conteudo_fonte_truncado": True,
        }],
    }


class FactualVerifierRegressionTests(unittest.TestCase):
    def test_prompt_explicitly_preserves_negation_and_modality(self):
        prompt = revisor._montar_prompt_verificacao(artigo_com_evidencia(
            "A empresa não confirmou a data. O lançamento pode ocorrer futuramente."
        ))

        self.assertIn("Preserve rigorosamente a polaridade e a modalidade", prompt)
        self.assertIn("negação não pode virar afirmação", prompt)
        self.assertIn("possibilidade não pode virar certeza", prompt)

    def test_source_title_can_support_its_own_claim_without_body_repetition(self):
        prompt = revisor._montar_prompt_verificacao(artigo_com_evidencia(
            "A empresa publicou um comunicado sobre o projeto."
        ))

        self.assertIn(
            "Empresa anuncia Projeto Aurora, mas não confirma data de lançamento",
            prompt,
        )
        self.assertIn("O título da fonte faz parte da evidência apresentada", prompt)
        self.assertIn("mesmo quando o corpo extraído não a repete", prompt)
        self.assertIn("se o corpo contradisser o título", prompt)

    def test_prompt_limits_absence_claims_to_the_supplied_excerpt(self):
        prompt = revisor._montar_prompt_verificacao(artigo_com_evidencia(
            "A empresa apresentou o projeto."
        ))

        self.assertIn("não conclua que a informação está ausente da fonte completa", prompt)
        self.assertIn("não existem dados oficiais", prompt)
        self.assertIn("seu alcance", prompt)

    def test_identical_input_builds_identical_prompt(self):
        artigo = artigo_com_evidencia(
            "A empresa anunciou o Projeto Aurora. "
            "A data de lançamento ainda não foi confirmada. " + ("Contexto adicional. " * 60)
        )

        self.assertEqual(
            revisor._montar_prompt_verificacao(artigo),
            revisor._montar_prompt_verificacao(artigo),
        )

    def test_unsupported_claim_remains_rejected(self):
        urls = {"https://empresa.example/noticia"}
        resposta = json.dumps({
            "afirmacoes": [{
                "texto": "A empresa confirmou a data de lançamento.",
                "suportada": False,
                "fonte": "",
                "motivo": "A fonte informa que a data não foi confirmada.",
            }]
        }, ensure_ascii=False)

        resultado = revisor._interpretar_resposta_verificacao(resposta, urls)

        self.assertFalse(resultado["aprovada"])
        self.assertFalse(resultado["afirmacoes"][0]["suportada"])

    def test_supported_claim_with_unextracted_url_is_rejected(self):
        urls = {"https://empresa.example/noticia"}
        resposta = json.dumps({
            "afirmacoes": [{
                "texto": "A empresa anunciou o projeto.",
                "suportada": True,
                "fonte": "https://outro.example/fonte",
                "motivo": "",
            }]
        }, ensure_ascii=False)

        with self.assertRaisesRegex(ValueError, "fonte_nao_presente_nas_evidencias"):
            revisor._interpretar_resposta_verificacao(resposta, urls)


if __name__ == "__main__":
    unittest.main()
