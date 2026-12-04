import unittest
from unittest.mock import patch

from social.linkedin import publisher
from social.linkedin import config


class LinkedInPublisherTests(unittest.TestCase):
    def test_payload_uses_native_image_and_places_article_url_in_commentary(self):
        with patch.object(publisher, "LINKEDIN_PERSON_URN", "urn:li:person:123"):
            payload = publisher.montar_payload_post(
                titulo="Título do artigo",
                url="https://digitaltech.digital/artigos/exemplo",
                resumo="Resumo útil do conteúdo.",
                image_urn="urn:li:image:456",
                image_alt_text="Ilustração sobre tecnologia",
            )

        self.assertEqual(
            payload["content"],
            {
                "media": {
                    "id": "urn:li:image:456",
                    "altText": "Ilustração sobre tecnologia",
                }
            },
        )
        self.assertNotIn("article", payload["content"])
        self.assertIn("Título do artigo", payload["commentary"])
        self.assertIn("Resumo útil do conteúdo.", payload["commentary"])
        self.assertIn(
            "https://digitaltech.digital/artigos/exemplo",
            payload["commentary"],
        )

    def test_payload_requires_title_url_and_image_urn(self):
        with patch.object(publisher, "LINKEDIN_PERSON_URN", "urn:li:person:123"):
            with self.assertRaises(ValueError):
                publisher.montar_payload_post("", "https://example.com", "", "urn:li:image:1")
            with self.assertRaises(ValueError):
                publisher.montar_payload_post("Título", "", "", "urn:li:image:1")
            with self.assertRaises(ValueError):
                publisher.montar_payload_post("Título", "https://example.com", "", "")

    def test_publish_sends_image_post_and_returns_external_id(self):
        class FakeResponse:
            status_code = 201
            headers = {"x-restli-id": "urn:li:share:789"}
            text = ""

            @staticmethod
            def json():
                return {}

        with patch.object(publisher, "LINKEDIN_PERSON_URN", "urn:li:person:123"), \
             patch.object(publisher, "_fazer_upload_imagem", return_value="urn:li:image:456"), \
             patch.object(publisher, "_headers", return_value={"LinkedIn-Version": "202611"}), \
             patch.object(publisher.requests, "post", return_value=FakeResponse()) as post:
            resultado = publisher.publicar_post(
                titulo="Título",
                url="https://digitaltech.digital/artigos/exemplo",
                resumo="Resumo",
                imagem_url="https://cdn.example.com/capa.png",
            )

        self.assertTrue(resultado["ok"])
        self.assertEqual(resultado["post_id"], "urn:li:share:789")
        payload = post.call_args.kwargs["json"]
        self.assertIn("media", payload["content"])
        self.assertNotIn("article", payload["content"])
        self.assertIn("https://digitaltech.digital/artigos/exemplo", payload["commentary"])
        self.assertEqual(post.call_args.kwargs["headers"]["LinkedIn-Version"], "202611")

    def test_publish_without_external_id_is_not_reported_as_success(self):
        class FakeResponse:
            status_code = 201
            headers = {}
            text = ""

            @staticmethod
            def json():
                return {}

        with patch.object(publisher, "LINKEDIN_PERSON_URN", "urn:li:person:123"), \
             patch.object(publisher, "_fazer_upload_imagem", return_value="urn:li:image:456"), \
             patch.object(publisher, "_headers", return_value={}), \
             patch.object(publisher.requests, "post", return_value=FakeResponse()):
            with self.assertRaisesRegex(RuntimeError, "Resultado indeterminado"):
                publisher.publicar_post(
                    titulo="Título",
                    url="https://digitaltech.digital/artigos/exemplo",
                    imagem_url="https://cdn.example.com/capa.png",
                )

    def test_oauth_client_credentials_are_not_required_when_access_token_exists(self):
        with patch.object(config, "LINKEDIN_ACCESS_TOKEN", "token"), \
             patch.object(config, "LINKEDIN_PERSON_URN", "urn:li:person:123"), \
             patch.object(config, "LINKEDIN_CLIENT_ID", ""), \
             patch.object(config, "LINKEDIN_CLIENT_SECRET", ""):
            resultado = config.validar_configuracao()

        self.assertTrue(resultado["ok"])
        self.assertEqual(resultado["erros"], [])


if __name__ == "__main__":
    unittest.main()
