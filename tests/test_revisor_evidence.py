import json
import unittest
from contextlib import nullcontext
from unittest.mock import patch


EVIDENCIA = {
    "url": "https://example.com/fonte",
    "url_canonica_fonte": "https://example.com/canonica",
    "fonte_extraida": True,
    "conteudo_fonte": "A fonte sustenta o fato.",
}


def artigo():
    return {
        "titulo": "Título",
        "slug": "titulo",
        "categoria": "Tecnologia",
        "conteudo_markdown": "## Texto\n\nA afirmação foi publicada.",
        "evidencias": [dict(EVIDENCIA)],
        "metadado_extra": {"preservar": True},
    }


def resposta(*afirmacoes):
    return json.dumps({"afirmacoes": list(afirmacoes)})


class RevisorEvidenceTests(unittest.TestCase):
    def test_pipeline_forwards_research_and_reviewer_result_without_publishing(self):
        from pipeline import gerar_artigos

        briefing = {
            "estado_pesquisa": "ok",
            "problemas": [],
            "evidencias": [dict(EVIDENCIA)],
        }
        generated = {"slug": "titulo", "titulo": "Título", "categoria": "Tecnologia"}
        reviewed = {**generated, "verificacao_factual": {"estado": "ok", "afirmacoes": []}}
        with patch.object(gerar_artigos.pesquisador, "pesquisar_tema", return_value=briefing) as pesquisa, \
             patch.object(gerar_artigos.editor, "gerar_artigo_base", return_value=generated) as editor, \
             patch.object(gerar_artigos, "_sessao_curta", return_value=nullcontext(object())), \
             patch.object(gerar_artigos, "ArtigoRepository") as repo, \
             patch.object(gerar_artigos, "exigir_qualidade_editorial", return_value={"aprovada": True, "palavras": 400, "fontes": 1}), \
             patch.object(gerar_artigos.revisor, "revisar_artigo", return_value=reviewed) as revisor, \
             patch.object(gerar_artigos, "buscar_imagem_capa", return_value=None), \
             patch.object(gerar_artigos.seo, "otimizar_seo", side_effect=lambda article, imagem: article), \
             patch.object(gerar_artigos.publisher, "salvar_artigo", return_value=7):
            repo.return_value.listar_titulos_recentes.return_value = []
            repo.return_value.buscar_por_slug.return_value = None
            resultado = gerar_artigos.gerar_e_processar_artigo("Tema", "Tecnologia")

        pesquisa.assert_called_once_with("Tema", "Tecnologia")
        editor.assert_called_once_with("Tema", "Tecnologia", briefing=briefing)
        revisor.assert_called_once_with(generated, briefing=briefing)
        self.assertEqual(resultado["id"], 7)

    def test_validates_supported_claim_and_source(self):
        with patch("agents.revisor.gerar_texto", return_value=resposta({
            "texto": "A afirmação foi publicada.",
            "suportada": True,
            "fonte": EVIDENCIA["url"],
        })):
            resultado = __import__("agents.revisor", fromlist=["verificar_artigo"]).verificar_artigo(artigo())
        self.assertEqual(resultado["estado"], "ok")
        self.assertTrue(resultado["aprovada"])

    def test_keeps_valid_result_with_unsupported_claim(self):
        from agents.revisor import verificar_artigo
        with patch("agents.revisor.gerar_texto", return_value=resposta({
            "texto": "Não há suporte.", "suportada": False, "fonte": ""
        })):
            resultado = verificar_artigo(artigo())
        self.assertEqual(resultado["estado"], "ok")
        self.assertFalse(resultado["aprovada"])

    def test_retries_once_for_malformed_json_and_missing_structure(self):
        from agents.revisor import verificar_artigo
        for retorno in ("não é JSON", "{}"):
            with self.subTest(retorno=retorno), patch("agents.revisor.gerar_texto", return_value=retorno) as llm:
                self.assertEqual(verificar_artigo(artigo())["estado"], "erro")
                self.assertEqual(llm.call_count, 2)

    def test_retries_malformed_json_then_accepts_valid_supported_claim(self):
        from agents.revisor import verificar_artigo
        valid = resposta({"texto": "Fato", "suportada": True, "fonte": EVIDENCIA["url"]})
        with patch("agents.revisor.gerar_texto", side_effect=["{invalid json", valid]) as llm:
            resultado = verificar_artigo(artigo())
        self.assertEqual(llm.call_count, 2)
        self.assertEqual(resultado["estado"], "ok")
        self.assertTrue(resultado["aprovada"])

    def test_empty_claims_are_not_approved_and_trigger_retry(self):
        from agents.revisor import verificar_artigo
        with patch("agents.revisor.gerar_texto", return_value=resposta()) as llm:
            resultado = verificar_artigo(artigo())
        self.assertEqual(llm.call_count, 2)
        self.assertEqual(resultado["estado"], "erro")
        self.assertFalse(resultado.get("aprovada", False))

    def test_rejects_invalid_claim_items(self):
        from agents.revisor import verificar_artigo
        casos = [
            ["não é dict"],
            [{"suportada": True, "fonte": EVIDENCIA["url"]}],
            [{"texto": "x", "suportada": "true", "fonte": EVIDENCIA["url"]}],
            [{"texto": "x", "suportada": True, "fonte": ""}],
            [{"texto": "x", "suportada": True, "fonte": "https://inventada.test"}],
        ]
        for afirmacoes in casos:
            with self.subTest(afirmacoes=afirmacoes), patch(
                "agents.revisor.gerar_texto", return_value=json.dumps({"afirmacoes": afirmacoes})
            ):
                self.assertEqual(verificar_artigo(artigo())["estado"], "erro")

    def test_accepts_canonical_evidence_url(self):
        from agents.revisor import verificar_artigo
        with patch("agents.revisor.gerar_texto", return_value=resposta({
            "texto": "Fato", "suportada": True, "fonte": EVIDENCIA["url_canonica_fonte"]
        })):
            self.assertEqual(verificar_artigo(artigo())["estado"], "ok")

    def test_rejects_missing_evidence_and_service_failure(self):
        from agents.revisor import verificar_artigo
        self.assertEqual(verificar_artigo({"conteudo_markdown": "x", "evidencias": []})["erro"], "evidencias_ausentes")
        with patch("agents.revisor.gerar_texto", side_effect=RuntimeError("indisponível")):
            resultado = verificar_artigo(artigo())
        self.assertEqual(resultado["erro"], "servico_verificacao_indisponivel")

    def test_review_verifies_before_editorial_revision_and_preserves_metadata(self):
        from agents.revisor import revisar_artigo
        factual = resposta({"texto": "Fato", "suportada": True, "fonte": EVIDENCIA["url"]})
        chamadas = []

        def llm(prompt):
            chamadas.append(prompt)
            return factual if "Verifique o artigo" in prompt else "## Texto revisado\n\nConteúdo."

        original = artigo()
        with patch("agents.revisor.gerar_texto", side_effect=llm):
            resultado = revisar_artigo(original)
        self.assertEqual(len(chamadas), 2)
        self.assertIn("Verifique o artigo", chamadas[0])
        self.assertIn("RESULTADO DA VERIFICAÇÃO FACTUAL", chamadas[1])
        self.assertEqual(resultado["metadado_extra"], original["metadado_extra"])
        self.assertNotIn("verificacao_factual", original)
        self.assertEqual(resultado["verificacao_factual"]["estado"], "ok")

    def test_review_does_not_run_editorial_revision_after_technical_failure(self):
        from agents.revisor import revisar_artigo
        original = artigo()
        with patch("agents.revisor.gerar_texto", return_value="{}") as llm:
            resultado = revisar_artigo(original)
        self.assertEqual(llm.call_count, 2)
        self.assertEqual(resultado["conteudo_markdown"], original["conteudo_markdown"])
        self.assertEqual(resultado["verificacao_factual"]["estado"], "erro")


if __name__ == "__main__":
    unittest.main()
