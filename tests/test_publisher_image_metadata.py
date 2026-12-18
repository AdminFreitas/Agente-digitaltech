import unittest
from unittest.mock import patch

from agents import publisher


class PublisherImageMetadataTests(unittest.TestCase):
    def test_saves_all_image_license_and_attribution_fields(self):
        article = {
            "slug": "guia-postgresql",
            "titulo": "Guia PostgreSQL",
            "categoria": "Tecnologia",
            "conteudo_markdown": "Conteúdo do artigo.",
            "excerpt": "Resumo suficiente do artigo.",
        }
        image = {
            "imagem_url": "https://images.example.test/postgres.jpg",
            "imagem_autor": "Autora",
            "imagem_link": "https://commons.wikimedia.org/wiki/File:Postgres.jpg",
            "imagem_fonte": "Wikimedia Commons — licença by-sa (https://creativecommons.org/licenses/by-sa/4.0/)",
            "imagem_query": "PostgreSQL database",
            "imagem_alt": "Servidor de banco de dados PostgreSQL",
        }
        with patch.object(publisher, "ArtigoRepository") as repository:
            repository.return_value.buscar_categoria_id.return_value = 3
            repository.return_value.criar.return_value = 99
            result = publisher.salvar_artigo(object(), article, image)

        self.assertEqual(result, 99)
        kwargs = repository.return_value.criar.call_args.kwargs
        self.assertEqual(kwargs["imagem_fonte"], image["imagem_fonte"])
        self.assertEqual(kwargs["imagem_query"], image["imagem_query"])
        self.assertEqual(kwargs["imagem_alt"], image["imagem_alt"])
        self.assertEqual(kwargs["imagem_link"], image["imagem_link"])

    def test_front_matter_records_image_source_license_and_credit(self):
        article = {
            "titulo": "Guia PostgreSQL",
            "slug": "guia-postgresql",
            "categoria": "Tecnologia",
            "excerpt": "Resumo do conteúdo.",
            "conteudo_markdown": "Conteúdo do artigo.",
        }
        image = {
            "imagem_url": "https://images.example.test/postgres.jpg",
            "imagem_autor": "Autora",
            "imagem_link": "https://commons.wikimedia.org/wiki/File:Postgres.jpg",
            "imagem_fonte": "Wikimedia Commons — licença by-sa (https://creativecommons.org/licenses/by-sa/4.0/)",
            "imagem_alt": "Servidor de banco de dados PostgreSQL",
        }
        markdown = publisher._montar_markdown_para_github(article, image)
        self.assertIn("imageAuthor:", markdown)
        self.assertIn("imageSource:", markdown)
        self.assertIn("imageCredit:", markdown)
        self.assertIn("creativecommons.org/licenses/by-sa/4.0/", markdown)
        self.assertIn("Servidor de banco de dados PostgreSQL", markdown)


if __name__ == "__main__":
    unittest.main()
