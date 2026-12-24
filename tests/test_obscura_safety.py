"""Regressões de segurança para o fallback de navegador externo."""
import os
import unittest
from unittest.mock import patch

from services.source_extractor import _extrair_com_obscura


class ObscuraSafetyTests(unittest.TestCase):
    def test_obscura_permanece_desabilitado_por_padrao(self):
        with patch.dict(os.environ, {}, clear=True), patch(
            "services.source_extractor.shutil.which"
        ) as localizar:
            self.assertIsNone(_extrair_com_obscura("https://example.com"))
            localizar.assert_not_called()

    def test_obscura_nao_e_executado_com_flag_falsa(self):
        with patch.dict(os.environ, {"OBSCURA_ENABLED": "false"}), patch(
            "services.source_extractor.shutil.which"
        ) as localizar:
            self.assertIsNone(_extrair_com_obscura("https://example.com"))
            localizar.assert_not_called()


if __name__ == "__main__":
    unittest.main()
