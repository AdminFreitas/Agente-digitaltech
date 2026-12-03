import importlib
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class HardeningTests(unittest.TestCase):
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

        self.assertEqual(OPENROUTER_MODEL, "openrouter/free")
        self.assertGreaterEqual(OPENROUTER_MAX_TOKENS, 256)
        self.assertLessEqual(OPENROUTER_MAX_TOKENS, 2000)

    def test_groq_tpm_limit_skips_short_retry(self):
        from services.llm_service import _erro_transitorio

        erro = RuntimeError(
            "HTTP 429: Rate limit reached on tokens per minute (TPM)"
        )
        self.assertFalse(_erro_transitorio(erro))

    def test_other_transient_429_remains_retryable(self):
        from services.llm_service import _erro_transitorio

        self.assertTrue(_erro_transitorio(RuntimeError("HTTP 429: rate limit")))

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
