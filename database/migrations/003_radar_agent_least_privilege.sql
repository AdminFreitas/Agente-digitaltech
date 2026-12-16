-- Least privilege for the Radar agent.
-- Apply separately after review; the scheduled workflow must not execute this file.
BEGIN;

-- The agent appends signals and editorial updates. Only the social queue needs UPDATE.
REVOKE UPDATE, DELETE ON TABLE public.radar_signals FROM dt_agent_rw;
REVOKE UPDATE, DELETE ON TABLE public.radar_updates FROM dt_agent_rw;
REVOKE DELETE ON TABLE public.radar_social_publications FROM dt_agent_rw;

-- Remove broad ALL policies and replace them with the operations each table needs.
DROP POLICY IF EXISTS dt_agent_all ON public.radar_signals;
DROP POLICY IF EXISTS dt_agent_select ON public.radar_signals;
DROP POLICY IF EXISTS dt_agent_insert ON public.radar_signals;

CREATE POLICY dt_agent_select ON public.radar_signals
    FOR SELECT TO dt_agent_rw USING (true);
CREATE POLICY dt_agent_insert ON public.radar_signals
    FOR INSERT TO dt_agent_rw WITH CHECK (true);

DROP POLICY IF EXISTS dt_agent_all ON public.radar_updates;
DROP POLICY IF EXISTS dt_agent_select ON public.radar_updates;
DROP POLICY IF EXISTS dt_agent_insert ON public.radar_updates;

CREATE POLICY dt_agent_select ON public.radar_updates
    FOR SELECT TO dt_agent_rw USING (true);
CREATE POLICY dt_agent_insert ON public.radar_updates
    FOR INSERT TO dt_agent_rw
    WITH CHECK (
        status <> 'aprovado'
        OR (
            COALESCE(verificacao_factual->>'estado', '') = 'ok'
            AND COALESCE(verificacao_factual->>'aprovada', 'false') = 'true'
            -- CASE avoids calling jsonb_array_length on a scalar/object JSON value.
            AND CASE
                WHEN jsonb_typeof(COALESCE(evidencias, '[]'::jsonb)) = 'array'
                THEN jsonb_array_length(COALESCE(evidencias, '[]'::jsonb)) > 0
                ELSE false
            END
            AND CASE
                WHEN jsonb_typeof(COALESCE(fontes, '[]'::jsonb)) = 'array'
                THEN jsonb_array_length(COALESCE(fontes, '[]'::jsonb)) > 0
                ELSE false
            END
            AND NULLIF(BTRIM(title), '') IS NOT NULL
            AND NULLIF(BTRIM(resumo), '') IS NOT NULL
        )
    );

DROP POLICY IF EXISTS dt_agent_all ON public.radar_social_publications;
DROP POLICY IF EXISTS dt_agent_select ON public.radar_social_publications;
DROP POLICY IF EXISTS dt_agent_insert ON public.radar_social_publications;
DROP POLICY IF EXISTS dt_agent_update ON public.radar_social_publications;

CREATE POLICY dt_agent_select ON public.radar_social_publications
    FOR SELECT TO dt_agent_rw USING (true);
CREATE POLICY dt_agent_insert ON public.radar_social_publications
    FOR INSERT TO dt_agent_rw WITH CHECK (true);
CREATE POLICY dt_agent_update ON public.radar_social_publications
    FOR UPDATE TO dt_agent_rw USING (true) WITH CHECK (true);

COMMIT;
