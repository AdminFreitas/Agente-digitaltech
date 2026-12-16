"""Testes unitários da validação de identidade Neon Auth."""
import os
import unittest
import uuid
from unittest.mock import patch, Mock

from security import neon_auth


class NeonAuthTests(unittest.TestCase):
    def setUp(self):
        neon_auth._jwks_client.cache_clear()

    def tearDown(self):
        neon_auth._jwks_client.cache_clear()

    def test_requires_explicit_issuer_and_audience(self):
        with patch.dict(os.environ, {"NEON_AUTH_JWKS_URL": "https://auth.example/.well-known/jwks.json"}, clear=False):
            os.environ.pop("NEON_AUTH_ISSUER", None)
            os.environ.pop("NEON_AUTH_AUDIENCE", None)
            with self.assertRaisesRegex(RuntimeError, "NEON_AUTH_ISSUER"):
                neon_auth.validar_bearer_token("Bearer token")

    def test_validates_issuer_audience_and_required_claims(self):
        subject = str(uuid.uuid4())
        key = Mock(key="public-key")
        client = Mock()
        client.get_signing_key_from_jwt.return_value = key
        claims = {"sub": subject, "role": "authenticated", "iss": "https://issuer.example", "aud": "digitaltech-api", "exp": 9999999999}
        with patch.dict(os.environ, {
            "NEON_AUTH_JWKS_URL": "https://issuer.example/jwks",
            "NEON_AUTH_ISSUER": "https://issuer.example",
            "NEON_AUTH_AUDIENCE": "digitaltech-api",
        }), patch.object(neon_auth, "_jwks_client", return_value=client), patch.object(neon_auth.jwt, "decode", return_value=claims) as decode:
            result = neon_auth.validar_bearer_token("Bearer signed-token")

        self.assertEqual(result["sub"], subject)
        kwargs = decode.call_args.kwargs
        self.assertEqual(kwargs["issuer"], "https://issuer.example")
        self.assertEqual(kwargs["audience"], "digitaltech-api")
        self.assertTrue(kwargs["options"]["verify_iss"])
        self.assertTrue(kwargs["options"]["verify_aud"])
        self.assertIn("iss", kwargs["options"]["require"])
        self.assertIn("aud", kwargs["options"]["require"])

    def test_rejects_non_authenticated_role(self):
        subject = str(uuid.uuid4())
        client = Mock()
        client.get_signing_key_from_jwt.return_value = Mock(key="public-key")
        claims = {"sub": subject, "role": "anon", "iss": "https://issuer.example", "aud": "digitaltech-api", "exp": 9999999999}
        with patch.dict(os.environ, {
            "NEON_AUTH_JWKS_URL": "https://issuer.example/jwks",
            "NEON_AUTH_ISSUER": "https://issuer.example",
            "NEON_AUTH_AUDIENCE": "digitaltech-api",
        }), patch.object(neon_auth, "_jwks_client", return_value=client), patch.object(neon_auth.jwt, "decode", return_value=claims):
            with self.assertRaisesRegex(ValueError, "Papel JWT"):
                neon_auth.validar_bearer_token("Bearer signed-token")

    def test_rejects_invalid_subject_uuid(self):
        client = Mock()
        client.get_signing_key_from_jwt.return_value = Mock(key="public-key")
        claims = {"sub": "not-a-uuid", "role": "authenticated", "iss": "https://issuer.example", "aud": "digitaltech-api", "exp": 9999999999}
        with patch.dict(os.environ, {
            "NEON_AUTH_JWKS_URL": "https://issuer.example/jwks",
            "NEON_AUTH_ISSUER": "https://issuer.example",
            "NEON_AUTH_AUDIENCE": "digitaltech-api",
        }), patch.object(neon_auth, "_jwks_client", return_value=client), patch.object(neon_auth.jwt, "decode", return_value=claims):
            with self.assertRaisesRegex(ValueError, "Subject JWT"):
                neon_auth.validar_bearer_token("Bearer signed-token")


if __name__ == "__main__":
    unittest.main()
