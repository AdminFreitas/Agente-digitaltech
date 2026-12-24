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

    def test_payload_requires_title_url_and_image(self):
        with patch.object(publisher, "LINKEDIN_PERSON_URN", "urn:li:person:123"):
            with self.assertRaises(ValueError):
                publisher.montar_payload_post("", "https://example.com", "", image_urn="urn:li:image:1")
            with self.assertRaises(ValueError):
                publisher.montar_payload_post("Título", "", "", image_urn="urn:li:image:1")
            with self.assertRaisesRegex(ValueError, "Imagem obrigatória"):
                publisher.montar_payload_post(
                    "Título", "https://example.com", "Resumo", image_urn=None
                )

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


    def test_payload_includes_editorial_markdown_as_plain_text(self):
        with patch.object(publisher, "LINKEDIN_PERSON_URN", "urn:li:person:123"):
            payload = publisher.montar_payload_post(
                titulo="Pipeline CI/CD com Docker imutável e Notary v2",
                url="https://digitaltech.digital/artigos/exemplo",
                resumo="Resumo editorial.",
                image_urn="urn:li:image:456",
                conteudo_md=(
                    "## Imagens imutáveis\n\n"
                    "Imagens Docker imutáveis garantem reprodutibilidade.\n\n"
                    "A assinatura com **Notary v2** permite verificar artefatos."
                ),
            )

        self.assertIn("Imagens imutáveis", payload["commentary"])
        self.assertIn("Imagens Docker imutáveis garantem reprodutibilidade.", payload["commentary"])
        self.assertIn("Notary v2", payload["commentary"])
        self.assertNotIn("##", payload["commentary"])
        self.assertIn("Leia o artigo completo:", payload["commentary"])

    def test_payload_respects_linkedin_commentary_limit_and_preserves_link(self):
        url = "https://digitaltech.digital/artigos/exemplo"
        with patch.object(publisher, "LINKEDIN_PERSON_URN", "urn:li:person:123"):
            payload = publisher.montar_payload_post(
                titulo="Título",
                url=url,
                resumo="Resumo",
                image_urn="urn:li:image:456",
                conteudo_md="Conteúdo editorial. " * 500,
            )

        self.assertLessEqual(len(payload["commentary"]), publisher.MAX_COMMENTARY_CHARS)
        self.assertIn(url, payload["commentary"])


    def test_payload_blocks_text_only_publication(self):
        with patch.object(publisher, "LINKEDIN_PERSON_URN", "urn:li:person:123"):
            with self.assertRaisesRegex(ValueError, "Imagem obrigatória"):
                publisher.montar_payload_post(
                    titulo="Artigo sem imagem",
                    url="https://digitaltech.digital/artigos/sem-imagem",
                    resumo="Resumo editorial.",
                    image_urn=None,
                )

    def test_publish_without_image_is_blocked_before_upload_or_post(self):
        with patch.object(publisher, "LINKEDIN_PERSON_URN", "urn:li:person:123"), \
             patch.object(publisher, "_fazer_upload_imagem") as upload, \
             patch.object(publisher.requests, "post") as post:
            with self.assertRaisesRegex(ValueError, "Imagem obrigatória"):
                publisher.publicar_post(
                    titulo="Artigo sem imagem",
                    url="https://digitaltech.digital/artigos/sem-imagem",
                    resumo="Resumo editorial.",
                    imagem_url=None,
                )

        upload.assert_not_called()
        post.assert_not_called()



    def test_publish_rejects_blank_image_urn_instead_of_downgrading_to_text(self):
        with patch.object(publisher, "LINKEDIN_PERSON_URN", "urn:li:person:123"), \
             patch.object(publisher, "_fazer_upload_imagem", return_value="   "), \
             patch.object(publisher.requests, "post") as post:
            with self.assertRaisesRegex(RuntimeError, "Upload não retornou Image URN válido"):
                publisher.publicar_post(
                    titulo="Título",
                    url="https://digitaltech.digital/artigos/exemplo",
                    resumo="Resumo",
                    imagem_url="https://cdn.example.com/capa.png",
                )

        post.assert_not_called()

    def test_image_upload_confirms_binary_put_before_returning_image_urn(self):
        class FakeDownload:
            status_code = 200
            headers = {"Content-Type": "image/png"}
            content = b"png-bytes"

            @staticmethod
            def raise_for_status():
                return None

        class FakeInitialize:
            status_code = 200
            text = ""

            @staticmethod
            def json():
                return {"value": {
                    "uploadUrl": "https://upload.example.com/image",
                    "image": "urn:li:image:confirmed",
                }}

        class FakeUpload:
            status_code = 201
            text = ""

        with (
            patch.object(publisher, "LINKEDIN_PERSON_URN", "urn:li:person:123"),
            patch.object(publisher, "_headers", return_value={"Authorization": "Bearer test"}),
            patch.object(publisher, "_preparar_imagem", return_value=(b"png-bytes", "image/png")),
            patch.object(publisher.requests, "get", return_value=FakeDownload()),
            patch.object(publisher.requests, "post", return_value=FakeInitialize()),
            patch.object(publisher.requests, "put", return_value=FakeUpload()) as put,
        ):
            image_urn = publisher._fazer_upload_imagem("https://digitaltech.digital/images/covers/artigo.png")

        self.assertEqual(image_urn, "urn:li:image:confirmed")
        put.assert_called_once()
        self.assertEqual(put.call_args.kwargs["data"], b"png-bytes")
        self.assertEqual(put.call_args.kwargs["headers"]["Content-Type"], "image/png")

    def test_failed_binary_upload_does_not_allow_post_creation(self):
        with (
            patch.object(publisher, "LINKEDIN_PERSON_URN", "urn:li:person:123"),
            patch.object(publisher, "_fazer_upload_imagem", side_effect=RuntimeError("upload falhou")),
            patch.object(publisher.requests, "post") as post,
        ):
            with self.assertRaisesRegex(RuntimeError, "upload falhou"):
                publisher.publicar_post(
                    titulo="Título",
                    url="https://digitaltech.digital/artigos/exemplo",
                    resumo="Resumo",
                    imagem_url="https://digitaltech.digital/images/covers/artigo.jpg",
                )

        post.assert_not_called()

    def test_image_upload_rejects_blank_urn_before_sending_image_bytes(self):
        class FakeDownload:
            status_code = 200
            headers = {"Content-Type": "image/png"}
            content = b"image-bytes"

            @staticmethod
            def raise_for_status():
                return None

        class FakeInitialize:
            status_code = 200
            text = ""

            @staticmethod
            def json():
                return {"value": {"uploadUrl": "https://upload.example.com", "image": ""}}

        with patch.object(publisher, "LINKEDIN_PERSON_URN", "urn:li:person:123"), \
             patch.object(publisher, "_headers", return_value={"Authorization": "Bearer test"}), \
             patch.object(publisher, "_preparar_imagem", return_value=(b"image-bytes", "image/png")), \
             patch.object(publisher.requests, "get", return_value=FakeDownload()), \
             patch.object(publisher.requests, "post", return_value=FakeInitialize()), \
             patch.object(publisher.requests, "put") as put:
            with self.assertRaisesRegex(RuntimeError, "não retornou um Image URN válido"):
                publisher._fazer_upload_imagem("https://cdn.example.com/capa.png")

        put.assert_not_called()


if __name__ == "__main__":
    unittest.main()
