-- Mantém um timestamp estável para a tentativa/reserva social do Radar.
-- updated_at continua representando alterações gerais do registro.
ALTER TABLE public.radar_social_publications
    ADD COLUMN IF NOT EXISTS attempted_at TIMESTAMPTZ;

UPDATE public.radar_social_publications
SET attempted_at = COALESCE(created_at, updated_at, NOW())
WHERE attempted_at IS NULL;

ALTER TABLE public.radar_social_publications
    ALTER COLUMN attempted_at SET DEFAULT NOW(),
    ALTER COLUMN attempted_at SET NOT NULL;

CREATE INDEX IF NOT EXISTS idx_radar_social_publications_linkedin_attempted_at
    ON public.radar_social_publications (attempted_at)
    WHERE platform = 'linkedin' AND status IN ('reserved', 'published');
