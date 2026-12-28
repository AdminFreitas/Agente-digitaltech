import logging
import os
from urllib.parse import quote_plus
from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import declarative_base, sessionmaker
from dotenv import load_dotenv
from services.database_errors import classificar_erro_banco

logger = logging.getLogger("digitaltech.database")


def _registrar_falha_banco(exception_context) -> None:
    """Registra a categoria de falha sem ocultar nem repetir a exceção original."""
    erro = exception_context.original_exception
    categoria = classificar_erro_banco(erro)
    if categoria:
        logger.error(
            "database_failure_class=%s github_run_id=%s workflow=%s",
            categoria,
            os.getenv("GITHUB_RUN_ID", "local"),
            os.getenv("GITHUB_WORKFLOW", "indefinido"),
        )


if os.getenv("SKIP_DOTENV", "").lower() not in {"1", "true", "yes"}:
    load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "..", ".env"), override=False)


def _build_database_url():
    database_url = os.getenv("DATABASE_URL")
    if database_url:
        return database_url

    db_name = os.getenv("DB_NAME") or os.getenv("POSTGRES_DB")
    db_user = os.getenv("DB_USER") or os.getenv("POSTGRES_USER")
    db_password = os.getenv("DB_PASSWORD") or os.getenv("POSTGRES_PASSWORD")
    db_host = os.getenv("DB_HOST", "localhost")
    db_port = os.getenv("DB_PORT", "5432")

    if not all([db_name, db_user, db_password]):
        return None

    return f"postgresql+psycopg2://{quote_plus(db_user)}:{quote_plus(db_password)}@{db_host}:{db_port}/{db_name}"


def _int_env(name: str, default: int, minimum: int, maximum: int) -> int:
    """Lê um inteiro de ambiente e aplica limites seguros para o pool."""
    try:
        value = int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default
    return max(minimum, min(value, maximum))


def _database_engine_options(database_url: str) -> dict:
    """Opções conservadoras para limitar conexões e evitar conexões ociosas longas."""
    options = {"pool_pre_ping": True, "future": True}
    if make_url(database_url).drivername.startswith("postgresql"):
        options.update({
            "pool_size": _int_env("DB_POOL_SIZE", 2, 1, 5),
            "max_overflow": _int_env("DB_MAX_OVERFLOW", 0, 0, 2),
            "pool_timeout": _int_env("DB_POOL_TIMEOUT", 10, 1, 30),
            "pool_recycle": _int_env("DB_POOL_RECYCLE", 300, 60, 1800),
            "pool_use_lifo": True,
            "connect_args": {
                "connect_timeout": _int_env("DB_CONNECT_TIMEOUT", 10, 3, 30)
            },
        })
    return options


DATABASE_URL = _build_database_url()
engine = None
SessionLocal = None
Base = declarative_base()

if DATABASE_URL:
    engine = create_engine(DATABASE_URL, **_database_engine_options(DATABASE_URL))
    event.listen(engine, "handle_error", _registrar_falha_banco)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    """Gerador de sessão do banco — usado como dependência no FastAPI."""
    if SessionLocal is None:
        raise RuntimeError(
            "Configuração de banco ausente. Defina DATABASE_URL ou DB_NAME/DB_USER/DB_PASSWORD."
        )

    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
