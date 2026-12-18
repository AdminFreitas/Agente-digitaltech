-- Agente Vendedor: colunas de oferta contextual (PostgreSQL / Neon)
-- Seguro rodar mais de uma vez (IF NOT EXISTS). Ajuste "artigos" se a tabela tiver outro nome.

BEGIN;

ALTER TABLE artigos
    ADD COLUMN IF NOT EXISTS oferta_contextual    JSONB,
    ADD COLUMN IF NOT EXISTS oferta_id            VARCHAR(64),
    ADD COLUMN IF NOT EXISTS oferta_atualizada_em TIMESTAMPTZ;

-- Garante que o JSONB seja um objeto {...} (e nao lista/texto solto)
ALTER TABLE artigos
    DROP CONSTRAINT IF EXISTS ck_artigos_oferta_objeto;
ALTER TABLE artigos
    ADD CONSTRAINT ck_artigos_oferta_objeto
    CHECK (oferta_contextual IS NULL OR jsonb_typeof(oferta_contextual) = 'object');

-- Relatorios: quantos artigos apontam para cada oferta
CREATE INDEX IF NOT EXISTS idx_artigos_oferta_id ON artigos (oferta_id);

-- Indice parcial: so indexa artigos ainda SEM oferta (acelera o backfill)
CREATE INDEX IF NOT EXISTS idx_artigos_sem_oferta ON artigos (id) WHERE oferta_id IS NULL;

COMMIT;

-- Conferencia
SELECT column_name, data_type
FROM information_schema.columns
WHERE table_name = 'artigos'
  AND column_name IN ('oferta_contextual', 'oferta_id', 'oferta_atualizada_em')
ORDER BY column_name;
