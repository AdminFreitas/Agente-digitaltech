"""PostgreSQL integration tests for automatic publication integrity.

Runs only against the disposable PostgreSQL service in GitHub Actions.
It never uses DATABASE_URL or the production Neon database.
"""
from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from repositories.artigo_repository import ArtigoRepository
from services.automatic_publication import vincular_conteudo


DATABASE_URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    not DATABASE_URL,
    reason="TEST_DATABASE_URL ausente; requer PostgreSQL isolado.",
)


@pytest.fixture
def postgres_schema():
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    schema = "test_pub_" + uuid.uuid4().hex[:12]
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    connection = engine.connect()
    connection.execute(text(f'SET search_path TO "{schema}", public'))
    connection.commit()
    try:
        connection.execute(text("""
            CREATE TABLE artigos (
                id BIGSERIAL PRIMARY KEY,
                titulo TEXT NOT NULL,
                slug VARCHAR(255) NOT NULL UNIQUE,
                resumo TEXT NOT NULL,
                conteudo_md TEXT NOT NULL,
                conteudo_html TEXT NOT NULL,
                categoria_id BIGINT NOT NULL,
                autor_id BIGINT NOT NULL,
                status VARCHAR(20) NOT NULL,
                tempo_leitura INTEGER NOT NULL,
                imagem_url TEXT,
                imagem_autor TEXT,
                imagem_link TEXT,
                imagem_fonte TEXT,
                imagem_query TEXT,
                imagem_alt TEXT,
                meta_title TEXT,
                meta_description TEXT,
                subtitulo TEXT,
                fontes JSONB,
                evidencias JSONB,
                editoria_destaque BOOLEAN,
                data_publicacao TIMESTAMPTZ,
                atualizado_em TIMESTAMPTZ
            )
        """))
        connection.execute(text("""
            CREATE TABLE automatic_publication_runs (
                id BIGSERIAL PRIMARY KEY,
                content_type VARCHAR(24) NOT NULL,
                slug VARCHAR(255) NOT NULL,
                content_id BIGINT,
                status VARCHAR(20) NOT NULL DEFAULT 'pending',
                attempts INTEGER NOT NULL DEFAULT 0,
                last_error TEXT,
                lease_until TIMESTAMPTZ,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                published_at TIMESTAMPTZ,
                UNIQUE (content_type, slug)
            )
        """))
        connection.execute(text("""
            CREATE UNIQUE INDEX automatic_publication_runs_articles_slug_uidx
            ON automatic_publication_runs (slug)
            WHERE content_type IN ('artigo', 'investigacao')
        """))
        connection.commit()
        yield connection
    finally:
        connection.close()
        with engine.begin() as cleanup:
            cleanup.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        engine.dispose()


def test_colisao_de_slug_preserva_artigo_publicado_no_postgresql(postgres_schema):
    connection = postgres_schema
    connection.execute(text("""
        INSERT INTO artigos (
            titulo, slug, resumo, conteudo_md, conteudo_html,
            categoria_id, autor_id, status, tempo_leitura,
            imagem_url, imagem_autor, imagem_link, imagem_fonte, imagem_query,
            imagem_alt, meta_title, meta_description, subtitulo,
            fontes, evidencias, editoria_destaque
        ) VALUES (
            'Artigo original', 'slug-ja-publicado', 'Resumo original',
            'Corpo original', '<p>Corpo original</p>', 1, 2, 'publicado', 4,
            'https://cdn.example/original.jpg', 'Autor original',
            'https://origem.example/artigo', 'Fonte original', 'Consulta original',
            'Capa original', 'SEO original', 'Descrição SEO original',
            'Subtítulo original', '[{"url":"https://origem.example"}]'::jsonb,
            '[{"hash":"original"}]'::jsonb, false
        )
    """))
    connection.commit()

    session = Session(bind=connection)
    try:
        with pytest.raises(IntegrityError):
            ArtigoRepository(session).salvar_investigacao(
                slug="slug-ja-publicado",
                titulo="Investigação conflitante",
                categoria_id=2,
                resumo="Resumo substituto",
                conteudo_markdown="Corpo substituto",
                subtitulo="Subtítulo novo",
                fontes=[{"url": "https://fonte.example/primary"}],
                evidencias=[{"url": "https://fonte.example/primary", "hash": "abc"}],
                editoria_destaque=True,
                imagem_url="https://cdn.example/new.jpg",
                imagem_alt="Capa nova",
            )

        original = session.execute(text("""
            SELECT titulo, resumo, conteudo_md, conteudo_html, categoria_id,
                   status, tempo_leitura, imagem_url, imagem_autor, imagem_link,
                   imagem_fonte, imagem_query, imagem_alt, meta_title,
                   meta_description, subtitulo, fontes::text, evidencias::text,
                   editoria_destaque
            FROM artigos WHERE slug = 'slug-ja-publicado'
        """)).one()
        assert tuple(original) == (
            "Artigo original",
            "Resumo original",
            "Corpo original",
            "<p>Corpo original</p>",
            1,
            "publicado",
            4,
            "https://cdn.example/original.jpg",
            "Autor original",
            "https://origem.example/artigo",
            "Fonte original",
            "Consulta original",
            "Capa original",
            "SEO original",
            "Descrição SEO original",
            "Subtítulo original",
            '[{"url": "https://origem.example"}]',
            '[{"hash": "original"}]',
            False,
        )
    finally:
        session.close()


def test_vinculo_journal_reserva_execucao_antes_da_publicacao(postgres_schema):
    connection = postgres_schema
    connection.execute(text("""
        INSERT INTO automatic_publication_runs (content_type, slug)
        VALUES ('artigo', 'artigo-com-reserva')
    """))
    connection.commit()
    run_id = connection.execute(text("""
        SELECT id FROM automatic_publication_runs
        WHERE slug = 'artigo-com-reserva'
    """)).scalar_one()

    session = Session(bind=connection)
    try:
        vincular_conteudo(session, run_id, 501)
        session.commit()
        row = session.execute(text("""
            SELECT content_id, status, attempts, lease_until > NOW()
            FROM automatic_publication_runs WHERE id = :id
        """), {"id": run_id}).one()
        assert row.content_id == 501
        assert row.status == "processing"
        assert row.attempts == 1
        assert row[3] is True
    finally:
        session.close()



def test_migration_008_aplica_unicidade_parcial_e_permissao_da_sequencia():
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    migration_sql = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "008_automatic_publication_runs.sql"
    ).read_text(encoding="utf-8")
    try:
        with engine.begin() as connection:
            # O teste roda em um banco PostgreSQL descartável; recria a role
            # para que privilégios preexistentes não mascarem grants ausentes.
            connection.exec_driver_sql("DROP ROLE IF EXISTS dt_agent_rw")
            connection.exec_driver_sql("CREATE ROLE dt_agent_rw")
            connection.exec_driver_sql(migration_sql)

            index_exists = connection.execute(text("""
                SELECT EXISTS (
                    SELECT 1
                    FROM pg_index i
                    JOIN pg_class idx ON idx.oid = i.indexrelid
                    JOIN pg_namespace ns ON ns.oid = idx.relnamespace
                    WHERE ns.nspname = 'public'
                      AND idx.relname = 'automatic_publication_runs_articles_slug_uidx'
                      AND i.indpred IS NOT NULL
                )
            """)).scalar_one()
            sequence_usage = connection.execute(text("""
                SELECT has_sequence_privilege(
                    'dt_agent_rw',
                    'public.automatic_publication_runs_id_seq',
                    'USAGE'
                )
            """)).scalar_one()
            sequence_select = connection.execute(text("""
                SELECT has_sequence_privilege(
                    'dt_agent_rw',
                    'public.automatic_publication_runs_id_seq',
                    'SELECT'
                )
            """)).scalar_one()
            table_privileges = connection.execute(text("""
                SELECT
                    has_table_privilege(
                        'dt_agent_rw',
                        'public.automatic_publication_runs',
                        'SELECT'
                    ),
                    has_table_privilege(
                        'dt_agent_rw',
                        'public.automatic_publication_runs',
                        'INSERT'
                    ),
                    has_table_privilege(
                        'dt_agent_rw',
                        'public.automatic_publication_runs',
                        'UPDATE'
                    )
            """)).one()
            assert index_exists is True
            assert sequence_usage is True
            assert sequence_select is True
            assert tuple(table_privileges) == (True, True, True)

            # Além de consultar os ACLs, executa as três operações como a role
            # usada pelo agente; o INSERT também valida USAGE na sequência.
            connection.exec_driver_sql("SET LOCAL ROLE dt_agent_rw")
            test_id = connection.execute(text("""
                INSERT INTO public.automatic_publication_runs (content_type, slug)
                VALUES ('artigo', 'slug-permissoes-role')
                RETURNING id
            """)).scalar_one()
            selected_slug = connection.execute(text("""
                SELECT slug
                FROM public.automatic_publication_runs
                WHERE id = :id
            """), {"id": test_id}).scalar_one()
            assert selected_slug == "slug-permissoes-role"
            updated_rows = connection.execute(text("""
                UPDATE public.automatic_publication_runs
                SET status = 'processing', attempts = 1
                WHERE id = :id
            """), {"id": test_id}).rowcount
            assert updated_rows == 1
            connection.exec_driver_sql("RESET ROLE")

            connection.execute(text("""
                INSERT INTO public.automatic_publication_runs (content_type, slug)
                VALUES ('artigo', 'slug-global-unico')
            """))
            with pytest.raises(IntegrityError):
                with connection.begin_nested():
                    connection.execute(text("""
                        INSERT INTO public.automatic_publication_runs (content_type, slug)
                        VALUES ('investigacao', 'slug-global-unico')
                    """))
            # Notícias usam outra tabela e podem compartilhar slug com artigos.
            connection.execute(text("""
                INSERT INTO public.automatic_publication_runs (content_type, slug)
                VALUES ('noticia', 'slug-global-unico')
            """))
    finally:
        with engine.begin() as cleanup:
            cleanup.execute(text(
                "DROP TABLE IF EXISTS public.automatic_publication_runs CASCADE"
            ))
            cleanup.execute(text("DROP ROLE IF EXISTS dt_agent_rw"))
        engine.dispose()
