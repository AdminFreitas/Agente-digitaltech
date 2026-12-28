from config.database import _database_engine_options
from services.database_errors import classificar_erro_banco


def test_postgres_pool_uses_conservative_defaults(monkeypatch):
    for name in (
        "DB_POOL_SIZE", "DB_MAX_OVERFLOW", "DB_POOL_TIMEOUT",
        "DB_POOL_RECYCLE", "DB_CONNECT_TIMEOUT",
    ):
        monkeypatch.delenv(name, raising=False)

    options = _database_engine_options("postgresql+psycopg2://user:pass@localhost/db")

    assert options["pool_size"] == 2
    assert options["max_overflow"] == 0
    assert options["pool_timeout"] == 10
    assert options["pool_recycle"] == 300
    assert options["connect_args"] == {"connect_timeout": 10}
    assert options["pool_pre_ping"] is True
    assert options["pool_use_lifo"] is True


def test_pool_environment_values_are_bounded(monkeypatch):
    monkeypatch.setenv("DB_POOL_SIZE", "99")
    monkeypatch.setenv("DB_MAX_OVERFLOW", "-5")
    monkeypatch.setenv("DB_POOL_TIMEOUT", "0")
    monkeypatch.setenv("DB_POOL_RECYCLE", "1")
    monkeypatch.setenv("DB_CONNECT_TIMEOUT", "120")

    options = _database_engine_options("postgresql://user:pass@localhost/db")

    assert options["pool_size"] == 5
    assert options["max_overflow"] == 0
    assert options["pool_timeout"] == 1
    assert options["pool_recycle"] == 60
    assert options["connect_args"] == {"connect_timeout": 30}


def test_non_postgres_url_does_not_receive_psycopg_connect_args():
    options = _database_engine_options("sqlite:///./test.db")
    assert "connect_args" not in options


def test_neon_quota_error_is_classified_without_retry_policy():
    error = RuntimeError("Your account or project has exceeded the quota.")
    assert classificar_erro_banco(error) == "neon_quota_exceeded"


def test_postgres_connection_limit_is_classified():
    class PostgresError(Exception):
        sqlstate = "53300"

    assert classificar_erro_banco(PostgresError("too many connections")) == "database_connection_limit"


def test_unrelated_error_is_not_misclassified():
    assert classificar_erro_banco(RuntimeError("column does not exist")) is None
