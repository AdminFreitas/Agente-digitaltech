import os
import unittest
from unittest.mock import patch

from services.source_extractor import _extrair_com_obscura


class ObscuraFallbackTests(unittest.TestCase):
    def test_obscura_permanece_desativado_mesmo_com_flag_de_ambiente(self):
        with patch.dict(os.environ, {"OBSCURA_ENABLED": "true", "OBSCURA_BIN": "/usr/bin/obscura"}):
            self.assertIsNone(_extrair_com_obscura("https://example.com/article"))

    def test_obscura_nao_e_invocado_para_destinos_privados_ou_publicos(self):
        with patch("services.source_extractor.subprocess.run", create=True) as executar:
            self.assertIsNone(_extrair_com_obscura("http://127.0.0.1/private"))
            self.assertIsNone(_extrair_com_obscura("https://example.com/article"))
            executar.assert_not_called()


if __name__ == "__main__":
    unittest.main()
