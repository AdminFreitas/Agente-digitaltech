import os
import unittest
from unittest.mock import MagicMock, patch

# O módulo cria o engine sem abrir conexão; a URL fictícia evita depender de
# segredos no job de testes. Os testes substituem SessionLocal antes de consultar.
os.environ.setdefault(
    "DATABASE_URL",
    "postgresql://test:test@127.0.0.1:5432/digitaltech_test",
)

import app as app_module


class HealthEndpointTests(unittest.TestCase):
    def setUp(self):
        app_module._PAINEL_HEALTH_CACHE.update(
            {"checked_at": -1e12, "banco": "não verificado"}
        )

    def test_health_liveness_nao_consulta_o_banco(self):
        with patch.object(
            app_module,
            "SessionLocal",
            side_effect=AssertionError("liveness não deve abrir conexão"),
        ):
            resultado = app_module.health_check()

        self.assertEqual(resultado["status"], "ok")
        self.assertEqual(resultado["database"], "not_checked")

    def test_readiness_consulta_o_banco_quando_solicitada(self):
        db = MagicMock()
        resultado = app_module.readiness_check(db)

        db.execute.assert_called_once()
        self.assertEqual(resultado["status"], "ready")
        self.assertEqual(resultado["database"], "ok")

    def test_readiness_retorna_503_quando_o_banco_falha(self):
        db = MagicMock()
        db.execute.side_effect = RuntimeError("Neon indisponível")

        resultado = app_module.readiness_check(db)

        self.assertEqual(resultado.status_code, 503)
        self.assertEqual(resultado.body, b'{"status":"not_ready","database":"unavailable","versao":"2.2.0","projeto":"DigitalTech ADS"}')

    def test_api_health_reutiliza_verificacao_por_cinco_minutos(self):
        db = MagicMock()
        session = MagicMock()
        session.__enter__.return_value = db
        factory = MagicMock(return_value=session)

        with patch.object(app_module, "SessionLocal", factory):
            primeiro = app_module.painel_health()
            segundo = app_module.painel_health()

        self.assertEqual(primeiro["banco"], "ok")
        self.assertEqual(segundo["banco"], "ok")
        factory.assert_called_once()
        db.execute.assert_called_once()


if __name__ == "__main__":
    unittest.main()
