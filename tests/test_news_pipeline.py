import unittest
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock, patch


class NewsPipelineTests(unittest.TestCase):
    def _item(self):
        return SimpleNamespace(
            titulo="Nova ferramenta de segurança",
            resumo="A fonte descreve a mudança.",
            fonte="Fonte Tech",
            link="https://example.com/noticia",
            rss_guid="guid-1",
            prioridade="Alta",
            score=90,
        )

    def _briefing_evidencia(self):
        return {
            "url": "https://example.com/noticia",
            "titulo": "Nova ferramenta de segurança",
            "resumo": "A fonte descreve a mudança.",
            "fonte": "Fonte Tech",
            "fonte_extraida": True,
            "conteudo_fonte": "Conteúdo completo da fonte.",
            "url_canonica_fonte": "https://example.com/noticia",
        }

    def _patch_common(self, pipeline, item, evidencia, artigo, revisado):
        repo = SimpleNamespace(
            listar_titulos_recentes=lambda limite=100: [],
            buscar_por_url_fonte=lambda url: None,
            buscar_por_rss_guid=lambda guid: None,
            buscar_por_slug=lambda slug: None,
            criar=Mock(return_value=42),
            validar_imagem_para_publicacao=Mock(),
            publicar=Mock(),
        )
        self.repo = repo
        imagem = {
            "imagem_url": "https://digitaltech.digital/images/covers/nova-ferramenta.jpg",
            "imagem_alt": "Capa editorial sobre a nova ferramenta de segurança",
            "imagem_fonte": "DigitalTech — composição gráfica original local",
            "imagem_autor": "DigitalTech",
            "imagem_link": None,
            "imagem_query": "Nova ferramenta de segurança",
        }
        return [
            patch.object(pipeline.pesquisador, "pesquisar_noticias", return_value=[{"titulo": item.titulo}]),
            patch.object(pipeline, "_sessao_curta", return_value=nullcontext(object())),
            patch.object(pipeline, "NoticiaRepository", return_value=repo),
            patch.object(pipeline, "EditorChefe", return_value=SimpleNamespace(montar_pauta=lambda *args, **kwargs: [item])),
            patch.object(pipeline, "extrair_conteudo_fonte", return_value=evidencia),
            patch.object(pipeline.editor, "gerar_noticia_base", return_value=artigo),
            patch.object(pipeline.revisor, "revisar_artigo", return_value=revisado),
            patch.object(pipeline.seo, "otimizar_seo", side_effect=lambda texto: texto),
            patch.object(pipeline, "criar_capa_artigo", return_value=imagem),
            patch.object(pipeline, "exigir_qualidade_editorial", return_value={"aprovada": True, "palavras": 100, "fontes": 1}),
        ]

    def test_news_passes_extracted_evidence_to_editor_and_saves_only_verified(self):
        from pipeline import gerar_noticias as pipeline

        item = self._item()
        evidencia = self._briefing_evidencia()
        artigo = {"slug": "nova-ferramenta", "titulo": "Nova ferramenta", "conteudo_markdown": "Texto", "evidencias": [evidencia]}
        revisado = {**artigo, "verificacao_factual": {"estado": "ok", "aprovada": True, "afirmacoes": []}}
        patches = self._patch_common(pipeline, item, evidencia, artigo, revisado)
        with patches[0], patches[1], patches[2], patches[3], patches[4], \
             patch.object(pipeline.editor, "gerar_noticia_base", return_value=artigo) as editor, \
             patches[6], patches[7], patches[8], patches[9], \
             patch.object(pipeline.revisor, "verificar_artigo", return_value={"estado": "ok", "aprovada": True, "afirmacoes": [{"texto": "Fato", "suportada": True, "fonte": evidencia["url"]}]}), \
             patch.object(pipeline, "publicar_noticia"):
            resultado = pipeline.gerar_e_processar_noticia()
        self.assertEqual(resultado["id"], 42)
        self.assertTrue(resultado["imagem_encontrada"])
        self.assertEqual(
            self.repo.criar.call_args.kwargs["imagem_url"],
            "https://digitaltech.digital/images/covers/nova-ferramenta.jpg",
        )
        self.assertEqual(
            self.repo.criar.call_args.kwargs["imagem_fonte"],
            "DigitalTech — composição gráfica original local",
        )
        fonte = editor.call_args.args[0]
        self.assertEqual(fonte["evidencias"][0]["conteudo_fonte"], evidencia["conteudo_fonte"])

    def test_news_blocks_storage_when_source_extraction_fails(self):
        from pipeline import gerar_noticias as pipeline

        item = self._item()
        patches = self._patch_common(
            pipeline, item,
            {"fonte_extraida": False, "erro_extracao": "falha_de_conexao"},
            {}, {},
        )
        with patches[0], patches[1], patches[2], patches[3], patches[4], \
             patch.object(pipeline.editor, "gerar_noticia_base") as editor:
            with self.assertRaises(pipeline.SemNoticiaNova):
                pipeline.gerar_e_processar_noticia()
        editor.assert_not_called()

    def test_news_blocks_storage_when_factual_verification_fails(self):
        from pipeline import gerar_noticias as pipeline

        item = self._item()
        evidencia = self._briefing_evidencia()
        artigo = {"slug": "nova-ferramenta", "titulo": "Nova ferramenta", "conteudo_markdown": "Texto", "evidencias": [evidencia]}
        revisado = {**artigo, "verificacao_factual": {"estado": "erro", "erro": "resposta_verificacao_invalida"}}
        patches = self._patch_common(pipeline, item, evidencia, artigo, revisado)
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], \
             patch.object(pipeline, "criar_capa_artigo", return_value=None):
            with self.assertRaises(RuntimeError):
                pipeline.gerar_e_processar_noticia()


    def test_news_blocks_storage_when_final_factual_claim_is_unsupported(self):
        from pipeline import gerar_noticias as pipeline

        item = self._item()
        evidencia = self._briefing_evidencia()
        artigo = {
            "slug": "nova-ferramenta",
            "titulo": "Nova ferramenta",
            "conteudo_markdown": "Texto",
            "evidencias": [evidencia],
        }
        revisado = {
            **artigo,
            "verificacao_factual": {
                "estado": "ok",
                "aprovada": False,
                "afirmacoes": [{
                    "texto": "A notícia afirma um dado não confirmado.",
                    "suportada": False,
                    "fonte": "",
                    "motivo": "O conteúdo extraído não confirma o dado.",
                }],
            },
        }
        patches = self._patch_common(pipeline, item, evidencia, artigo, revisado)
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], \
             patches[7], patches[8], patches[9]:
            with self.assertRaisesRegex(RuntimeError, "reprovada na verificação factual"):
                pipeline.gerar_e_processar_noticia()




    def test_news_blocks_storage_when_cover_generation_fails(self):
        from pipeline import gerar_noticias as pipeline

        item = self._item()
        evidencia = self._briefing_evidencia()
        artigo = {
            "slug": "nova-ferramenta",
            "titulo": "Nova ferramenta",
            "conteudo_markdown": "Texto",
            "evidencias": [evidencia],
        }
        revisado = {
            **artigo,
            "verificacao_factual": {"estado": "ok", "aprovada": True, "afirmacoes": []},
        }
        patches = self._patch_common(pipeline, item, evidencia, artigo, revisado)
        patches[8] = patch.object(
            pipeline,
            "criar_capa_artigo",
            side_effect=RuntimeError("nenhuma capa disponível"),
        )
        with patches[0], patches[1], patches[2], patches[3], patches[4], \
             patches[5], patches[6], patches[7], patches[8], patches[9], \
             patch.object(
                 pipeline.revisor,
                 "verificar_artigo",
                 return_value={"estado": "ok", "aprovada": True, "afirmacoes": []},
             ):
            with self.assertRaisesRegex(RuntimeError, "capa_obrigatoria_indisponivel"):
                pipeline.gerar_e_processar_noticia()

        self.repo.criar.assert_not_called()

    def test_news_validates_persisted_cover_before_external_publication(self):
        from pipeline import gerar_noticias as pipeline

        item = self._item()
        evidencia = self._briefing_evidencia()
        artigo = {
            "slug": "nova-ferramenta",
            "titulo": "Nova ferramenta",
            "conteudo_markdown": "Texto",
            "evidencias": [evidencia],
        }
        revisado = {
            **artigo,
            "verificacao_factual": {"estado": "ok", "aprovada": True, "afirmacoes": []},
        }
        patches = self._patch_common(pipeline, item, evidencia, artigo, revisado)
        with patches[0], patches[1], patches[2], patches[3], patches[4], \
             patches[5], patches[6], patches[7], patches[8], patches[9], \
             patch.object(pipeline.revisor, "verificar_artigo", return_value={"estado": "ok", "aprovada": True, "afirmacoes": []}), \
             patch.object(pipeline, "publicar_noticia", return_value={"github_url": "https://github.com/example/news.md"}):
            result = pipeline.gerar_e_processar_noticia(publicar_imediatamente=True)

        self.assertEqual(result["status"], "publicado")
        self.repo.validar_imagem_para_publicacao.assert_called_once_with(42)
        self.repo.publicar.assert_called_once_with(42)


    def test_news_topic_filter_matches_dictionary_fields(self):
        from pipeline.gerar_noticias import _candidato_corresponde_a_pauta

        candidato = {"titulo": "Nova ferramenta de segurança", "resumo": "Proteção de redes", "link": "https://example.com/noticia", "fonte": "Fonte Tech"}
        self.assertTrue(_candidato_corresponde_a_pauta(candidato, "ferramenta segurança"))

    def test_news_topic_filter_matches_url_in_dictionary(self):
        from pipeline.gerar_noticias import _candidato_corresponde_a_pauta

        candidato = {"titulo": "Nova ferramenta", "resumo": "Atualização técnica", "link": "https://example.com/noticia", "fonte": "Fonte Tech"}
        self.assertTrue(_candidato_corresponde_a_pauta(candidato, "https://example.com/noticia"))

    def test_news_topic_filter_rejects_unrelated_dictionary(self):
        from pipeline.gerar_noticias import _candidato_corresponde_a_pauta

        candidato = {"titulo": "Nova ferramenta de segurança", "resumo": "Proteção de redes", "link": "https://example.com/noticia", "fonte": "Fonte Tech"}
        self.assertFalse(_candidato_corresponde_a_pauta(candidato, "mercado imobiliário"))

    def test_news_topic_filter_supports_legacy_objects(self):
        from pipeline.gerar_noticias import _candidato_corresponde_a_pauta

        candidato = SimpleNamespace(titulo="Nova ferramenta de segurança", resumo="Proteção de redes", link="https://example.com/noticia", fonte="Fonte Tech")
        self.assertTrue(_candidato_corresponde_a_pauta(candidato, "ferramenta segurança"))

if __name__ == "__main__":
    unittest.main()
