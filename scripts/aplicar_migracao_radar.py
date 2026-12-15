"""Aplica as migrações versionadas do Radar Tech."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1]))
from config.database import engine


if engine is None:
    raise RuntimeError("DATABASE_URL não configurada")

with engine.begin() as connection:
    migrations = Path(__file__).parents[1] / "database" / "migrations"
    for filename in ("001_radar_tech.sql", "002_radar_social.sql"):
        connection.exec_driver_sql((migrations / filename).read_text(encoding="utf-8"))
print("Migrações do Radar Tech aplicadas.")
