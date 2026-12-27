import os
import unittest
from unittest.mock import patch

from social import social_service


class FakeResult:
    def __init__(self, rows=None, scalar=True):
        self.rows = rows or []
        self.scalar = scalar

    def mappings(self):
        return self

    def all(self):
        return self.rows

    def scalar_one(self):
        return self.scalar


class FakeSession:
    def __init__(self, rows=None, active=True):
        self.rows = rows or []
        self.active = active
        self.statements = []
        self.closed = False

    def execute(self, statement, params=None):
        sql = str(statement)
        self.statements.append((sql, params or {}))
        if "SELECT COALESCE" in sql:
            return FakeResult(scalar=self.active)
        limite = int((params or {}).get("limite", len(self.rows)))
        return FakeResult(rows=self.rows[:limite])

    def close(self):
        self.closed = True


class LinkedInPendingQueueTests(unittest.TestCase):
    def test_queue_caps_batch_at_two_and_prioritizes_newest_pending_ids(self):
        db = FakeSession(rows=[
            {"id": 166, "slug": "artigo-166"},
            {"id": 165, "slug": "artigo-165"},
            {"id": 164, "slug": "artigo-164"},
        ])
        with (
            patch.object(social_service, "SessionLocal", return_value=db),
            patch.object(social_service, "publicar_artigo_linkedin", side_effect=[
                {"ok": True, "artigo_id": 166},
                {"ok": True, "artigo_id": 165},
            ]) as publicar,
            patch("services.site_content_recovery.garantir_artigo_publicado_no_site", return_value={"status": "ja_existia"}),
            patch.dict(os.environ, {
                "LINKEDIN_ACCESS_TOKEN": "token-test",
                "LINKEDIN_PERSON_URN": "urn:li:person:123",
                "DIGITALTECH_GITHUB_TOKEN": "github-token-test",
                "SOCIAL_KILL_SWITCH": "false",
            }),
        ):
            result = social_service.publicar_artigos_pendentes(limite=10)

        self.assertEqual([item["artigo_id"] for item in result], [166, 165])
        self.assertEqual([call.args[0] for call in publicar.call_args_list], [166, 165])
        self.assertTrue(db.closed)
        query, params = db.statements[-1]
        self.assertIn("LEFT JOIN social_publicacoes", query)
        self.assertIn("sp.estado = 'erro_temporario'", query)
        self.assertIn("a.criado_em >= NOW() - INTERVAL '14 days'", query)
        self.assertIn("ORDER BY COALESCE(a.data_publicacao, a.criado_em) DESC", query)
        self.assertEqual(params["limite"], 50)

    def test_queue_stops_when_linkedin_is_inactive(self):
        db = FakeSession(active=False)
        with (
            patch.object(social_service, "SessionLocal", return_value=db),
            patch.dict(os.environ, {
                "LINKEDIN_ACCESS_TOKEN": "token-test",
                "LINKEDIN_PERSON_URN": "urn:li:person:123",
                "DIGITALTECH_GITHUB_TOKEN": "github-token-test",
                "SOCIAL_KILL_SWITCH": "false",
            }),
        ):
            with self.assertRaisesRegex(RuntimeError, "desativado"):
                social_service.publicar_artigos_pendentes()

        self.assertTrue(db.closed)

    def test_daily_global_limit_is_a_normal_queue_stop(self):
        db = FakeSession(rows=[
            {"id": 163, "slug": "artigo-163"},
            {"id": 164, "slug": "artigo-164"},
        ])
        with (
            patch.object(social_service, "SessionLocal", return_value=db),
            patch.object(
                social_service,
                "publicar_artigo_linkedin",
                side_effect=RuntimeError("Limite diário global do LinkedIn atingido"),
            ),
            patch("services.site_content_recovery.garantir_artigo_publicado_no_site", return_value={"status": "ja_existia"}),
            patch.dict(os.environ, {
                "LINKEDIN_ACCESS_TOKEN": "token-test",
                "LINKEDIN_PERSON_URN": "urn:li:person:123",
                "DIGITALTECH_GITHUB_TOKEN": "github-token-test",
                "SOCIAL_KILL_SWITCH": "false",
            }),
        ):
            result = social_service.publicar_artigos_pendentes()

        self.assertEqual(len(result), 1)
        self.assertTrue(result[0]["ok"])
        self.assertEqual(result[0]["status"], "limite_diario_atingido")

    def test_articles_missing_from_site_are_skipped_before_linkedin(self):
        db = FakeSession(rows=[{"id": 163, "slug": "artigo-ausente"}, {"id": 164, "slug": "artigo-presente"}])
        with (
            patch.object(social_service, "SessionLocal", return_value=db),
            patch.object(social_service, "publicar_artigo_linkedin", return_value={"ok": True, "artigo_id": 164}) as publicar,
            patch(
                "services.site_content_recovery.garantir_artigo_publicado_no_site",
                side_effect=[
                    RuntimeError("Arquivo ausente e conteúdo incompleto."),
                    {"status": "sincronizado"},
                ],
            ),
            patch.dict(os.environ, {
                "LINKEDIN_ACCESS_TOKEN": "token-test",
                "LINKEDIN_PERSON_URN": "urn:li:person:123",
                "DIGITALTECH_GITHUB_TOKEN": "github-token-test",
                "SOCIAL_KILL_SWITCH": "false",
            }),
        ):
            result = social_service.publicar_artigos_pendentes()

        self.assertEqual([item["artigo_id"] for item in result], [164])
        publicar.assert_called_once_with(164)

    def test_kill_switch_prevents_database_access(self):
        with (
            patch.object(social_service, "SessionLocal") as session,
            patch.dict(os.environ, {
                "LINKEDIN_ACCESS_TOKEN": "token-test",
                "LINKEDIN_PERSON_URN": "urn:li:person:123",
                "SOCIAL_KILL_SWITCH": "true",
            }),
        ):
            result = social_service.publicar_artigos_pendentes()

        session.assert_not_called()
        self.assertEqual(result[0]["status"], "pausado_kill_switch")


if __name__ == "__main__":
    unittest.main()
