import unittest
from unittest.mock import patch

from radar.images import RadarImageError
from services import imagem_service


class EditorialImageRightsTests(unittest.TestCase):
    def test_cover_image_preserves_license_author_credit_and_alt(self):
        image = {
            "produto": "PostgreSQL",
            "imagem_url": "https://images.example.test/postgres.jpg",
            "imagem_alt": "Servidor de banco de dados PostgreSQL",
            "imagem_fonte": "Wikimedia Commons",
            "imagem_autor": "Autora identificada",
            "imagem_credito_url": "https://commons.wikimedia.org/wiki/File:PostgreSQL.jpg",
            "imagem_licenca": "by-sa",
            "imagem_licenca_url": "https://creativecommons.org/licenses/by-sa/4.0/",
        }
        with patch("radar.images.buscar_imagem_item", return_value=image) as search:
            result = imagem_service.buscar_imagem_capa(
                titulo="Como configurar PostgreSQL para aplicações",
                tema="PostgreSQL database configuration",
                categoria="Banco de dados",
            )

        search.assert_called_once()
        self.assertEqual(result["imagem_url"], image["imagem_url"])
        self.assertEqual(result["imagem_autor"], "Autora identificada")
        self.assertEqual(result["imagem_link"], image["imagem_credito_url"])
        self.assertIn("by-sa", result["imagem_fonte"])
        self.assertIn(image["imagem_licenca_url"], result["imagem_fonte"])
        self.assertEqual(result["imagem_alt"], image["imagem_alt"])

    def test_missing_specific_licensed_image_returns_none_without_generic_fallback(self):
        with (
            patch("radar.images.buscar_imagem_item", side_effect=RadarImageError("sem correspondência")),
            patch.object(imagem_service, "_buscar_no_unsplash") as unsplash,
            patch.object(imagem_service, "_buscar_no_pexels") as pexels,
            patch.object(imagem_service, "_buscar_no_pixabay") as pixabay,
        ):
            result = imagem_service.buscar_imagem_capa(
                titulo="PostgreSQL índices parciais e consultas",
                tema="PostgreSQL partial indexes",
                categoria="Banco de dados",
            )

        self.assertIsNone(result)
        unsplash.assert_not_called()
        pexels.assert_not_called()
        pixabay.assert_not_called()

    def test_news_does_not_reuse_source_og_image_without_license(self):
        with (
            patch.object(imagem_service, "_extrair_imagem_do_rss") as extract,
            patch.object(imagem_service, "buscar_imagem_capa", return_value=None) as search,
        ):
            result = imagem_service.buscar_imagem_noticia(
                titulo="Atualização de segurança do sistema",
                url_fonte="https://news.example.test/story",
            )

        extract.assert_not_called()
        search.assert_called_once()
        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()
