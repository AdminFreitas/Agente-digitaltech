"""Testes da validação de identidade Neon Auth Managed Better Auth."""
import os
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch, Mock

from security import neon_auth


class NeonAuthTests(unittest.TestCase):
    def setUp(self):
        neon_auth._jwks_client.cache_clear()

    def tearDown(self):
        neon_auth._jwks_client.cache_clear()

    def test_frontend_uses_supported_neon_session_token_api(self):
        script_path = Path(__file__).resolve().parents[1] / "static" / "index_integration.js"
        script = script_path.read_text(encoding="utf-8")
        self.assertIn("result?.data?.session?.token", script)
        self.assertIn("credentials: 'include'", script)
        self.assertNotIn("getJWTToken", script)

    def test_requires_auth_base_url(self):
        with patch.dict(os.environ, {"NEON_AUTH_JWKS_URL": "https://auth.example/neondb/auth/.well-known/jwks.json"}, clear=False):
            os.environ.pop("NEON_AUTH_BASE_URL", None)
            with self.assertRaisesRegex(RuntimeError, "NEON_AUTH_BASE_URL"):
                neon_auth.validar_bearer_token("Bearer token")

    def test_uses_neon_auth_origin_for_issuer_and_audience(self):
        subject = str(uuid.uuid4())
        key = Mock(key="public-key")
        client = Mock()
        client.get_signing_key_from_jwt.return_value = key
        claims = {
            "sub": subject,
            "role": "authenticated",
            "iss": "https://ep-example.neonauth.sa-east-1.aws.neon.tech",
            "aud": "https://ep-example.neonauth.sa-east-1.aws.neon.tech",
            "exp": 9999999999,
        }
        with patch.dict(os.environ, {
            "NEON_AUTH_BASE_URL": "https://ep-example.neonauth.sa-east-1.aws.neon.tech/neondb/auth",
            "NEON_AUTH_JWKS_URL": "https://ep-example.neonauth.sa-east-1.aws.neon.tech/neondb/auth/.well-known/jwks.json",
        }), patch.object(neon_auth, "_jwks_client", return_value=client), patch.object(neon_auth.jwt, "decode", return_value=claims) as decode:
            result = neon_auth.validar_bearer_token("Bearer signed-token")

        self.assertEqual(result["sub"], subject)
        kwargs = decode.call_args.kwargs
        self.assertEqual(kwargs["issuer"], "https://ep-example.neonauth.sa-east-1.aws.neon.tech")
        self.assertEqual(kwargs["audience"], "https://ep-example.neonauth.sa-east-1.aws.neon.tech")
        self.assertEqual(kwargs["algorithms"], ["EdDSA"])
        self.assertTrue(kwargs["options"]["verify_iss"])
        self.assertTrue(kwargs["options"]["verify_aud"])
        self.assertIn("iss", kwargs["options"]["require"])
        self.assertIn("aud", kwargs["options"]["require"])
        self.assertIn("role", kwargs["options"]["require"])

    def test_rejects_non_https_auth_base_url(self):
        with patch.dict(os.environ, {
            "NEON_AUTH_BASE_URL": "http://ep-example.neonauth.sa-east-1.aws.neon.tech/neondb/auth",
            "NEON_AUTH_JWKS_URL": "https://ep-example.neonauth.sa-east-1.aws.neon.tech/neondb/auth/.well-known/jwks.json",
        }):
            with self.assertRaisesRegex(RuntimeError, "HTTPS"):
                neon_auth.validar_bearer_token("Bearer signed-token")

    def test_rejects_non_neon_issuer_override(self):
        with patch.dict(os.environ, {
            "NEON_AUTH_BASE_URL": "https://ep-example.neonauth.sa-east-1.aws.neon.tech/neondb/auth",
            "NEON_AUTH_JWKS_URL": "https://ep-example.neonauth.sa-east-1.aws.neon.tech/neondb/auth/.well-known/jwks.json",
            "NEON_AUTH_ISSUER": "https://ep-example.neonauth.sa-east-1.aws.neon.tech/neondb/auth",
        }):
            with self.assertRaisesRegex(RuntimeError, "NEON_AUTH_ISSUER"):
                neon_auth.validar_bearer_token("Bearer signed-token")

    def test_rejects_non_authenticated_role(self):
        subject = str(uuid.uuid4())
        client = Mock()
        client.get_signing_key_from_jwt.return_value = Mock(key="public-key")
        claims = {
            "sub": subject,
            "role": "anonymous",
            "iss": "https://ep-example.neonauth.sa-east-1.aws.neon.tech",
            "aud": "https://ep-example.neonauth.sa-east-1.aws.neon.tech",
            "exp": 9999999999,
        }
        with patch.dict(os.environ, {
            "NEON_AUTH_BASE_URL": "https://ep-example.neonauth.sa-east-1.aws.neon.tech/neondb/auth",
            "NEON_AUTH_JWKS_URL": "https://ep-example.neonauth.sa-east-1.aws.neon.tech/neondb/auth/.well-known/jwks.json",
        }), patch.object(neon_auth, "_jwks_client", return_value=client), patch.object(neon_auth.jwt, "decode", return_value=claims):
            with self.assertRaisesRegex(ValueError, "Papel JWT"):
                neon_auth.validar_bearer_token("Bearer signed-token")

    def test_rejects_invalid_subject_uuid(self):
        client = Mock()
        client.get_signing_key_from_jwt.return_value = Mock(key="public-key")
        claims = {
            "sub": "not-a-uuid",
            "role": "authenticated",
            "iss": "https://ep-example.neonauth.sa-east-1.aws.neon.tech",
            "aud": "https://ep-example.neonauth.sa-east-1.aws.neon.tech",
            "exp": 9999999999,
        }
        with patch.dict(os.environ, {
            "NEON_AUTH_BASE_URL": "https://ep-example.neonauth.sa-east-1.aws.neon.tech/neondb/auth",
            "NEON_AUTH_JWKS_URL": "https://ep-example.neonauth.sa-east-1.aws.neon.tech/neondb/auth/.well-known/jwks.json",
        }), patch.object(neon_auth, "_jwks_client", return_value=client), patch.object(neon_auth.jwt, "decode", return_value=claims):
            with self.assertRaisesRegex(ValueError, "Subject JWT"):
                neon_auth.validar_bearer_token("Bearer signed-token")


if __name__ == "__main__":
    unittest.main()
