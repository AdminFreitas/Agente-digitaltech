import os
import unittest
from unittest.mock import patch

from types import SimpleNamespace
from uuid import UUID

from fastapi import HTTPException
from app import _validar_chave_webhook_lead, SiteLeadWebhookInput, receber_lead_site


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


class FakeResult:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value

    def scalar_one(self):
        return self.value


class FakeSession:
    def __init__(self, results):
        self.results = list(results)
        self.calls = []
        self.committed = False
        self.rolled_back = False

    def execute(self, statement, params):
        self.calls.append((str(statement), params))
        return FakeResult(self.results.pop(0))

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True


class LeadWebhookPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.payload = SiteLeadWebhookInput(
            nome="Pessoa Teste",
            email="teste@example.invalid",
            telefone="21999999999",
            assunto="Contato",
            origem="site_servicos",
            mensagem="Mensagem de teste.",
            consentimento_contato=True,
            idempotency_key=UUID("f36a6e90-3e6f-4b18-ae5b-8b7a3e47b71d"),
        )
        self.request = SimpleNamespace(state=SimpleNamespace(lead_webhook_authenticated=True))

    def test_persists_lead_and_commits(self):
        db = FakeSession([42])
        result = receber_lead_site(self.payload, self.request, db)
        self.assertEqual(result, {"ok": True, "id": 42, "duplicado": False})
        self.assertTrue(db.committed)
        self.assertIn("ON CONFLICT (idempotency_key)", db.calls[0][0])
        self.assertEqual(db.calls[0][1]["email"], "teste@example.invalid")
        self.assertEqual(db.calls[0][1]["telefone"], "21999999999")
        self.assertEqual(db.calls[0][1]["origem"], "site_servicos")

    def test_returns_existing_record_for_repeated_idempotency_key(self):
        db = FakeSession([None, 42])
        result = receber_lead_site(self.payload, self.request, db)
        self.assertEqual(result, {"ok": True, "id": 42, "duplicado": True})
        self.assertTrue(db.committed)
        self.assertEqual(len(db.calls), 2)

    def test_rejects_without_contact_consent(self):
        payload = self.payload.model_copy(update={"consentimento_contato": False})
        db = FakeSession([])
        with self.assertRaises(HTTPException) as raised:
            receber_lead_site(payload, self.request, db)
        self.assertEqual(raised.exception.status_code, 422)
        self.assertEqual(db.calls, [])


if __name__ == "__main__":
    unittest.main()
