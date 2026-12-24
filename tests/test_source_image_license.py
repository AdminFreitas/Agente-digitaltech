import unittest
from unittest.mock import patch

from services import source_extractor


class SourceImageLicenseTests(unittest.TestCase):
    def test_extracts_original_image_with_explicit_creative_commons_license(self):
        html = """
        <html><head>
          <meta property="og:image" content="/assets/nestjs.png">
          <meta property="og:image:alt" content="NestJS framework logo">
          <meta property="og:image:width" content="1200">
          <meta property="og:image:height" content="800">
          <meta property="og:image:author" content="NestJS Team">
          <meta property="og:image:license" content="https://creativecommons.org/licenses/by/4.0/">
        </head></html>
        """
        with patch.object(
            source_extractor, "_baixar_html_seguro",
            return_value=(html, "https://docs.nestjs.com/providers"),
        ), patch.object(source_extractor, "_validar_url_publica"):
            resultado = source_extractor.extrair_og_image_segura(
                "https://docs.nestjs.com/providers"
            )

        self.assertEqual(
            resultado["imagem_url"],
            "https://docs.nestjs.com/assets/nestjs.png",
        )
        self.assertEqual(resultado["imagem_licenca"], "by")
        self.assertEqual(
            resultado["imagem_licenca_url"],
            "https://creativecommons.org/licenses/by/4.0/",
        )
        self.assertEqual(resultado["imagem_largura"], "1200")
        self.assertEqual(resultado["imagem_altura"], "800")
        self.assertEqual(resultado["imagem_autor"], "NestJS Team")

    def test_does_not_assume_license_when_original_page_has_no_license_metadata(self):
        html = """
        <html><head>
          <meta property="og:image" content="https://docs.example.org/project.png">
          <meta property="og:image:alt" content="Project logo">
          <meta property="og:image:width" content="1200">
          <meta property="og:image:height" content="800">
        </head></html>
        """
        with patch.object(
            source_extractor, "_baixar_html_seguro",
            return_value=(html, "https://docs.example.org/project"),
        ), patch.object(source_extractor, "_validar_url_publica"):
            resultado = source_extractor.extrair_og_image_segura(
                "https://docs.example.org/project"
            )

        self.assertIsNone(resultado["imagem_licenca"])
        self.assertIsNone(resultado["imagem_licenca_url"])

    def test_rejects_noncommercial_license_as_reusable_original(self):
        html = """
        <html><head>
          <meta property="og:image" content="https://docs.example.org/project.png">
          <meta property="og:image:license" content="https://creativecommons.org/licenses/by-nc/4.0/">
        </head></html>
        """
        with patch.object(
            source_extractor, "_baixar_html_seguro",
            return_value=(html, "https://docs.example.org/project"),
        ), patch.object(source_extractor, "_validar_url_publica"):
            resultado = source_extractor.extrair_og_image_segura(
                "https://docs.example.org/project"
            )

        self.assertIsNone(resultado["imagem_licenca"])
        self.assertIsNone(resultado["imagem_licenca_url"])


    def test_extracts_license_from_matching_jsonld_image_object(self):
        html = """
        <html><head>
          <meta property="og:image" content="https://docs.example.org/assets/project.png">
          <meta property="og:image:alt" content="Project logo">
          <meta property="og:image:width" content="1200">
          <meta property="og:image:height" content="800">
          <script type="application/ld+json">
          {
            "@context": "https://schema.org",
            "@type": "WebPage",
            "image": {
              "@type": "ImageObject",
              "contentUrl": "https://docs.example.org/assets/project.png",
              "license": "https://creativecommons.org/licenses/by-sa/4.0/",
              "author": {"@type": "Organization", "name": "Project Authors"}
            }
          }
          </script>
        </head></html>
        """
        with patch.object(
            source_extractor, "_baixar_html_seguro",
            return_value=(html, "https://docs.example.org/project"),
        ), patch.object(source_extractor, "_validar_url_publica"):
            resultado = source_extractor.extrair_og_image_segura(
                "https://docs.example.org/project"
            )

        self.assertEqual(resultado["imagem_licenca"], "by-sa")
        self.assertEqual(
            resultado["imagem_licenca_url"],
            "https://creativecommons.org/licenses/by-sa/4.0/",
        )
        self.assertEqual(resultado["imagem_autor"], "Project Authors")

    def test_page_level_license_is_not_assumed_to_cover_embedded_image(self):
        html = """
        <html><head>
          <meta property="og:image" content="https://docs.example.org/assets/project.png">
          <link rel="license" href="https://creativecommons.org/licenses/by/4.0/">
        </head></html>
        """
        with patch.object(
            source_extractor, "_baixar_html_seguro",
            return_value=(html, "https://docs.example.org/project"),
        ), patch.object(source_extractor, "_validar_url_publica"):
            resultado = source_extractor.extrair_og_image_segura(
                "https://docs.example.org/project"
            )

        self.assertIsNone(resultado["imagem_licenca"])
        self.assertIsNone(resultado["imagem_licenca_url"])


if __name__ == "__main__":
    unittest.main()
