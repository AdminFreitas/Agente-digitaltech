"""Aplica somente a migração versionada do Radar Tech."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1]))
from config.database import engine


if engine is None:
    raise RuntimeError("DATABASE_URL não configurada")

sql = (Path(__file__).parents[1] / "database" / "migrations" / "001_radar_tech.sql").read_text(encoding="utf-8")
with engine.begin() as connection:
    connection.exec_driver_sql(sql)
print("Migração do Radar Tech aplicada.")
