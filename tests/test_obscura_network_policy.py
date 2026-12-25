import socket
import unittest
from unittest.mock import patch

from services.source_extractor import SourceExtractionError, _validar_url_publica, _extrair_com_obscura


class ObscuraNetworkPolicyTests(unittest.TestCase):
    def test_blocks_loopback_and_private_addresses(self):
        for url in ("http://127.0.0.1", "http://10.0.0.8", "http://[::1]"):
            with self.subTest(url=url), self.assertRaises(SourceExtractionError):
                _validar_url_publica(url)

    def test_blocks_nonstandard_ports(self):
        with self.assertRaises(SourceExtractionError):
            _validar_url_publica("https://example.com:8443")

    def test_rejects_dns_answer_mixing_public_and_private_ips(self):
        records = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.10", 443)),
        ]
        with patch("services.source_extractor.socket.getaddrinfo", return_value=records):
            with self.assertRaises(SourceExtractionError):
                _validar_url_publica("https://example.com")

    def test_obscura_stays_disabled_even_when_environment_requests_enablement(self):
        with patch.dict("os.environ", {"OBSCURA_ENABLED": "true", "OBSCURA_BIN": "/usr/bin/obscura"}):
            self.assertIsNone(_extrair_com_obscura("https://example.com"))


if __name__ == "__main__":
    unittest.main()
