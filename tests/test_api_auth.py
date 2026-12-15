import os
import unittest
from unittest.mock import patch

from security.api_auth import validar_api_key


class ApiAuthTests(unittest.TestCase):
    @patch.dict(os.environ, {"REQUIRE_API_KEY": "true", "ALLOWED_API_KEYS": "abc,def"}, clear=False)
    def test_chave_valida_e_aceita_invalida_e_rejeitada(self):
        self.assertEqual(validar_api_key("abc")[0], True)
        self.assertEqual(validar_api_key("nope")[1], 401)

    @patch.dict(os.environ, {"REQUIRE_API_KEY": "true", "ALLOWED_API_KEYS": ""}, clear=False)
    def test_configuracao_sem_chaves_nao_libera_acesso(self):
        self.assertEqual(validar_api_key("abc")[1], 503)


if __name__ == "__main__":
    unittest.main()
