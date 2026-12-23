-- Auditoria do ciclo de vida das capas dos artigos.
-- O slug é gravado antes de existir artigo_id, permitindo auditar falhas de geração.
CREATE TABLE IF NOT EXISTS public.imagem_auditoria (
    id BIGSERIAL PRIMARY KEY,
    artigo_id BIGINT,
    slug VARCHAR(200) NOT NULL,
    etapa VARCHAR(60) NOT NULL,
    estado VARCHAR(24) NOT NULL
        CHECK (estado IN ('iniciado', 'sucesso', 'fallback', 'erro', 'bloqueado')),
    detalhes JSONB NOT NULL DEFAULT '{}'::jsonb,
    criado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_imagem_auditoria_slug_data
    ON public.imagem_auditoria (slug, criado_em DESC);

CREATE INDEX IF NOT EXISTS idx_imagem_auditoria_estado_data
    ON public.imagem_auditoria (estado, criado_em DESC);

-- O agente usa dt_agent_rw: somente leitura e inserção, sem UPDATE/DELETE.
GRANT SELECT, INSERT ON TABLE public.imagem_auditoria TO dt_agent_rw;
GRANT USAGE, SELECT ON SEQUENCE public.imagem_auditoria_id_seq TO dt_agent_rw;
