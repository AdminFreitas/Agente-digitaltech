import os
import unittest
from unittest.mock import patch

from config.database import _database_engine_options, _registrar_falha_banco
from services.database_errors import classificar_erro_banco


class NeonDatabaseDiagnosticsTests(unittest.TestCase):
    def test_postgres_pool_uses_conservative_defaults(self):
        with patch.dict(os.environ, {}, clear=True):
            options = _database_engine_options(
                "postgresql+psycopg2://user:pass@localhost/db"
            )

        self.assertEqual(options["pool_size"], 2)
        self.assertEqual(options["max_overflow"], 0)
        self.assertEqual(options["pool_timeout"], 10)
        self.assertEqual(options["pool_recycle"], 300)
        self.assertEqual(options["connect_args"], {"connect_timeout": 10})
        self.assertTrue(options["pool_pre_ping"])
        self.assertTrue(options["pool_use_lifo"])

    def test_pool_environment_values_are_bounded(self):
        values = {
            "DB_POOL_SIZE": "99",
            "DB_MAX_OVERFLOW": "-5",
            "DB_POOL_TIMEOUT": "0",
            "DB_POOL_RECYCLE": "1",
            "DB_CONNECT_TIMEOUT": "120",
        }
        with patch.dict(os.environ, values, clear=True):
            options = _database_engine_options(
                "postgresql://user:pass@localhost/db"
            )

        self.assertEqual(options["pool_size"], 5)
        self.assertEqual(options["max_overflow"], 0)
        self.assertEqual(options["pool_timeout"], 1)
        self.assertEqual(options["pool_recycle"], 60)
        self.assertEqual(options["connect_args"], {"connect_timeout": 30})

    def test_non_postgres_url_does_not_receive_psycopg_connect_args(self):
        with patch.dict(os.environ, {}, clear=True):
            options = _database_engine_options("sqlite:///./test.db")
        self.assertNotIn("connect_args", options)
        self.assertNotIn("pool_size", options)

    def test_neon_quota_error_is_classified(self):
        error = RuntimeError("Your account or project has exceeded the quota.")
        self.assertEqual(classificar_erro_banco(error), "neon_quota_exceeded")

    def test_postgres_connection_limit_is_classified(self):
        class PostgresError(Exception):
            sqlstate = "53300"

        self.assertEqual(
            classificar_erro_banco(PostgresError("too many connections")),
            "database_connection_limit",
        )


    def test_generic_third_party_quota_is_not_classified_as_neon(self):
        self.assertIsNone(classificar_erro_banco(RuntimeError("Provider quota exceeded")))

    def test_sqlalchemy_error_handler_logs_category_and_run_context(self):
        class ExceptionContext:
            original_exception = RuntimeError(
                "Your account or project has exceeded the quota."
            )

        with patch.dict(os.environ, {
            "GITHUB_RUN_ID": "12345",
            "GITHUB_WORKFLOW": "Gerar Artigos DigitalTech",
        }, clear=True):
            with self.assertLogs("digitaltech.database", level="ERROR") as captured:
                _registrar_falha_banco(ExceptionContext())

        self.assertIn("database_failure_class=neon_quota_exceeded", captured.output[0])
        self.assertIn("github_run_id=12345", captured.output[0])
        self.assertIn("Gerar Artigos DigitalTech", captured.output[0])

    def test_unrelated_error_is_not_misclassified(self):
        self.assertIsNone(classificar_erro_banco(RuntimeError("column does not exist")))


if __name__ == "__main__":
    unittest.main()
