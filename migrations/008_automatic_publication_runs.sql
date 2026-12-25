-- Controle durável das publicações criadas pelos pipelines automáticos.
-- Não referencia artigos/notícias por FK para manter o histórico mesmo após exclusões.
CREATE TABLE IF NOT EXISTS public.automatic_publication_runs (
    id BIGSERIAL PRIMARY KEY,
    content_type VARCHAR(24) NOT NULL
        CHECK (content_type IN ('artigo', 'noticia', 'investigacao')),
    slug VARCHAR(255) NOT NULL,
    content_id BIGINT,
    status VARCHAR(20) NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'processing', 'published', 'failed')),
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    last_error TEXT,
    lease_until TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    published_at TIMESTAMPTZ
);

ALTER TABLE public.automatic_publication_runs
    DROP CONSTRAINT IF EXISTS automatic_publication_runs_type_slug_unique;
ALTER TABLE public.automatic_publication_runs
    DROP CONSTRAINT IF EXISTS automatic_publication_runs_slug_unique;
DROP INDEX IF EXISTS public.automatic_publication_runs_slug_uidx;

-- A chave composta preserva idempotência por tipo; o índice parcial impede
-- colisões entre artigo e investigação, que compartilham public.artigos.slug.
CREATE UNIQUE INDEX IF NOT EXISTS automatic_publication_runs_type_slug_uidx
    ON public.automatic_publication_runs (content_type, slug);

CREATE UNIQUE INDEX IF NOT EXISTS automatic_publication_runs_articles_slug_uidx
    ON public.automatic_publication_runs (slug)
    WHERE content_type IN ('artigo', 'investigacao');

DO $grant$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dt_agent_rw') THEN
        GRANT SELECT, INSERT, UPDATE
            ON TABLE public.automatic_publication_runs
            TO dt_agent_rw;
        GRANT USAGE, SELECT
            ON SEQUENCE public.automatic_publication_runs_id_seq
            TO dt_agent_rw;
    END IF;
END;
$grant$;

CREATE INDEX IF NOT EXISTS idx_automatic_publication_runs_recovery
    ON public.automatic_publication_runs (content_type, status, lease_until)
    WHERE status IN ('pending', 'processing');

CREATE INDEX IF NOT EXISTS idx_automatic_publication_runs_content
    ON public.automatic_publication_runs (content_type, content_id);
