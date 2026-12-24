import os
import unittest
from unittest.mock import patch

from app import _validar_chave_webhook_lead


class LeadWebhookAuthTests(unittest.TestCase):
    def test_fails_closed_when_secret_is_missing(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(_validar_chave_webhook_lead("any-value"))

    def test_rejects_missing_or_wrong_key(self):
        with patch.dict(os.environ, {"LEADS_WEBHOOK_API_KEY": "secret-value"}):
            self.assertFalse(_validar_chave_webhook_lead(None))
            self.assertFalse(_validar_chave_webhook_lead("wrong-value"))

    def test_accepts_exact_machine_key(self):
        with patch.dict(os.environ, {"LEADS_WEBHOOK_API_KEY": "secret-value"}):
            self.assertTrue(_validar_chave_webhook_lead("secret-value"))


if __name__ == "__main__":
    unittest.main()
