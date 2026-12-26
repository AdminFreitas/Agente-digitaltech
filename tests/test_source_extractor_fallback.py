import unittest
from unittest.mock import patch

from services import source_extractor


class SourceExtractorSemanticFallbackTests(unittest.TestCase):
    @unittest.skipIf(source_extractor.trafilatura is None, "Trafilatura não instalada")
    def test_extracts_article_content_when_trafilatura_cannot_identify_main(self):
        paragrafo = (
            "A documentação descreve a arquitetura do projeto, seus componentes, "
            "as dependências necessárias, o processo de instalação e os critérios "
            "de configuração. O texto explica também como executar os testes, "
            "interpretar os resultados e validar o comportamento em ambiente real. "
        )
        html = (
            "<html><body><nav>Menu de navegação que não deve ser extraído.</nav>"
            "<main><article><h1>Guia técnico do projeto</h1>"
            f"<p>{paragrafo} Primeiro cenário de validação.</p>"
            f"<p>{paragrafo} Segundo cenário de validação.</p>"
            f"<p>{paragrafo} Terceiro cenário de validação.</p>"
            "</article></main><footer>Rodapé que não deve ser extraído.</footer>"
            "</body></html>"
        )
        with patch.object(source_extractor, "_baixar_html_seguro", return_value=(html, "https://example.org/guide")), patch.object(
            source_extractor.trafilatura, "extract", return_value=None
        ), patch.object(source_extractor.trafilatura, "extract_metadata", return_value=None):
            resultado = source_extractor.extrair_conteudo_fonte("https://example.org/guide")

        self.assertTrue(resultado["fonte_extraida"])
        self.assertEqual(resultado["metodo_extracao"], "html_semantico")
        self.assertGreaterEqual(len(resultado["conteudo_fonte"]), 300)
        self.assertNotIn("Menu de navegação", resultado["conteudo_fonte"])
        self.assertNotIn("Rodapé", resultado["conteudo_fonte"])

    @unittest.skipIf(source_extractor.trafilatura is None, "Trafilatura não instalada")
    def test_retries_trafilatura_with_recall_before_semantic_fallback(self):
        corpo = (
            "O boletim técnico descreve vulnerabilidades corrigidas, versões afetadas, "
            "medidas de mitigação e referências oficiais para verificar os detalhes. " * 5
        )
        html = "<html><body><main><div>Conteúdo técnico</div></main></body></html>"
        with patch.object(source_extractor, "_baixar_html_seguro", return_value=(html, "https://example.org/security")), \
             patch.object(source_extractor.trafilatura, "extract", side_effect=[None, corpo]) as extrair, \
             patch.object(source_extractor.trafilatura, "extract_metadata", return_value=None), \
             patch.object(source_extractor, "_extrair_texto_html_semantico", return_value=""):
            resultado = source_extractor.extrair_conteudo_fonte("https://example.org/security")

        self.assertTrue(resultado["fonte_extraida"])
        self.assertEqual(resultado["metodo_extracao"], "trafilatura_recall")
        self.assertEqual(extrair.call_count, 2)
        self.assertIn("medidas de mitigação", resultado["conteudo_fonte"])

    @unittest.skipIf(source_extractor.trafilatura is None, "Trafilatura não instalada")
    def test_json_ld_article_body_is_preserved_before_script_removal(self):
        import json
        corpo = (
            "O relatório técnico apresenta evidências verificáveis sobre a implementação, "
            "descreve os resultados observados, detalha as limitações e documenta os "
            "procedimentos de reprodução. " * 4
        )
        html = (
            "<html><body><div>Conteúdo sem semântica suficiente.</div>"
            "<script type='application/ld+json'>"
            + json.dumps({"@type": "Article", "articleBody": corpo})
            + "</script></body></html>"
        )
        with patch.object(source_extractor, "_baixar_html_seguro", return_value=(html, "https://example.org/report")), patch.object(
            source_extractor.trafilatura, "extract", return_value=None
        ), patch.object(source_extractor.trafilatura, "extract_metadata", return_value=None):
            resultado = source_extractor.extrair_conteudo_fonte("https://example.org/report")

        self.assertTrue(resultado["fonte_extraida"])
        self.assertEqual(resultado["metodo_extracao"], "html_semantico")
        self.assertIn("evidências verificáveis", resultado["conteudo_fonte"])

    @unittest.skipIf(source_extractor.trafilatura is None, "Trafilatura não instalada")
    def test_metadata_only_page_is_not_accepted_as_article_evidence(self):
        html = (
            "<html><head><title>Projeto técnico</title>"
            "<meta name='description' content='Descrição breve do projeto'></head>"
            "<body><nav>Menu</nav><footer>Rodapé</footer></body></html>"
        )
        with patch.object(source_extractor, "_baixar_html_seguro", return_value=(html, "https://example.org/meta")), patch.object(
            source_extractor.trafilatura, "extract", return_value=None
        ), patch.object(source_extractor.trafilatura, "extract_metadata", return_value=None):
            resultado = source_extractor.extrair_conteudo_fonte("https://example.org/meta")

        self.assertFalse(resultado["fonte_extraida"])
        self.assertEqual(resultado["erro_extracao"], "conteudo_principal_nao_identificado")


if __name__ == "__main__":
    unittest.main()
