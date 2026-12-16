from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = ROOT / "database" / "migrations"


class RadarMigrationContractTests(unittest.TestCase):
    def test_fresh_install_migrations_match_production_constraints(self):
        radar = (MIGRATIONS / "001_radar_tech.sql").read_text(encoding="utf-8")
        social = (MIGRATIONS / "002_radar_social.sql").read_text(encoding="utf-8")

        self.assertIn("CHECK (period_start <= period_end)", radar)
        reconciliation = (MIGRATIONS / "004_radar_constraints_reconciliation.sql").read_text(encoding="utf-8")
        self.assertIn("uq_radar_signals_source_external_id", reconciliation)
        self.assertIn("external_id <>", reconciliation)
        self.assertIn("uq_radar_signals_source_url_without_external_id", reconciliation)
        self.assertIn("external_id =", reconciliation)
        for value in (
            "sinal_emergente",
            "tendencia_identificada",
            "tendencia_em_crescimento",
            "tendencia_consolidada",
            "hipotese_em_observacao",
            "evidencia_insuficiente",
        ):
            self.assertIn(value, radar)
        for value in ("rascunho", "aprovado", "erro_verificacao", "rejeitado"):
            self.assertIn(value, radar)
        self.assertIn("CONSTRAINT radar_social_attempts_nonnegative_check CHECK (attempts >= 0)", social)

    def test_reconciliation_migration_is_idempotent_and_checks_definitions(self):
        sql = (MIGRATIONS / "004_radar_constraints_reconciliation.sql").read_text(encoding="utf-8")
        self.assertIn("NOT VALID", sql)
        self.assertIn("VALIDATE CONSTRAINT", sql)
        self.assertIn("pg_get_constraintdef", sql)
        self.assertIn("con.conrelid", sql)
        self.assertIn("con.contype = 'c'", sql)
        self.assertIn("ORDER BY con.convalidated DESC", sql)
        self.assertIn("VALIDATE CONSTRAINT %I", sql)
        self.assertIn("pg_get_indexdef", sql)
        self.assertIn("pg_get_expr", sql)
        self.assertIn("CREATE UNIQUE INDEX", sql)

    def test_security_migration_checks_json_types_before_array_length(self):
        sql = (MIGRATIONS / "003_radar_agent_least_privilege.sql").read_text(encoding="utf-8")
        self.assertIn("jsonb_typeof(COALESCE(evidencias, '[]'::jsonb)) = 'array'", sql)
        self.assertIn("jsonb_typeof(COALESCE(fontes, '[]'::jsonb)) = 'array'", sql)
        self.assertIn("CASE", sql)
        self.assertIn("jsonb_array_length", sql)

    def test_standard_migration_runner_does_not_apply_security_policy_automatically(self):
        runner = (ROOT / "scripts" / "aplicar_migracao_radar.py").read_text(encoding="utf-8")
        self.assertIn("004_radar_constraints_reconciliation.sql", runner)
        self.assertNotIn('"003_radar_agent_least_privilege.sql",', runner)


if __name__ == "__main__":
    unittest.main()
