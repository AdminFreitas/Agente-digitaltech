"""Contratos de segurança das migrations e preservação de publicação."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class SecurityMigrationContractTests(unittest.TestCase):
    def test_security_migrations_follow_existing_radar_sequence(self):
        migrations = ROOT / "database" / "migrations"
        names = {p.name for p in migrations.glob("*.sql")}
        self.assertIn("003_radar_agent_least_privilege.sql", names)
        self.assertIn("004_radar_constraints_reconciliation.sql", names)
        self.assertIn("005_neon_auth_security_hardening.sql", names)
        self.assertIn("006_neon_auth_least_privilege.sql", names)
        self.assertNotIn("003_security_hardening.sql", names)
        self.assertNotIn("004_security_least_privilege.sql", names)

    def test_security_migration_does_not_restore_broad_radar_agent_access(self):
        sql = (ROOT / "database/migrations/005_neon_auth_security_hardening.sql").read_text(encoding="utf-8")
        self.assertIn("GRANT SELECT, INSERT ON public.radar_signals, public.radar_updates TO dt_agent_rw", sql)
        self.assertIn("GRANT SELECT, INSERT, UPDATE ON public.radar_social_publications TO dt_agent_rw", sql)
        self.assertNotIn("FOR ALL TO dt_agent_rw", sql[sql.index("DROP POLICY IF EXISTS dt_site_read_approved"):sql.index("DROP POLICY IF EXISTS dt_agent_all ON public.social_redes")])

    def test_linkedin_manual_workflow_is_preserved(self):
        workflow = ROOT / ".github/workflows/publicar-linkedin-manual.yml"
        self.assertTrue(workflow.is_file())
        content = workflow.read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", content)
        self.assertIn("LINKEDIN_ACCESS_TOKEN", content)


if __name__ == "__main__":
    unittest.main()
