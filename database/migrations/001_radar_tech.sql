CREATE TABLE IF NOT EXISTS public.radar_signals (
    id BIGSERIAL PRIMARY KEY,
    topic TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    source_type VARCHAR(40) NOT NULL,
    source_name TEXT NOT NULL,
    source_url TEXT NOT NULL,
    external_id TEXT NOT NULL DEFAULT '',
    observed_at TIMESTAMPTZ NOT NULL,
    period_start TIMESTAMPTZ NOT NULL,
    period_end TIMESTAMPTZ NOT NULL,
    metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
    raw JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT radar_signals_period_check CHECK (period_start <= period_end)
);

CREATE INDEX IF NOT EXISTS idx_radar_signals_topic_observed
    ON public.radar_signals (topic, observed_at DESC);
CREATE INDEX IF NOT EXISTS idx_radar_signals_external_id
    ON public.radar_signals (source_type, external_id);

-- Chaves idempotentes separadas: ID externo quando disponível; URL quando não.
CREATE UNIQUE INDEX IF NOT EXISTS uq_radar_signals_source_external_id
    ON public.radar_signals (source_type, external_id)
    WHERE external_id <> '';
CREATE UNIQUE INDEX IF NOT EXISTS uq_radar_signals_source_url_without_external_id
    ON public.radar_signals (source_type, source_url)
    WHERE external_id = '';

CREATE TABLE IF NOT EXISTS public.radar_updates (
    id BIGSERIAL PRIMARY KEY,
    topic TEXT NOT NULL,
    title TEXT NOT NULL,
    resumo TEXT NOT NULL DEFAULT '',
    descricao TEXT NOT NULL,
    categoria TEXT NOT NULL,
    classificacao VARCHAR(60) NOT NULL
        CHECK (classificacao IN (
            'sinal_emergente',
            'tendencia_identificada',
            'tendencia_em_crescimento',
            'tendencia_consolidada',
            'hipotese_em_observacao',
            'evidencia_insuficiente'
        )),
    justificativa_editorial TEXT NOT NULL,
    evidencias JSONB NOT NULL DEFAULT '[]'::jsonb,
    fontes JSONB NOT NULL DEFAULT '[]'::jsonb,
    data_atualizacao TIMESTAMPTZ NOT NULL,
    periodo_analisado JSONB NOT NULL DEFAULT '{}'::jsonb,
    indicadores JSONB NOT NULL DEFAULT '{}'::jsonb,
    limitacoes JSONB NOT NULL DEFAULT '[]'::jsonb,
    verificacao_factual JSONB NOT NULL DEFAULT '{}'::jsonb,
    status VARCHAR(30) NOT NULL DEFAULT 'rascunho'
        CHECK (status IN ('rascunho', 'aprovado', 'erro_verificacao', 'rejeitado')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_radar_updates_topic_created
    ON public.radar_updates (topic, created_at DESC);
