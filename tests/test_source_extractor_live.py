"""Validação opt-in do extrator e do pipeline contra uma fonte HTTP real.

A rede é usada somente para ler uma matéria pública. Banco, LLM, extração
de imagem e publicação são substituídos por dublês; o teste não grava no
Neon nem publica conteúdo.
"""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from pipeline import gerar_noticias


SOURCE_URL = (
    "https://techcrunch.com/2026/12/03/"
    "vibe-coding-startups-look-to-advertising-for-growth-but-spam-risks-loom/"
)


class _FakeSession:
    def close(self):
        pass


class _FakeRepository:
    def listar_titulos_recentes(self, limite=100):
        return []

    def buscar_por_url_fonte(self, url):
        return None

    def buscar_por_slug(self, slug):
        return None

    def criar(self, **kwargs):
        self.saved_record = kwargs
        return 990001


@unittest.skipUnless(
    os.getenv("DIGITALTECH_RUN_LIVE_SOURCE_TEST") == "1",
    "Defina DIGITALTECH_RUN_LIVE_SOURCE_TEST=1 para habilitar o teste HTTP real.",
)
class LiveSourceAndPipelineIntegrationTests(unittest.TestCase):
    def test_real_http_extraction_reaches_editor_and_reviewer_without_production_writes(self):
        item = SimpleNamespace(
            titulo="Vibe-coding startups look to advertising for growth, but spam risks loom",
            resumo="Matéria pública utilizada para validar a extração de fonte.",
            fonte="TechCrunch",
            link=SOURCE_URL,
            guid="digitaltech-live-source-smoke-20261204",
            prioridade="relevante",
            score=90,
        )
        fake_repository = _FakeRepository()
        captured = {}
        artigo = {
            "slug": "teste-integracao-fonte-real-digitaltech",
            "titulo": "Teste de integração com fonte real",
            "categoria": "Tecnologia",
            "excerpt": "Teste controlado do pipeline editorial.",
            "conteudo_markdown": "Conteúdo gerado por dublê para validação de integração.",
            "provedor_llm": "test-double",
            "modelo_llm": "none",
            "tempo_geracao_ms": 0,
        }

        def gerar_artigo(contexto, categoria):
            captured["editor"] = contexto
            self.assertTrue(contexto.get("fonte_extraida"))
            self.assertGreater(len(contexto.get("conteudo_fonte", "")), 500)
            self.assertTrue(contexto.get("titulo_fonte"))
            return dict(artigo)

        def revisar_artigo(conteudo, contexto_fontes=None):
            captured["revisor"] = contexto_fontes
            self.assertTrue(contexto_fontes.get("fonte_extraida"))
            self.assertGreater(len(contexto_fontes.get("conteudo_fonte", "")), 500)
            return conteudo

        with (
            patch.object(gerar_noticias.pesquisador, "pesquisar_noticias", return_value=[item]),
            patch.object(gerar_noticias, "EditorChefe") as editor_chefe,
            patch.object(gerar_noticias, "SessionLocal", side_effect=_FakeSession),
            patch.object(gerar_noticias, "NoticiaRepository", return_value=fake_repository),
            patch.object(gerar_noticias.editor, "gerar_noticia_base", side_effect=gerar_artigo),
            patch.object(gerar_noticias.revisor, "revisar_artigo", side_effect=revisar_artigo),
            patch.object(gerar_noticias.seo, "otimizar_seo", side_effect=lambda value: value),
            patch.object(gerar_noticias, "_extrair_imagem_og", return_value=None),
        ):
            editor_chefe.return_value.montar_pauta.return_value = [item]
            resultado = gerar_noticias.gerar_e_processar_noticia(
                categoria="Tecnologia",
                max_tentativas=1,
                publicar_imediatamente=False,
            )

        self.assertTrue(captured["editor"]["fonte_extraida"])
        self.assertTrue(captured["revisor"]["fonte_extraida"])
        self.assertEqual(resultado["id"], 990001)
        self.assertEqual(resultado["status"], "rascunho")
        self.assertTrue(resultado["fonte_extraida"])
        self.assertTrue(resultado["revisao_com_fonte"])
        self.assertEqual(fake_repository.saved_record["status"], "rascunho")
