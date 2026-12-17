"""Verifica que o CRM usa uma única aplicação FastAPI e rotas protegidas."""
import unittest

from config.database import get_admin_db
from app import app
from api import app as legacy_app


class CentralApiWiringTests(unittest.TestCase):
    def test_legacy_entrypoint_reuses_main_fastapi_instance(self):
        self.assertIs(app, legacy_app)

    def test_panel_contract_routes_are_mounted_on_main_app(self):
        expected = {
            ("/api/me", "GET"),
            ("/index_integration.js", "GET"),
            ("/api/conteudos", "GET"),
            ("/api/conteudos", "POST"),
            ("/api/dashboard", "GET"),
            ("/api/categorias", "GET"),
            ("/api/health", "GET"),
            ("/api/radar/summary", "GET"),
            ("/api/radar/updates", "GET"),
            ("/api/radar/signals", "GET"),
            ("/api/radar/publications", "GET"),
        }
        actual = {
            (route.path, method)
            for route in app.routes
            for method in getattr(route, "methods", set())
        }
        self.assertTrue(expected.issubset(actual), expected - actual)

    def test_admin_api_routes_require_admin_database_dependency(self):
        for route in app.routes:
            if not getattr(route, "path", "").startswith("/api/"):
                continue
            if route.path in {"/api/health", "/api/me"}:
                continue
            calls = {dependency.call for dependency in route.dependant.dependencies}
            self.assertIn(get_admin_db, calls, f"{route.path} precisa de get_admin_db")


if __name__ == "__main__":
    unittest.main()
