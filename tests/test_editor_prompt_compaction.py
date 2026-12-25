import unittest

from agents import editor


class EditorPromptCompactionTests(unittest.TestCase):
    def setUp(self):
        self.conteudo_longo = (
            "O firewall de aplicação bloqueia requisições maliciosas e registra eventos de segurança. "
            + ("Detalhe operacional sem relação com o tema. " * 80)
            + "TAIL_SENTINEL_NAO_DEVE_ENTRAR_NO_PROMPT"
        )
        self.evidencia = {
            "fonte_extraida": True,
            "titulo_fonte": "Documentação técnica do firewall",
            "url": "https://docs.example.com/firewall",
            "conteudo_fonte": self.conteudo_longo,
            "source_role": "primary",
            "evidence_kind": "documentacao_tecnica",
            "imagem_diagnosticos_alternativas": [
                {"motivo": "SEGREDO_DIAGNOSTICO_NAO_DEVE_ENTRAR_NO_PROMPT"}
            ] * 40,
        }

    def test_article_prompt_compacts_source_and_omits_image_audit_metadata(self):
        prompt = editor._montar_prompt_artigo(
            "Firewall de aplicação",
            "Segurança",
            {
                "angulo": "Proteção contra ataques",
                "pergunta_principal": "Como o firewall bloqueia ataques?",
                "fatos_confirmados": ["O firewall bloqueia requisições maliciosas."],
                "contexto": "Segurança de aplicações web.",
                "evidencias": [self.evidencia],
            },
            {"https://docs.example.com/firewall"},
        )

        self.assertLess(prompt.count("Detalhe operacional"), 20)
        self.assertIn("O firewall de aplicação bloqueia", prompt)
        self.assertIn("Tipo de evidência: documentacao_tecnica", prompt)
        self.assertNotIn("TAIL_SENTINEL_NAO_DEVE_ENTRAR_NO_PROMPT", prompt)
        self.assertNotIn("SEGREDO_DIAGNOSTICO_NAO_DEVE_ENTRAR_NO_PROMPT", prompt)

    def test_news_prompt_compacts_source_and_omits_image_audit_metadata(self):
        prompt = editor._montar_prompt_noticia(
            {
                "titulo": "Firewall de aplicação recebe atualização",
                "resumo": "Atualização corrige falhas de segurança.",
                "fonte": "Documentação oficial",
            },
            "Segurança",
            [self.evidencia],
        )

        self.assertLess(len(prompt), 3000)
        self.assertIn("O firewall de aplicação bloqueia", prompt)
        self.assertNotIn("TAIL_SENTINEL_NAO_DEVE_ENTRAR_NO_PROMPT", prompt)
        self.assertNotIn("SEGREDO_DIAGNOSTICO_NAO_DEVE_ENTRAR_NO_PROMPT", prompt)


if __name__ == "__main__":
    unittest.main()
