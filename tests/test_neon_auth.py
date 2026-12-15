import unittest
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from security.neon_auth import validar_bearer_token


class NeonAuthTests(unittest.TestCase):
    @patch("security.neon_auth.jwt.decode")
    @patch("security.neon_auth._jwks_client")
    def test_valida_bearer_e_normaliza_subject(self, jwks_client, jwt_decode):
        user_id = str(uuid4()).upper()
        jwks_client.return_value.get_signing_key_from_jwt.return_value = SimpleNamespace(key="public-key")
        jwt_decode.return_value = {"sub": user_id, "role": "authenticated", "exp": 2_000_000_000}

        claims = validar_bearer_token("Bearer signed.jwt.token")

        self.assertEqual(claims["sub"], user_id.lower())
        self.assertEqual(claims["role"], "authenticated")
        jwks_client.return_value.get_signing_key_from_jwt.assert_called_once_with("signed.jwt.token")
        self.assertEqual(jwt_decode.call_args.kwargs["algorithms"], ["RS256", "ES256", "EdDSA"])

    def test_rejeita_cabecalho_ausente_ou_malformado(self):
        for value in (None, "", "Basic abc", "Bearer "):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    validar_bearer_token(value)

    @patch("security.neon_auth.jwt.decode")
    @patch("security.neon_auth._jwks_client")
    def test_rejeita_role_diferente_de_authenticated(self, jwks_client, jwt_decode):
        jwks_client.return_value.get_signing_key_from_jwt.return_value = SimpleNamespace(key="public-key")
        jwt_decode.return_value = {"sub": str(uuid4()), "role": "anonymous"}
        with self.assertRaises(ValueError):
            validar_bearer_token("Bearer signed.jwt.token")

    @patch("security.neon_auth.jwt.decode")
    @patch("security.neon_auth._jwks_client")
    def test_rejeita_subject_que_nao_seja_uuid(self, jwks_client, jwt_decode):
        jwks_client.return_value.get_signing_key_from_jwt.return_value = SimpleNamespace(key="public-key")
        jwt_decode.return_value = {"sub": "not-a-uuid", "role": "authenticated"}
        with self.assertRaises(ValueError):
            validar_bearer_token("Bearer signed.jwt.token")


if __name__ == "__main__":
    unittest.main()
