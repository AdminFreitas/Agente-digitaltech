import unittest
from unittest.mock import patch

from services import source_extractor


class SourceExtractorTests(unittest.TestCase):
    def test_blocks_localhost_without_network_access(self):
        with self.assertRaises(source_extractor.SourceExtractionError):
            source_extractor._validar_url_publica("http://127.0.0.1/secret")

    def test_blocks_non_http_schemes(self):
        with self.assertRaises(source_extractor.SourceExtractionError):
            source_extractor._validar_url_publica("file:///etc/passwd")

    def test_blocks_private_dns_results(self):
        records = [(None, None, None, None, ("10.0.0.5", 0))]
        with patch.object(source_extractor.socket, "getaddrinfo", return_value=records):
            with self.assertRaises(source_extractor.SourceExtractionError):
                source_extractor._validar_url_publica("https://private.example.com/article")

    def test_extracts_text_and_metadata_with_content_limit(self):
        class Metadata:
            title = "Título da notícia"
            author = "Redação"
            date = "2026-12-04"
            sitename = "Exemplo"
            url = "https://example.com/noticia"

        texto_longo = "conteúdo " * 1500
        with patch.object(
            source_extractor, "_baixar_html_seguro",
            return_value=("<html>corpo</html>", "https://example.com/noticia"),
        ), patch.object(source_extractor.trafilatura, "extract", return_value=texto_longo), patch.object(
            source_extractor.trafilatura, "extract_metadata", return_value=Metadata()
        ):
            result = source_extractor.extrair_conteudo_fonte(
                "https://example.com/noticia", max_chars=500
            )

        self.assertTrue(result["fonte_extraida"])
        self.assertEqual(len(result["conteudo_fonte"]), 500)
        self.assertTrue(result["conteudo_fonte_truncado"])
        self.assertEqual(result["titulo_fonte"], "Título da notícia")
        self.assertEqual(result["autor_fonte"], "Redação")

    def test_returns_safe_failure_when_page_has_no_main_text(self):
        with patch.object(
            source_extractor, "_baixar_html_seguro",
            return_value=("<html></html>", "https://example.com/empty"),
        ), patch.object(source_extractor.trafilatura, "extract", return_value=None), patch.object(
            source_extractor.trafilatura, "extract_metadata", return_value=None
        ):
            result = source_extractor.extrair_conteudo_fonte("https://example.com/empty")

        self.assertFalse(result["fonte_extraida"])
        self.assertEqual(result["erro_extracao"], "conteudo_principal_nao_identificado")


if __name__ == "__main__":
    unittest.main()
