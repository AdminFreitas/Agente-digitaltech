import importlib
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class HardeningTests(unittest.TestCase):
    def test_research_extracts_sources_before_calling_llm(self):
        from unittest.mock import patch
        import agents.pesquisador as pesquisador

        feed = SimpleNamespace(entries=[SimpleNamespace(
            title="Python mudou",
            summary="novidades de Python",
            link="https://example.com/fonte",
        )])
        evidencia = {
            "fonte_extraida": True,
            "conteudo_fonte": "Evidência real",
            "titulo_fonte": "Fonte",
            "erro_extracao": None,
            "url": "https://example.com/fonte",
        }
        dados = {
            "intencao_busca": "informacional",
            "pergunta_principal": "O que mudou em Python?",
            "angulo": "Mudanças confirmadas na documentação.",
            "publico_alvo": "Desenvolvedores Python",
            "nivel_tecnico": "intermediario",
            "pontos_chave": [
                "A fonte descreve a mudança.",
                "O conteúdo foi extraído antes da chamada ao modelo.",
                "A conclusão deve respeitar o escopo da fonte.",
            ],
            "perguntas_secundarias": [],
            "entidades": ["Python"],
            "termos_relacionados": [],
            "fontes_sugeridas": [],
            "links_oficiais": [],
            "ferramentas": [],
            "riscos_verificacao": [],
            "oportunidades_imagem": [],
            "oportunidades_link": [],
        }
        prompts = []

        def fake_llm(**kwargs):
            prompts.append(kwargs["prompt"])
            return {"dados": dados, "provedor": "OpenRouter", "modelo": "test-free"}

        with patch.dict("sys.modules", {"feedparser": SimpleNamespace(parse=lambda _: feed)}), \
             patch.object(pesquisador, "extrair_conteudo_fonte", return_value=evidencia), \
             patch.object(pesquisador, "gerar_json_com_metadados", side_effect=fake_llm):
            briefing = pesquisador.pesquisar_tema("Python", "Tecnologia")

        self.assertEqual(briefing["estado_pesquisa"], "ok")
        self.assertEqual(len(briefing["evidencias"]), 1)
        self.assertIn("Evidência real", prompts[0])

    def test_research_blocks_briefing_when_extraction_fails(self):
        from unittest.mock import patch
        import agents.pesquisador as pesquisador

        feed = SimpleNamespace(entries=[SimpleNamespace(
            title="Python mudou",
            summary="novidades de Python",
            link="https://example.com/fonte",
        )])
        with patch.dict("sys.modules", {"feedparser": SimpleNamespace(parse=lambda _: feed)}), \
             patch.object(pesquisador, "extrair_conteudo_fonte", return_value={
                 "fonte_extraida": False,
                 "erro_extracao": "conteudo_principal_nao_identificado",
             }), \
             patch.object(pesquisador, "gerar_texto_com_metadados") as llm:
            briefing = pesquisador.pesquisar_tema("Python", "Tecnologia")

        self.assertEqual(briefing["estado_pesquisa"], "erro_extracao")
        llm.assert_not_called()

    def test_article_markdown_renderer_converts_code_blocks_and_tables(self):
        from repositories.artigo_repository import _renderizar_markdown

        source = (
            "## Exemplo\n\n"
            "```python\nprint('ok')\n```\n\n"
            "| Campo | Valor |\n|---|---|\n| status | publicado |"
        )
        html = _renderizar_markdown(source)
        self.assertIn("<pre><code", html)
        self.assertIn('class="language-python"', html)
        self.assertIn("<table>", html)
        self.assertIn("<td>publicado</td>", html)

    def test_news_source_lookup_skips_empty_url(self):
        from repositories.noticia_repository import NoticiaRepository

        class FakeDB:
            called = False
            def execute(self, *_args, **_kwargs):
                self.called = True
                raise AssertionError("Não deveria consultar o banco com URL vazia")

        db = FakeDB()
        self.assertIsNone(NoticiaRepository(db).buscar_por_url_fonte(""))
        self.assertFalse(db.called)

    def test_openrouter_uses_free_router_and_safe_token_limit(self):
        from services.llm_service import OPENROUTER_MODEL, OPENROUTER_MAX_TOKENS

        self.assertEqual(OPENROUTER_MODEL, "nvidia/nemotron-3.5-lightning:free")
        self.assertGreaterEqual(OPENROUTER_MAX_TOKENS, 256)
        self.assertLessEqual(OPENROUTER_MAX_TOKENS, 2000)
        from services.llm_service import OPENROUTER_FALLBACK_MODELS
        self.assertNotIn("nvidia/nemotron-3.5-lightning:free", OPENROUTER_FALLBACK_MODELS)
        self.assertIn("google/gemma-4-26b-a4b-it:free", OPENROUTER_FALLBACK_MODELS)

    def test_openrouter_disables_reasoning_and_extracts_text(self):
        from unittest.mock import patch
        from services.llm_service import _tentar_openrouter

        class FakeResponse:
            def raise_for_status(self):
                return None

            def json(self):
                return {
                    "model": "nvidia/nemotron-3.5-lightning:free",
                    "choices": [{"message": {"content": "Resposta de teste"}}],
                }

        with patch("services.llm_service.OPENROUTER_KEY", "test-key"), patch("httpx.post", return_value=FakeResponse()) as post:
            self.assertEqual(_tentar_openrouter("prompt de teste"), "Resposta de teste")

        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["reasoning"], {"effort": "none", "exclude": True})
        self.assertEqual(payload["model"], "nvidia/nemotron-3.5-lightning:free")

    def test_openrouter_falls_back_after_upstream_429(self):
        from unittest.mock import patch
        import httpx
        from services.llm_service import _tentar_openrouter

        class FakeResponse:
            def raise_for_status(self):
                return None

            def json(self):
                return {
                    "model": "google/gemma-4-26b-a4b-it:free",
                    "choices": [{"message": {"content": "Resposta do segundo modelo"}}],
                }

        throttled = httpx.Response(
            429,
            request=httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions"),
            json={"error": {"message": "temporarily rate-limited upstream"}},
        )
        with patch("services.llm_service.OPENROUTER_KEY", "test-key"), \
             patch("services.llm_service.OPENROUTER_FALLBACK_MODELS", ["google/gemma-4-26b-a4b-it:free"]), \
             patch("httpx.post", side_effect=[throttled, FakeResponse()]) as post:
            self.assertEqual(_tentar_openrouter("prompt"), "Resposta do segundo modelo")

        self.assertEqual(post.call_count, 2)
        self.assertEqual(
            post.call_args_list[0].kwargs["json"]["model"],
            "nvidia/nemotron-3.5-lightning:free",
        )
        self.assertEqual(
            post.call_args_list[1].kwargs["json"]["model"],
            "google/gemma-4-26b-a4b-it:free",
        )

    def test_openrouter_rejects_empty_content_with_diagnostics(self):
        from unittest.mock import patch
        from services.llm_service import _tentar_openrouter

        class FakeResponse:
            def raise_for_status(self):
                return None

            def json(self):
                return {
                    "model": "google/gemma-4-26b-a4b-it:free",
                    "usage": {
                        "completion_tokens": 100,
                        "completion_tokens_details": {"reasoning_tokens": 100},
                    },
                    "choices": [{"finish_reason": "length", "message": {"content": ""}}],
                }

        with patch("services.llm_service.OPENROUTER_KEY", "test-key"), patch("services.llm_service.OPENROUTER_FALLBACK_MODELS", []), patch("httpx.post", return_value=FakeResponse()):
            with self.assertRaisesRegex(RuntimeError, "reasoning_tokens=100"):
                _tentar_openrouter("prompt de teste")

    def test_editor_normalizes_escaped_markdown_and_removes_duplicate_h1(self):
        from agents.editor import _normalizar_markdown_escapado

        source = r'# Título principal\n\n## Introdução\n\nTexto com "aspas".'
        normalized = _normalizar_markdown_escapado(source)
        self.assertEqual(
            normalized,
            '## Introdução\n\nTexto com "aspas".',
        )
        self.assertNotIn(r'\n', normalized)

    def test_editor_preserves_literal_backslash_n_inside_multiline_code(self):
        from agents.editor import _normalizar_markdown_escapado

        source = "## Exemplo\n\nUse a sequência \\n como escape."
        self.assertEqual(
            _normalizar_markdown_escapado(source),
            source,
        )

    def test_editor_removes_image_instruction_blocks_before_publication(self):
        from agents.editor import _remover_marcadores_imagem

        source = (
            "## Conteúdo\nTexto útil.\n\n"
            "[IMAGEM]\ntipo: diagrama\nassunto: Fluxo\n"
            "motivo: Explicar o fluxo\n[/IMAGEM]\n"
        )
        cleaned = _remover_marcadores_imagem(source)
        self.assertIn("Texto útil.", cleaned)
        self.assertNotIn("[IMAGEM]", cleaned)
        self.assertNotIn("assunto: Fluxo", cleaned)

    def test_editor_removes_orphan_image_markers(self):
        from agents.editor import _remover_marcadores_imagem

        self.assertEqual(
            _remover_marcadores_imagem("Texto [IMAGEM: diagrama] final."),
            "Texto  final.",
        )

    def test_groq_tpm_limit_skips_short_retry(self):
        from services.llm_service import _erro_transitorio

        erro = RuntimeError(
            "HTTP 429: Rate limit reached on tokens per minute (TPM)"
        )
        self.assertFalse(_erro_transitorio(erro))

    def test_any_429_is_not_retried_by_the_same_provider(self):
        from services.llm_service import _erro_transitorio

        self.assertFalse(_erro_transitorio(RuntimeError("HTTP 429: rate limit")))

    def test_openrouter_upstream_429_skips_same_model_retry(self):
        from services.llm_service import _erro_transitorio

        erro = RuntimeError("HTTP 429: Provider returned error; temporarily rate-limited upstream")
        self.assertFalse(_erro_transitorio(erro))

    def test_database_module_imports_without_database_config(self):
        old_cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmpdir:
            os.chdir(tmpdir)
            for key in [
                "DATABASE_URL",
                "DB_NAME",
                "DB_USER",
                "DB_PASSWORD",
                "DB_HOST",
                "DB_PORT",
                "POSTGRES_DB",
                "POSTGRES_USER",
                "POSTGRES_PASSWORD",
            ]:
                os.environ.pop(key, None)
            os.environ["SKIP_DOTENV"] = "1"

            sys.modules.pop("config.database", None)
            module = importlib.import_module("config.database")

            self.assertIsNotNone(module.Base)
            self.assertIsNone(module.engine)
            self.assertIsNone(module.SessionLocal)

            os.chdir(old_cwd)

    def test_slug_generation_removes_accents_and_symbols(self):
        from services.llm_service import _gerar_slug

        slug = _gerar_slug("Olá, mundo! 2026 — Segurança")
        self.assertEqual(slug, "ola-mundo-2026-seguranca")


if __name__ == "__main__":
    unittest.main()
