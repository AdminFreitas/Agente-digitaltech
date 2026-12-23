import unittest
from unittest.mock import patch

from agents import editor, seo
from agents.idioma import trechos_suspeitos_de_ingles, validar_texto_pt_br
from social.linkedin import publisher
from social.linkedin.manual_publish import _texto_social, _titulo_publicacao


class EditorialQualityTests(unittest.TestCase):

    def test_detecta_titulo_em_ingles(self):
        suspeitos = trechos_suspeitos_de_ingles(
            "Abort the commit if any step fails"
        )
        self.assertTrue(suspeitos)

    def test_preserva_termos_tecnicos_em_portugues(self):
        texto = (
            "Configure Git Hooks para executar lint antes do commit e "
            "bloquear alterações que não passaram pelos testes."
        )
        validar_texto_pt_br(texto)

    def test_ignora_codigo_em_ingles_na_validacao_editorial(self):
        texto = (
            "O hook executa esta verificação antes de aceitar o commit.\n\n"
            "```bash\nAbort the commit if any step fails\n```"
        )
        validar_texto_pt_br(texto)

    def test_corrige_titulo_em_ingles_durante_a_geracao(self):
        resposta = (
            '{"titulo":"Interrompa o commit se qualquer etapa falhar",'
            '"resumo":"Uma verificação antes de cada commit.",'
            '"corpo_markdown":"Configure Git Hooks para executar lint."}'
        )
        dados = {
            "titulo": "Abort the commit if any step fails",
            "excerpt": "Uma verificação antes de cada commit.",
            "corpo": "Configure Git Hooks para executar lint.",
        }
        with patch.object(editor, "gerar_texto", return_value=resposta):
            corrigido = editor._garantir_pt_br(dados, contexto="artigo")
        self.assertEqual(
            corrigido["titulo"],
            "Interrompa o commit se qualquer etapa falhar",
        )

    def test_titulo_social_ignora_h1_em_ingles(self):
        artigo = {
            "titulo": "Como usar Git Hooks para lint e testes",
            "conteudo_md": "# Abort the commit if any step fails\n\nTexto do artigo.",
        }
        self.assertEqual(
            _titulo_publicacao(artigo),
            "Como usar Git Hooks para lint e testes",
        )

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


    def test_artigo_integralmente_em_portugues_e_aprovado(self):
        validar_texto_pt_br(
            "A equipe documenta as decisões técnicas e verifica cada alteração. "
            "O processo mantém rastreabilidade e reduz falhas durante a implantação."
        )

    def test_paragrafo_integralmente_em_ingles_e_reprovado(self):
        with self.assertRaisesRegex(ValueError, "possivelmente em inglês"):
            validar_texto_pt_br(
                "This paragraph explains how developers can build reliable systems "
                "and improve their software through careful testing."
            )

    def test_titulo_original_de_fonte_em_ingles_nao_reprova(self):
        validar_texto_pt_br(
            "A documentação apresenta a abordagem adotada pela equipe. "
            "[Building for the next era of artificial intelligence](https://example.com/source)."
        )

    def test_url_com_caminho_em_ingles_nao_reprova(self):
        validar_texto_pt_br(
            "Consulte a documentação oficial: "
            "https://example.com/how-to-build-and-deploy-secure-applications"
        )

    def test_codigo_python_com_comentarios_em_ingles_nao_reprova(self):
        fence = chr(96) * 3
        texto = (
            "O exemplo abaixo demonstra a validação dos dados.\n\n"
            + fence + "python\n"
            "# Check whether the input is valid\n"
            "def validate_input(value):\n"
            "    # Return the normalized value\n"
            "    return value.strip()\n"
            + fence
        )
        validar_texto_pt_br(texto)

    def test_termos_tecnicos_commit_e_deploy_nao_reprovam(self):
        validar_texto_pt_br(
            "Antes do deploy, a equipe revisa o commit, executa os testes "
            "e registra o resultado da implantação."
        )

    def test_paragrafo_em_ingles_incorporado_e_reprovado(self):
        texto = (
            "A documentação descreve os principais cuidados de segurança.\n\n"
            "This paragraph explains how developers can build reliable systems "
            "and improve their software through careful testing.\n\n"
            "A equipe deve validar as permissões antes de liberar a alteração."
        )
        with self.assertRaisesRegex(ValueError, "linha 3"):
            validar_texto_pt_br(texto)

    def test_trechos_da_execucao_235_em_referencias_nao_reprovam(self):
        texto = (
            "O artigo apresenta uma análise em português e contextualiza o tema.\n\n"
            "## Fontes consultadas\n\n"
            "- Forget the hyperbole and examine the evidence.\n"
            "- Ask HN: Will \"AI Safety and Guardrails\" change software development?\n"
            "- Building for the next era of artificial intelligence.\n"
        )
        validar_texto_pt_br(texto)

    def test_citacao_em_bloco_nao_e_classificada_como_prosa_autoral(self):
        validar_texto_pt_br(
            "O artigo contextualiza a declaração da empresa.\n\n"
            "> This statement describes the original source material and its findings."
        )



    def test_paragrafo_em_ingles_em_link_interno_e_reprovado(self):
        texto = (
            "A documentação explica o procedimento adotado. "
            "[This paragraph explains how developers can build reliable systems "
            "and improve their software through careful testing](/artigos/guia)."
        )
        with self.assertRaisesRegex(ValueError, "possivelmente em inglês"):
            validar_texto_pt_br(texto)



if __name__ == "__main__":
    unittest.main()
