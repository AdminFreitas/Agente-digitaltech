"""Aplica as migrações estruturais e compatíveis do Radar Tech.

A migration 003 é deliberadamente separada: altera privilégios e políticas RLS
e exige revisão/aplicação manual após validação do ambiente.
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1]))
from config.database import engine


if engine is None:
    raise RuntimeError("DATABASE_URL não configurada")

MIGRATIONS = (
    "001_radar_tech.sql",
    "002_radar_social.sql",
    "004_radar_constraints_reconciliation.sql",
)

with engine.begin() as connection:
    migrations = Path(__file__).parents[1] / "database" / "migrations"
    for filename in MIGRATIONS:
        sql = (migrations / filename).read_text(encoding="utf-8")
        connection.exec_driver_sql(sql)

print("Migrações estruturais do Radar Tech aplicadas.")
print("A migration 003 de privilégios/RLS permanece separada e não foi executada.")
