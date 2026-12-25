import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from app import app, health_check, readiness_check, management_overview, painel_listar_conteudos


class ManagementOverviewTests(unittest.TestCase):
    def test_overview_uses_only_existing_production_tables(self):
        expected = {
            "assinantes": 1,
            "comentarios": 0,
            "eventos_analytics": 0,
            "logs": 0,
            "usuarios": 0,
            "configuracoes": 3,
            "lancamentos_financeiros": 0,
            "ofertas_afiliados": 0,
            "eventos_afiliados": 0,
            "sinais_radar": 692,
            "atualizacoes_radar": 9,
            "publicacoes_sociais": 11,
            "publicacoes_radar_sociais": 3,
            "contatos": 0,
            "conversas": 0,
            "mensagens": 0,
            "campanhas_email": 0,
            "campanhas_whatsapp": 0,
        }
        result = Mock()
        result.mappings.return_value.one.return_value = expected
        db = Mock()
        db.execute.return_value = result

        response = management_overview(db)
        sql = db.execute.call_args.args[0].text

        self.assertEqual(response, expected)
        self.assertNotIn("FROM produtos", sql)
        for table in (
            "radar_signals",
            "radar_updates",
            "social_publicacoes",
            "crm_contacts",
            "crm_conversations",
            "crm_messages",
        ):
            self.assertIn("FROM " + table, sql)

    def test_health_check_is_liveness_without_database_query(self):
        response = health_check()
        self.assertEqual(response["status"], "ok")
        self.assertEqual(response["database"], "not_checked")

    def test_readiness_check_verifies_database_connection(self):
        db = Mock()
        response = readiness_check(db)
        self.assertEqual(response["status"], "ready")
        self.assertEqual(response["database"], "ok")
        db.execute.assert_called_once()


class LegacyRouteSecurityTests(unittest.TestCase):
    def test_legacy_content_and_product_get_routes_require_session(self):
        with TestClient(app) as client:
            for path in ("/artigos", "/artigos/1", "/produtos"):
                response = client.get(path)
                self.assertEqual(response.status_code, 401, path)


class ContentPaginationTests(unittest.TestCase):
    def test_offset_is_applied_after_combining_and_sorting_sources(self):
        articles = [
            {"id": 1, "created_at": "2026-12-01T00:00:00"},
            {"id": 3, "created_at": "2026-12-03T00:00:00"},
            {"id": 5, "created_at": "2026-12-05T00:00:00"},
        ]
        news = [
            {"id": 2, "created_at": "2026-12-02T00:00:00"},
            {"id": 4, "created_at": "2026-12-04T00:00:00"},
            {"id": 6, "created_at": "2026-12-06T00:00:00"},
        ]
        db = Mock()
        with patch("app._painel_query_artigos", return_value=articles) as article_query, \
             patch("app.NoticiaRepository") as news_repository, \
             patch("app._painel_row", side_effect=lambda row, kind, db: {**row, "tipo": kind}):
            news_repository.return_value.listar_todos.return_value = news
            result = painel_listar_conteudos(
                tipo=None,
                status=None,
                categoria=None,
                tag=None,
                search=None,
                sort="recent",
                limite=2,
                offset=2,
                db=db,
            )

        self.assertEqual([item["id"] for item in result], [4, 3])
        article_query.assert_called_once_with(db, limite=4)
        news_repository.return_value.listar_todos.assert_called_once_with(limite=4)


if __name__ == "__main__":
    unittest.main()
