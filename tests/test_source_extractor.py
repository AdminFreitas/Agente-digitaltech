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


    def test_http_download_uses_validated_ip_and_original_tls_hostname(self):
        from unittest.mock import Mock

        records = [
            (source_extractor.socket.AF_INET, source_extractor.socket.SOCK_STREAM, source_extractor.socket.IPPROTO_TCP, "", ("93.184.216.34", 443))
        ]
        raw_socket = Mock()
        tls_socket = Mock()
        context = Mock()
        context.wrap_socket.return_value = tls_socket

        response = Mock()
        response.status = 200
        response.getheader.side_effect = lambda name, default=None: {
            "Content-Type": "text/html; charset=utf-8",
            "Content-Length": "4",
        }.get(name, default)
        response.headers.get_content_charset.return_value = "utf-8"
        response.read.side_effect = [b"html", b""]

        connection = Mock()
        connection.getresponse.return_value = response

        with patch.object(source_extractor.socket, "getaddrinfo", return_value=records) as resolver, \
             patch.object(source_extractor.socket, "create_connection", return_value=raw_socket) as connector, \
             patch.object(source_extractor.ssl, "create_default_context", return_value=context), \
             patch.object(source_extractor.http.client, "HTTPSConnection", return_value=connection) as https:
            html, final_url = source_extractor._baixar_html_seguro("https://example.com/article")

        self.assertEqual(html, "html")
        self.assertEqual(final_url, "https://example.com/article")
        resolver.assert_called_once_with("example.com", 443, type=source_extractor.socket.SOCK_STREAM)
        connector.assert_called_once_with(("93.184.216.34", 443), timeout=source_extractor.TIMEOUT_SECONDS)
        context.wrap_socket.assert_called_once_with(raw_socket, server_hostname="example.com")
        self.assertEqual(https.call_args.kwargs["host"], "example.com")
        self.assertIs(connection.sock, tls_socket)
        connection.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
