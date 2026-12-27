import unittest
from unittest.mock import patch

from social.linkedin import publisher


class LinkedInTextAndImagePostTests(unittest.TestCase):
    def setUp(self):
        self.response = type(
            "Response",
            (),
            {
                "status_code": 201,
                "headers": {"x-restli-id": "urn:li:share:123456"},
            },
        )()

    def test_text_only_payload_omits_content_media(self):
        payload = publisher.montar_payload_post(
            titulo="Artigo sem capa",
            url="https://digitaltech.digital/artigos/artigo-sem-capa",
            resumo="Resumo editorial validado.",
        )

        self.assertNotIn("content", payload)
        self.assertIn("Artigo sem capa", payload["commentary"])
        self.assertIn("https://digitaltech.digital/artigos/artigo-sem-capa", payload["commentary"])

    def test_image_payload_contains_native_media(self):
        payload = publisher.montar_payload_post(
            titulo="Artigo com capa",
            url="https://digitaltech.digital/artigos/artigo-com-capa",
            resumo="Resumo editorial validado.",
            image_urn="urn:li:image:abc123",
            image_alt_text="Ilustração técnica",
        )

        self.assertEqual(
            payload["content"]["media"],
            {"id": "urn:li:image:abc123", "altText": "Ilustração técnica"},
        )

    def test_text_only_publish_skips_image_upload_and_confirms_post(self):
        with (
            patch.object(publisher, "LINKEDIN_PERSON_URN", "urn:li:person:123"),
            patch.object(publisher, "LINKEDIN_ACCESS_TOKEN", "token-test"),
            patch.object(publisher, "_headers", return_value={"Authorization": "Bearer token-test"}),
            patch.object(publisher, "_fazer_upload_imagem") as upload,
            patch.object(publisher.requests, "post", return_value=self.response) as post,
        ):
            result = publisher.publicar_post(
                titulo="Publicação textual",
                url="https://digitaltech.digital/artigos/publicacao-textual",
                resumo="Conteúdo editorial validado.",
            )

        upload.assert_not_called()
        payload = post.call_args.kwargs["json"]
        self.assertNotIn("content", payload)
        self.assertIsNone(result["image_urn"])
        self.assertEqual(result["post_id"], "urn:li:share:123456")

    def test_image_publish_keeps_native_media(self):
        with (
            patch.object(publisher, "LINKEDIN_PERSON_URN", "urn:li:person:123"),
            patch.object(publisher, "LINKEDIN_ACCESS_TOKEN", "token-test"),
            patch.object(publisher, "_headers", return_value={"Authorization": "Bearer token-test"}),
            patch.object(publisher, "_fazer_upload_imagem", return_value="urn:li:image:abc123") as upload,
            patch.object(publisher.requests, "post", return_value=self.response) as post,
        ):
            result = publisher.publicar_post(
                titulo="Publicação com imagem",
                url="https://digitaltech.digital/artigos/publicacao-com-imagem",
                resumo="Conteúdo editorial validado.",
                imagem_url="https://images.example/capa.jpg",
                imagem_alt_text="Capa editorial",
            )

        upload.assert_called_once_with("https://images.example/capa.jpg")
        self.assertEqual(post.call_args.kwargs["json"]["content"]["media"]["id"], "urn:li:image:abc123")
        self.assertEqual(result["image_urn"], "urn:li:image:abc123")


if __name__ == "__main__":
    unittest.main()
