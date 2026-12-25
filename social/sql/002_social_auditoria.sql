-- 002_social_auditoria.sql
-- Complementa instalações existentes do modelo multi-rede sem alterar registros.
CREATE TABLE IF NOT EXISTS public.social_auditoria (
    id BIGSERIAL PRIMARY KEY,
    ocorrido_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    rede_id SMALLINT REFERENCES public.social_redes(id),
    publicacao_id BIGINT REFERENCES public.social_publicacoes(id) ON DELETE SET NULL,
    evento VARCHAR(40) NOT NULL,
    detalhe JSONB
);

CREATE INDEX IF NOT EXISTS ix_social_auditoria_rede_data
    ON public.social_auditoria (rede_id, ocorrido_em DESC);

CREATE INDEX IF NOT EXISTS ix_social_auditoria_publicacao
    ON public.social_auditoria (publicacao_id, ocorrido_em DESC);
