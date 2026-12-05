import unittest

from agents import editor, seo
from social.linkedin import publisher
from social.linkedin.manual_publish import _texto_social


class EditorialQualityTests(unittest.TestCase):
    def test_markdown_compacts_excess_blank_lines_outside_code(self):
        fence = chr(96) * 3
        markdown_text = (
            "Introdução.\n\n\n\n"
            "## Como funciona\n\n\n"
            + fence + "python\n"
            "linha_1 = 1\n\n\n"
            "print(linha_1)\n"
            + fence + "\n\n\n"
            "Conclusão."
        )

        normalized = editor._normalizar_markdown_escapado(markdown_text)

        fora_do_codigo = normalized.split(fence)
        self.assertNotIn("\n\n\n", fora_do_codigo[0])
        self.assertNotIn("\n\n\n", fora_do_codigo[-1])
        self.assertIn("linha_1 = 1\n\n\nprint(linha_1)", normalized)
        self.assertIn("## Como funciona\n\n" + fence + "python", normalized)

    def test_linkedin_caption_uses_compact_line_breaks(self):
        payload = publisher.montar_payload_post(
            titulo="Guia de AWS Lambda",
            url="https://digitaltech.digital/artigos/aws-lambda",
            resumo="Como automatizar tarefas de manutenção na nuvem.",
            image_urn="urn:li:image:456",
            conteudo_md="Uma explicação prática.\n\nOutro ponto importante.",
        )

        self.assertNotIn("\n\n", payload["commentary"])
        self.assertIn("Leia o artigo completo:", payload["commentary"])

    def test_linkedin_caption_does_not_duplicate_article_intro(self):
        # O resumo do artigo já é inserido pelo montar_payload_post.
        # Não acrescentar a introdução do Markdown evita repetir a mesma ideia.
        payload = publisher.montar_payload_post(
            titulo="Guia de tecnologia",
            url="https://digitaltech.digital/artigos/guia",
            resumo="Resumo editorial único.",
            image_urn="urn:li:image:456",
            conteudo_md=_texto_social({
                "conteudo_md": "Introdução que não deve ser repetida na legenda."
            }),
        )

        self.assertEqual(
            payload["commentary"].count("Resumo editorial único."),
            1,
        )
        self.assertNotIn("Introdução que não deve ser repetida", payload["commentary"])
        self.assertIn("Leia o artigo completo:", payload["commentary"])

    def test_geo_score_does_not_require_artificial_links_or_numbers(self):
        artigo = {
            "titulo": "AWS Lambda e automação de recursos",
            "categoria": "Cloud e DevOps",
            "conteudo_markdown": (
                "A AWS Lambda executa código sob demanda sem exigir que a equipe "
                "mantenha servidores dedicados para cada tarefa. Ela pode responder "
                "a eventos e integrar rotinas operacionais com outros serviços.\n\n"
                "## Como funciona\n\n"
                "O EventBridge encaminha eventos para funções Lambda. A equipe pode "
                "usar tags para identificar responsáveis e critérios de ciclo de vida. "
                "Antes de remover qualquer recurso, é necessário verificar dependências "
                "e exceções para evitar interrupções.\n\n"
                "## Cuidados de implementação\n\n"
                "A automação deve começar em modo de auditoria. Depois de validar as "
                "regras, a equipe pode habilitar ações controladas e manter registros "
                "das decisões tomadas pelo processo."
            ),
        }
        resultado = seo._SeoGeoResult(
            keyword_principal="AWS Lambda",
            keywords_secundarias=["EventBridge", "automação em nuvem"],
            intencao_busca="informacional",
            titulo_seo="AWS Lambda: automação segura de recursos na nuvem",
            meta_description=(
                "Entenda como combinar AWS Lambda e EventBridge para automatizar "
                "tarefas na nuvem sem ignorar dependências e controles de segurança."
            ),
            tags=["AWS Lambda", "Amazon EventBridge", "FinOps", "Cloud"],
            og_titulo="Automação segura de recursos com AWS Lambda",
            og_description="Um guia prático para automatizar rotinas e reduzir riscos na AWS.",
            imagem_alt="Diagrama de automação de recursos na AWS",
            perguntas_respondidas=[
                "Como a AWS Lambda funciona?",
                "Como automatizar recursos sem removê-los por engano?",
            ],
            entidades=["AWS Lambda", "Amazon EventBridge", "AWS"],
        )

        validado = seo._validar_e_score(resultado, artigo, imagem=None)

        self.assertGreater(validado.seo_score, 0)
        self.assertGreater(validado.geo_score, 0)
        self.assertFalse(any("fonte externa/link" in p for p in validado.problemas))
        self.assertFalse(any("dado numérico" in p for p in validado.problemas))


if __name__ == "__main__":
    unittest.main()
