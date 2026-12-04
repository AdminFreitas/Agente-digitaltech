-- 002_facebook_shares.sql
--
-- Cria a tabela de rastreamento de publicações na Página do Facebook,
-- no mesmo padrão de instagram_shares (ver 001_instagram_shares.sql).
--
-- Rode direto no seu banco Neon (psql, ou o SQL Editor do console Neon).

CREATE TABLE IF NOT EXISTS facebook_shares (
    id              SERIAL PRIMARY KEY,
    artigo_id       INTEGER NOT NULL REFERENCES artigos(id) ON DELETE CASCADE,
    status          VARCHAR(20) NOT NULL DEFAULT 'pendente',  -- pendente | publicado | erro
    post_id         VARCHAR(255),
    tentativas      INTEGER NOT NULL DEFAULT 0,
    mensagem_erro   TEXT,
    publicado_em    TIMESTAMPTZ,
    atualizado_em   TIMESTAMPTZ,
    criado_em       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_facebook_shares_artigo_id UNIQUE (artigo_id)
);

CREATE INDEX IF NOT EXISTS idx_facebook_shares_status
    ON facebook_shares (status);
