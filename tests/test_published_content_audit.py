import unittest

from scripts.auditar_conteudo_publicado import auditar_texto, marcar_duplicidades


class PublishedContentAuditTests(unittest.TestCase):
    def test_flags_short_article_without_sources_and_image_attribution(self):
        item = auditar_texto("artigo", {
            "id": 19,
            "titulo": "Guia de tecnologia",
            "resumo": "Resumo curto.",
            "conteudo_md": "Texto breve.",
            "imagem_url": "https://images.example.test/cover.jpg",
        })
        self.assertIn("artigo_superficial_menos_de_350_palavras", item["problemas"])
        self.assertIn("artigo_sem_fontes_consultadas_no_conteudo", item["problemas"])
        self.assertIn("imagem_sem_alt", item["problemas"])
        self.assertIn("imagem_sem_origem_registrada", item["problemas"])

    def test_detects_duplicate_titles_and_reused_images(self):
        registros = [
            {"tipo": "artigo", "id": 1, "titulo": "Guia PostgreSQL", "imagem_url": "https://images.example.test/a.jpg", "problemas": []},
            {"tipo": "artigo", "id": 2, "titulo": " guia postgresql ", "imagem_url": "https://images.example.test/a.jpg", "problemas": []},
            {"tipo": "noticia", "id": 3, "titulo": "Notícia diferente", "imagem_url": "https://images.example.test/a.jpg", "problemas": []},
        ]
        resultado = marcar_duplicidades(registros)
        self.assertEqual(len(resultado["titulos_duplicados"]), 1)
        self.assertEqual(len(resultado["imagens_reutilizadas"]), 1)
        self.assertIn("titulo_duplicado", registros[0]["problemas"])
        self.assertIn("imagem_reutilizada", registros[2]["problemas"])

    def test_news_with_source_link_and_context_has_no_source_issue(self):
        item = auditar_texto("noticia", {
            "id": 20,
            "titulo": "Empresa anuncia mudança importante no serviço",
            "resumo": "A mudança afeta clientes e altera a forma de acesso ao serviço.",
            "conteudo_md": (
                "A empresa anunciou uma mudança importante no serviço e explicou "
                "o contexto técnico da decisão. A alteração afeta clientes que "
                "utilizam a plataforma diariamente.\\n\\n"
                "O impacto depende da configuração de cada conta e das medidas "
                "adotadas pela equipe responsável.\\n\\n"
                "## Fontes consultadas\\n\\n"
                "- [Documentação oficial](https://docs.example.test/change)"
            ),
            "url_fonte": "https://news.example.test/story",
        })
        self.assertNotIn("noticia_sem_fonte_registrada", item["problemas"])
        self.assertEqual(item["links_de_fontes"], 1)


if __name__ == "__main__":
    unittest.main()
