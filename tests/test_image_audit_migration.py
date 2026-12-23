import unittest
from pathlib import Path


class ImageAuditMigrationTests(unittest.TestCase):
    def test_migration_creates_append_only_audit_table_and_indexes(self):
        path = Path(__file__).resolve().parents[1] / "database" / "migrations" / "008_imagem_auditoria.sql"
        sql = path.read_text(encoding="utf-8").lower()

        self.assertIn("create table if not exists public.imagem_auditoria", sql)
        self.assertIn("artigo_id bigint", sql)
        self.assertIn("etapa varchar(60)", sql)
        self.assertIn("slug varchar(200)", sql)
        self.assertIn("estado varchar(24)", sql)
        self.assertIn("detalhes jsonb", sql)
        self.assertIn("idx_imagem_auditoria_slug_data", sql)
        self.assertIn("idx_imagem_auditoria_estado_data", sql)
        self.assertIn("grant select, insert on table public.imagem_auditoria to dt_agent_rw", sql)
        self.assertIn("grant usage, select on sequence public.imagem_auditoria_id_seq to dt_agent_rw", sql)
        self.assertNotIn("drop table", sql)
        self.assertNotIn("truncate", sql)


if __name__ == "__main__":
    unittest.main()
