import unittest

from agents.publisher import _montar_markdown_para_github


class VendedorPublicacaoTests(unittest.TestCase):
    def test_artigo_com_oferta_recebe_metadados_de_cta(self):
        markdown = _montar_markdown_para_github({
            "titulo": "Automação com Python",
            "slug": "automacao-python",
            "categoria": "Tecnologia",
            "excerpt": "Resumo",
            "conteudo_markdown": "## Conteúdo\n\nTexto.",
            "oferta_contextual": {
                "oferta_id": "servico_automacao_python",
                "tipo": "servico",
                "titulo_cta": "Automatize sua operação",
                "texto_cta": "Desenvolvemos a automação sob medida.",
                "texto_botao": "Falar no WhatsApp",
                "cta_url": "https://wa.me/5511999990000?text=teste",
                "aviso_afiliado": False,
                "origem_decisao": "fallback_keywords",
            },
        }, None)
        self.assertIn("ctaOfferId: \"servico_automacao_python\"", markdown)
        self.assertIn("ctaUrl: \"https://wa.me/5511999990000?text=teste\"", markdown)

    def test_artigo_sem_oferta_nao_recebe_cta(self):
        markdown = _montar_markdown_para_github({
            "titulo": "Notícia geral", "slug": "noticia-geral", "categoria": "Tecnologia",
            "excerpt": "Resumo", "conteudo_markdown": "Texto.",
        }, None)
        self.assertNotIn("ctaOfferId", markdown)
        self.assertNotIn("ctaUrl", markdown)


if __name__ == "__main__":
    unittest.main()
