-- Adiciona correlação entre o journal de publicação e a execução do GitHub Actions.
-- Preparação de código: aplicação em produção exige autorização específica posterior.
ALTER TABLE public.automatic_publication_runs
    ADD COLUMN IF NOT EXISTS github_run_id BIGINT,
    ADD COLUMN IF NOT EXISTS github_run_attempt SMALLINT,
    ADD COLUMN IF NOT EXISTS github_workflow VARCHAR(255),
    ADD COLUMN IF NOT EXISTS github_event_name VARCHAR(80),
    ADD COLUMN IF NOT EXISTS github_sha VARCHAR(40),
    ADD COLUMN IF NOT EXISTS github_ref VARCHAR(255),
    ADD COLUMN IF NOT EXISTS github_repository VARCHAR(255);

CREATE INDEX IF NOT EXISTS idx_automatic_publication_runs_github_execution
    ON public.automatic_publication_runs (github_repository, github_run_id, github_run_attempt)
    WHERE github_run_id IS NOT NULL;
