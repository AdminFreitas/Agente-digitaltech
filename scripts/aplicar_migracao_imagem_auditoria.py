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
    connection.execute(text(sql))

print("Migration 008_imagem_auditoria.sql aplicada.")
