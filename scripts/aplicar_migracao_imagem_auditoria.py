"""Aplica a migration da auditoria de capas no banco configurado."""
from pathlib import Path

from sqlalchemy import text

from config.database import engine

if engine is None:
    raise RuntimeError("DATABASE_URL não configurada.")

migration = (
    Path(__file__).resolve().parents[1]
    / "database"
    / "migrations"
    / "008_imagem_auditoria.sql"
)
sql = migration.read_text(encoding="utf-8")

with engine.begin() as connection:
    current_user = connection.execute(text("SELECT current_user")).scalar_one()
    if current_user == "dt_agent_rw":
        raise RuntimeError(
            "A migration exige uma conexão administrativa/owner; "
            "dt_agent_rw não deve criar estruturas do banco."
        )
    for statement in sql.split(";"):
        statement = statement.strip()
        if statement:
            connection.exec_driver_sql(statement)

print("Migration 008_imagem_auditoria.sql aplicada.")
