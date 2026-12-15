import unittest
from unittest.mock import Mock, patch

from social.radar_content import adaptar_atualizacao
from social.radar_publishers import publicar_facebook, publicar_instagram


class RadarSocialTests(unittest.TestCase):
    def setUp(self):
        self.update = {
            "title": "Novas ferramentas abertas",
            "resumo": "O sinal foi observado em fontes técnicas independentes.",
            "descricao": "Descrição preservada.",
            "classificacao": "tendencia identificada",
            "topic": "developer tools",
            "url": "https://digitaltech.digital/radar-tech",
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
        self.assertIn(self.update["url"], instagram["texto"])
        self.assertIn(self.update["url"], facebook["url"])

    @patch("social.instagram.config.INSTAGRAM_ACCESS_TOKEN", "token")
    @patch("social.instagram.config.INSTAGRAM_BUSINESS_ACCOUNT_ID", "123")
    def test_instagram_exige_container_finalizado_antes_de_publicar(self):
        fake = Mock()
        fake.post.side_effect = [
            Mock(status_code=200, json=lambda: {"id": "container-1"}),
            Mock(status_code=200, json=lambda: {"id": "media-1"}),
        ]
        fake.get.return_value = Mock(status_code=200, json=lambda: {"status_code": "FINISHED"})
        resultado = publicar_instagram(self.update, requests_module=fake)
        self.assertEqual(resultado["external_id"], "media-1")
        self.assertEqual(fake.post.call_count, 2)

    @patch("social.facebook.config.FACEBOOK_ACCESS_TOKEN", "token")
    @patch("social.facebook.config.FACEBOOK_PAGE_ID", "page-1")
    def test_facebook_publica_link_na_pagina(self):
        fake = Mock()
        fake.post.return_value = Mock(status_code=200, json=lambda: {"id": "page-1_99"})
        resultado = publicar_facebook(self.update, requests_module=fake)
        self.assertEqual(resultado["external_id"], "page-1_99")
        request = fake.post.call_args.kwargs
        self.assertEqual(request["data"]["link"], self.update["url"])


if __name__ == "__main__":
    unittest.main()
