import unittest
from unittest.mock import Mock, patch

from social.radar_content import adaptar_atualizacao
from social.radar_publishers import (
    ResultadoPublicacaoIndeterminado,
    publicar_facebook,
    publicar_instagram,
)


class RadarSocialTests(unittest.TestCase):
    def setUp(self):
        self.update = {
            "title": "Novas ferramentas abertas",
            "resumo": "O sinal foi observado em fontes técnicas independentes.",
            "descricao": "Descrição preservada.",
            "classificacao": "tendencia_identificada",
            "topic": "developer tools",
            "url": "https://digitaltech.digital/radar-tech/1",
            "imagem_url": "https://cdn.example.test/radar.png",
        }

    def test_adapta_texto_de_forma_diferente_por_rede(self):
        linkedin = adaptar_atualizacao(self.update, "linkedin")
        instagram = adaptar_atualizacao(self.update, "instagram")
        facebook = adaptar_atualizacao(self.update, "facebook")
        self.assertNotEqual(linkedin["texto"], instagram["texto"])
        self.assertNotEqual(linkedin["texto"], facebook["texto"])
        self.assertIn("#RadarTech", instagram["texto"])
        self.assertIn(self.update["url"], linkedin["texto"])
        self.assertEqual(facebook["url"], self.update["url"])

    @patch("social.instagram.config.INSTAGRAM_ACCESS_TOKEN", "token")
    @patch("social.instagram.config.INSTAGRAM_BUSINESS_ACCOUNT_ID", "123")
    def test_instagram_exige_container_finalizado_antes_de_publicar(self):
        fake = Mock()
        fake.post.side_effect = [
            Mock(status_code=200, json=lambda: {"id": "container-1"}),
            Mock(status_code=200, json=lambda: {"id": "media-1"}),
        ]
        fake.get.side_effect = [
            Mock(status_code=200, json=lambda: {"status_code": "FINISHED"}),
            Mock(status_code=200, json=lambda: {"permalink": "https://www.instagram.com/p/shortcode-1/"}),
        ]
        resultado = publicar_instagram(self.update, requests_module=fake)
        self.assertEqual(resultado["external_id"], "media-1")
        self.assertEqual(resultado["external_url"], "https://www.instagram.com/p/shortcode-1/")
        self.assertEqual(fake.post.call_count, 2)

    @patch("social.facebook.config.FACEBOOK_ACCESS_TOKEN", "token")
    @patch("social.facebook.config.FACEBOOK_PAGE_ID", "page-1")
    def test_facebook_publica_link_na_pagina(self):
        fake = Mock()
        fake.post.return_value = Mock(status_code=200, json=lambda: {"id": "page-1_99"})
        resultado = publicar_facebook(self.update, requests_module=fake)
        self.assertEqual(resultado["external_id"], "page-1_99")
        self.assertEqual(resultado["external_url"], "https://www.facebook.com/page-1/posts/99")
        request = fake.post.call_args.kwargs
        self.assertEqual(request["data"]["link"], self.update["url"])


    @patch("social.linkedin.config.LINKEDIN_ACCESS_TOKEN", "token")
    @patch("social.linkedin.config.LINKEDIN_PERSON_URN", "urn:li:person:1")
    @patch("social.linkedin.publisher._fazer_upload_imagem")
    def test_linkedin_bloqueia_publicacao_sem_imagem(self, upload):
        from social.radar_publishers import publicar_linkedin
        update = {**self.update, "imagem_url": ""}
        with self.assertRaisesRegex(ValueError, "sem imagem"):
            publicar_linkedin(update, requests_module=Mock())
        upload.assert_not_called()

    @patch("social.linkedin.config.LINKEDIN_ACCESS_TOKEN", "token")
    @patch("social.linkedin.config.LINKEDIN_PERSON_URN", "urn:li:person:1")
    @patch("social.linkedin.publisher._fazer_upload_imagem", return_value="urn:li:image:123")
    def test_linkedin_retorna_external_url(self, upload):
        from social.radar_publishers import publicar_linkedin
        fake = Mock()
        fake.post.return_value = Mock(status_code=201, headers={"x-restli-id": "urn:li:share:42"})
        resultado = publicar_linkedin(self.update, requests_module=fake)
        self.assertEqual(resultado["external_url"], "https://www.linkedin.com/feed/update/urn:li:share:42")
        self.assertEqual(resultado["image_urn"], "urn:li:image:123")
        upload.assert_called_once_with(self.update["imagem_url"])
        self.assertEqual(fake.post.call_args.kwargs["json"]["content"]["media"]["id"], "urn:li:image:123")

    @patch("social.linkedin.config.LINKEDIN_ACCESS_TOKEN", "token")
    @patch("social.linkedin.config.LINKEDIN_PERSON_URN", "urn:li:person:1")
    @patch("social.linkedin.publisher._fazer_upload_imagem", return_value="urn:li:image:123")
    def test_timeout_de_publicacao_e_indeterminado(self, upload):
        import requests
        from social.radar_publishers import publicar_linkedin
        fake = Mock()
        fake.post.side_effect = requests.Timeout("timeout")
        with self.assertRaises(ResultadoPublicacaoIndeterminado):
            publicar_linkedin(self.update, requests_module=fake)


if __name__ == "__main__":
    unittest.main()
