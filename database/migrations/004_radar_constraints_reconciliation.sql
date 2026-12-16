-- Reconcilia instalações já existentes com o contrato estrutural do Radar.
-- A migration é idempotente e valida definições, não apenas nomes.
BEGIN;

DO $$
DECLARE
    v_def TEXT;
BEGIN
    SELECT pg_get_constraintdef(oid) INTO v_def
    FROM pg_constraint
    WHERE conrelid = 'public.radar_signals'::regclass
      AND conname = 'radar_signals_period_check';

    IF v_def IS NULL THEN
        ALTER TABLE public.radar_signals
            ADD CONSTRAINT radar_signals_period_check
            CHECK (period_start <= period_end) NOT VALID;
    ELSIF NOT (
        lower(v_def) LIKE '%period_start%'
        AND lower(v_def) LIKE '%period_end%'
        AND v_def LIKE '%<=%'
    ) THEN
        RAISE EXCEPTION 'Constraint radar_signals_period_check existe com definição divergente: %', v_def;
    END IF;

    SELECT pg_get_constraintdef(oid) INTO v_def
    FROM pg_constraint
    WHERE conrelid = 'public.radar_updates'::regclass
      AND conname = 'radar_updates_classificacao_check';

    IF v_def IS NULL THEN
        ALTER TABLE public.radar_updates
            ADD CONSTRAINT radar_updates_classificacao_check
            CHECK (classificacao IN (
                'sinal_emergente',
                'tendencia_identificada',
                'tendencia_em_crescimento',
                'tendencia_consolidada',
                'hipotese_em_observacao',
                'evidencia_insuficiente'
            )) NOT VALID;
    ELSIF NOT (
        lower(v_def) LIKE '%classificacao%'
        AND lower(v_def) LIKE '%sinal_emergente%'
        AND lower(v_def) LIKE '%tendencia_identificada%'
        AND lower(v_def) LIKE '%tendencia_em_crescimento%'
        AND lower(v_def) LIKE '%tendencia_consolidada%'
        AND lower(v_def) LIKE '%hipotese_em_observacao%'
        AND lower(v_def) LIKE '%evidencia_insuficiente%'
    ) THEN
        RAISE EXCEPTION 'Constraint radar_updates_classificacao_check existe com definição divergente: %', v_def;
    END IF;

    SELECT pg_get_constraintdef(oid) INTO v_def
    FROM pg_constraint
    WHERE conrelid = 'public.radar_updates'::regclass
      AND conname = 'radar_updates_status_check';

    IF v_def IS NULL THEN
        ALTER TABLE public.radar_updates
            ADD CONSTRAINT radar_updates_status_check
            CHECK (status IN ('rascunho', 'aprovado', 'erro_verificacao', 'rejeitado')) NOT VALID;
    ELSIF NOT (
        lower(v_def) LIKE '%status%'
        AND lower(v_def) LIKE '%rascunho%'
        AND lower(v_def) LIKE '%aprovado%'
        AND lower(v_def) LIKE '%erro_verificacao%'
        AND lower(v_def) LIKE '%rejeitado%'
    ) THEN
        RAISE EXCEPTION 'Constraint radar_updates_status_check existe com definição divergente: %', v_def;
    END IF;

    SELECT pg_get_constraintdef(oid) INTO v_def
    FROM pg_constraint
    WHERE conrelid = 'public.radar_social_publications'::regclass
      AND conname = 'radar_social_attempts_nonnegative_check';

    IF v_def IS NULL THEN
        ALTER TABLE public.radar_social_publications
            ADD CONSTRAINT radar_social_attempts_nonnegative_check
            CHECK (attempts >= 0) NOT VALID;
    ELSIF NOT (
        lower(v_def) LIKE '%attempts%'
        AND v_def LIKE '%>=%'
        AND v_def LIKE '%0%'
    ) THEN
        RAISE EXCEPTION 'Constraint radar_social_attempts_nonnegative_check existe com definição divergente: %', v_def;
    END IF;
END
$$;

-- Valida as constraints adicionadas sem recriar as que já existem.
ALTER TABLE public.radar_signals
    VALIDATE CONSTRAINT radar_signals_period_check;
ALTER TABLE public.radar_updates
    VALIDATE CONSTRAINT radar_updates_classificacao_check;
ALTER TABLE public.radar_updates
    VALIDATE CONSTRAINT radar_updates_status_check;
ALTER TABLE public.radar_social_publications
    VALIDATE CONSTRAINT radar_social_attempts_nonnegative_check;

DO $$
DECLARE
    v_unique BOOLEAN;
    v_index_def TEXT;
    v_predicate TEXT;
BEGIN
    -- Unicidade por ID externo, quando informado.
    IF to_regclass('public.uq_radar_signals_source_external_id') IS NOT NULL THEN
        SELECT i.indisunique, pg_get_indexdef(i.indexrelid), pg_get_expr(i.indpred, i.indrelid)
          INTO v_unique, v_index_def, v_predicate
        FROM pg_index i
        WHERE i.indexrelid = to_regclass('public.uq_radar_signals_source_external_id');

        IF NOT v_unique
           OR lower(v_index_def) NOT LIKE '%(source_type, external_id)%'
           OR lower(coalesce(v_predicate, '')) NOT LIKE '%external_id <>%' THEN
            RAISE EXCEPTION 'Índice uq_radar_signals_source_external_id existe com definição divergente: %', v_index_def;
        END IF;
    ELSIF NOT EXISTS (
        SELECT 1 FROM pg_index i
        WHERE i.indrelid = 'public.radar_signals'::regclass
          AND i.indisunique
          AND lower(pg_get_indexdef(i.indexrelid)) LIKE '%(source_type, external_id)%'
          AND lower(coalesce(pg_get_expr(i.indpred, i.indrelid), '')) LIKE '%external_id <>%'
    ) THEN
        CREATE UNIQUE INDEX uq_radar_signals_source_external_id
            ON public.radar_signals (source_type, external_id)
            WHERE external_id <> '';
    END IF;

    -- Unicidade por URL somente quando não há ID externo.
    IF to_regclass('public.uq_radar_signals_source_url_without_external_id') IS NOT NULL THEN
        SELECT i.indisunique, pg_get_indexdef(i.indexrelid), pg_get_expr(i.indpred, i.indrelid)
          INTO v_unique, v_index_def, v_predicate
        FROM pg_index i
        WHERE i.indexrelid = to_regclass('public.uq_radar_signals_source_url_without_external_id');

        IF NOT v_unique
           OR lower(v_index_def) NOT LIKE '%(source_type, source_url)%'
           OR lower(coalesce(v_predicate, '')) NOT LIKE '%external_id =%' THEN
            RAISE EXCEPTION 'Índice uq_radar_signals_source_url_without_external_id existe com definição divergente: %', v_index_def;
        END IF;
    ELSIF NOT EXISTS (
        SELECT 1 FROM pg_index i
        WHERE i.indrelid = 'public.radar_signals'::regclass
          AND i.indisunique
          AND lower(pg_get_indexdef(i.indexrelid)) LIKE '%(source_type, source_url)%'
          AND lower(coalesce(pg_get_expr(i.indpred, i.indrelid), '')) LIKE '%external_id =%'
    ) THEN
        CREATE UNIQUE INDEX uq_radar_signals_source_url_without_external_id
            ON public.radar_signals (source_type, source_url)
            WHERE external_id = '';
    END IF;
END
$$;

COMMIT;
