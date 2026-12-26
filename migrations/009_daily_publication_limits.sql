-- Cotas diárias transacionais para os fluxos automáticos do DigitalTech.
-- Aplicação manual/planejada: não executar automaticamente em produção.
CREATE TABLE IF NOT EXISTS public.daily_publication_reservations (
    id BIGSERIAL PRIMARY KEY,
    channel VARCHAR(16) NOT NULL
        CHECK (channel IN ('site', 'linkedin')),
    category VARCHAR(24) NOT NULL
        CHECK (category IN ('noticia', 'artigo', 'investigacao', 'radar', 'social')),
    local_date DATE NOT NULL,
    reservation_key VARCHAR(255) NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'reserved'
        CHECK (status IN ('reserved', 'published', 'uncertain', 'released')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    published_at TIMESTAMPTZ,
    UNIQUE (channel, category, local_date, reservation_key)
);

CREATE INDEX IF NOT EXISTS idx_daily_publication_reservations_count
    ON public.daily_publication_reservations (channel, category, local_date, status);

CREATE INDEX IF NOT EXISTS idx_daily_publication_reservations_linkedin
    ON public.daily_publication_reservations (channel, local_date, status)
    WHERE channel = 'linkedin';

DO $grant$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dt_agent_rw') THEN
        GRANT SELECT, INSERT, UPDATE
            ON TABLE public.daily_publication_reservations
            TO dt_agent_rw;
        GRANT USAGE, SELECT
            ON SEQUENCE public.daily_publication_reservations_id_seq
            TO dt_agent_rw;
    END IF;
END;
$grant$;
