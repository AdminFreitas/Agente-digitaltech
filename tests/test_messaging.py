import base64
import unittest

from messaging.router import _email_html, EmailCampaignInput


class MessagingTests(unittest.TestCase):
    def test_email_image_positions_generate_inline_cids(self):
        image = {
            "filename": "logo.png",
            "mime_type": "image/png",
            "content_base64": base64.b64encode(b"fake-image").decode(),
            "position": "before",
        }
        html, prepared = _email_html("Olá\nTudo bem?", [image])
        self.assertIn("cid:crm-image-0@digitaltech", html)
        self.assertTrue(html.index("cid:crm-image-0@digitaltech") < html.index("Olá"))
        self.assertEqual(len(prepared), 1)

    def test_email_campaign_requires_consent_flag(self):
        with self.assertRaises(Exception):
            EmailCampaignInput(subject="Aviso", body="Mensagem", recipients=["a@example.com"])

    def test_email_campaign_accepts_confirmed_consent(self):
        payload = EmailCampaignInput(
            subject="Aviso",
            body="Mensagem",
            recipients=["a@example.com"],
            consent_confirmed=True,
        )
        self.assertTrue(payload.consent_confirmed)


if __name__ == "__main__":
    unittest.main()
