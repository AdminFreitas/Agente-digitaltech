-- Reconcilia instalações existentes sem duplicar constraints equivalentes.
-- A detecção usa a definição semântica em pg_constraint, não só o nome.
DO $$
DECLARE
    v_name TEXT;
    v_validated BOOLEAN;
    v_def TEXT;
BEGIN
    -- Intervalo temporal dos sinais.
    SELECT con.conname, con.convalidated, pg_get_constraintdef(con.oid)
      INTO v_name, v_validated, v_def
    FROM pg_constraint con
    WHERE con.conrelid = 'public.radar_signals'::regclass
      AND con.contype = 'c'
      AND lower(pg_get_constraintdef(con.oid)) LIKE '%period_start%'
      AND lower(pg_get_constraintdef(con.oid)) LIKE '%period_end%'
      AND pg_get_constraintdef(con.oid) LIKE '%<=%'
    ORDER BY con.convalidated DESC
    LIMIT 1;

    IF v_name IS NULL THEN
        ALTER TABLE public.radar_signals
            ADD CONSTRAINT radar_signals_period_check
            CHECK (period_start <= period_end) NOT VALID;
        v_name := 'radar_signals_period_check';
        v_validated := false;
    END IF;
    IF NOT v_validated THEN
        EXECUTE format('ALTER TABLE public.radar_signals VALIDATE CONSTRAINT %I', v_name);
    END IF;

    -- Domínio permitido para classificação.
    v_name := NULL;
    v_validated := NULL;
    SELECT con.conname, con.convalidated, pg_get_constraintdef(con.oid)
      INTO v_name, v_validated, v_def
    FROM pg_constraint con
    WHERE con.conrelid = 'public.radar_updates'::regclass
      AND con.contype = 'c'
      AND lower(pg_get_constraintdef(con.oid)) LIKE '%classificacao%'
      AND pg_get_constraintdef(con.oid) LIKE '%sinal_emergente%'
      AND pg_get_constraintdef(con.oid) LIKE '%tendencia_identificada%'
      AND pg_get_constraintdef(con.oid) LIKE '%tendencia_em_crescimento%'
      AND pg_get_constraintdef(con.oid) LIKE '%tendencia_consolidada%'
      AND pg_get_constraintdef(con.oid) LIKE '%hipotese_em_observacao%'
      AND pg_get_constraintdef(con.oid) LIKE '%evidencia_insuficiente%'
    ORDER BY con.convalidated DESC
    LIMIT 1;

    IF v_name IS NULL THEN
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
        v_name := 'radar_updates_classificacao_check';
        v_validated := false;
    END IF;
    IF NOT v_validated THEN
        EXECUTE format('ALTER TABLE public.radar_updates VALIDATE CONSTRAINT %I', v_name);
    END IF;

    -- Domínio permitido para status editorial.
    v_name := NULL;
    v_validated := NULL;
    SELECT con.conname, con.convalidated, pg_get_constraintdef(con.oid)
      INTO v_name, v_validated, v_def
    FROM pg_constraint con
    WHERE con.conrelid = 'public.radar_updates'::regclass
      AND con.contype = 'c'
      AND lower(pg_get_constraintdef(con.oid)) LIKE '%status%'
      AND pg_get_constraintdef(con.oid) LIKE '%rascunho%'
      AND pg_get_constraintdef(con.oid) LIKE '%aprovado%'
      AND pg_get_constraintdef(con.oid) LIKE '%erro_verificacao%'
      AND pg_get_constraintdef(con.oid) LIKE '%rejeitado%'
    ORDER BY con.convalidated DESC
    LIMIT 1;

    IF v_name IS NULL THEN
        ALTER TABLE public.radar_updates
            ADD CONSTRAINT radar_updates_status_check
            CHECK (status IN ('rascunho', 'aprovado', 'erro_verificacao', 'rejeitado')) NOT VALID;
        v_name := 'radar_updates_status_check';
        v_validated := false;
    END IF;
    IF NOT v_validated THEN
        EXECUTE format('ALTER TABLE public.radar_updates VALIDATE CONSTRAINT %I', v_name);
    END IF;

    -- Contador de tentativas da fila social.
    v_name := NULL;
    v_validated := NULL;
    SELECT con.conname, con.convalidated, pg_get_constraintdef(con.oid)
      INTO v_name, v_validated, v_def
    FROM pg_constraint con
    WHERE con.conrelid = 'public.radar_social_publications'::regclass
      AND con.contype = 'c'
      AND lower(pg_get_constraintdef(con.oid)) LIKE '%attempts%'
      AND pg_get_constraintdef(con.oid) LIKE '%>=%'
      AND pg_get_constraintdef(con.oid) LIKE '%0%'
    ORDER BY con.convalidated DESC
    LIMIT 1;

    IF v_name IS NULL THEN
        ALTER TABLE public.radar_social_publications
            ADD CONSTRAINT radar_social_attempts_nonnegative_check
            CHECK (attempts >= 0) NOT VALID;
        v_name := 'radar_social_attempts_nonnegative_check';
        v_validated := false;
    END IF;
    IF NOT v_validated THEN
        EXECUTE format('ALTER TABLE public.radar_social_publications VALIDATE CONSTRAINT %I', v_name);
    END IF;
END
$$;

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
