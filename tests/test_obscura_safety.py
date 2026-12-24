"""Regressões de segurança para o fallback de navegador externo."""
import os
import unittest
from unittest.mock import patch

from services.source_extractor import _extrair_com_obscura


class ObscuraSafetyTests(unittest.TestCase):
    def test_obscura_permanece_desabilitado_por_padrao(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(_extrair_com_obscura("https://example.com"))

    def test_flag_nao_consegue_reativar_obscura(self):
        with patch.dict(os.environ, {"OBSCURA_ENABLED": "true", "OBSCURA_BIN": "/usr/bin/obscura"}):
            self.assertIsNone(_extrair_com_obscura("https://example.com"))


if __name__ == "__main__":
    unittest.main()
