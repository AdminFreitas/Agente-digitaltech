import os
from urllib.parse import quote_plus, urlparse

from dotenv import load_dotenv
from fastapi import Depends, HTTPException, Request
from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker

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


# DATABASE_URL usa exclusivamente a credencial técnica do agente.
DATABASE_URL = _build_database_url()
engine = None
SessionLocal = None
Base = declarative_base()

if DATABASE_URL:
    engine = create_engine(DATABASE_URL, pool_pre_ping=True, future=True)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


# ADMIN_DATABASE_URL usa a credencial separada do painel. Não há fallback
# para DATABASE_URL: uma configuração ausente deve falhar fechada.
ADMIN_DATABASE_URL = os.getenv("ADMIN_DATABASE_URL")
if ADMIN_DATABASE_URL:
    admin_host = urlparse(ADMIN_DATABASE_URL).hostname or ""
    if "-pooler" in admin_host:
        raise RuntimeError(
            "ADMIN_DATABASE_URL deve usar a conexão direta do Neon, sem PgBouncer/pooler, "
            "para preservar o contexto de identidade usado pelas políticas RLS."
        )

admin_engine = None
AdminSessionLocal = None

if ADMIN_DATABASE_URL:
    admin_engine = create_engine(ADMIN_DATABASE_URL, pool_pre_ping=True, future=True)
    AdminSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=admin_engine)


def get_db():
    """Sessão técnica usada pelos pipelines e endpoints máquina-a-máquina."""
    if SessionLocal is None:
        raise RuntimeError(
            "Configuração do banco do agente ausente. Defina DATABASE_URL."
        )

    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_auth_db(request: Request):
    """Sessão autenticada; não implica permissão de editor ou administrador."""
    if AdminSessionLocal is None:
        raise HTTPException(
            status_code=503,
            detail="Banco administrativo não configurado.",
        )

    user_id = getattr(request.state, "neon_user_id", None)
    if not user_id:
        raise HTTPException(status_code=401, detail="Autenticação obrigatória.")

    # Fixar uma conexão física durante toda a requisição. Assim o GUC de
    # identidade persiste mesmo quando repositórios chamam db.commit().
    connection = admin_engine.connect()
    db = AdminSessionLocal(bind=connection)
    try:
        connection.execute(
            text("SELECT set_config('app.neon_user_id', :user_id, false)"),
            {"user_id": str(user_id)},
        )
        connection.commit()
        yield db
    finally:
        try:
            db.rollback()
            connection.execute(
                text("SELECT set_config('app.neon_user_id', '', false)")
            )
            connection.commit()
        except Exception:
            connection.rollback()
        db.close()
        connection.close()


def get_admin_db(db=Depends(get_auth_db)):
    """Sessão de painel restrita a perfis editor/admin via função RLS."""
    permitido = db.execute(
        text("SELECT public.dt_is_editor_or_admin()")
    ).scalar()
    if not permitido:
        raise HTTPException(
            status_code=403,
            detail="Perfil sem permissão para acessar o painel administrativo.",
        )
    yield db
