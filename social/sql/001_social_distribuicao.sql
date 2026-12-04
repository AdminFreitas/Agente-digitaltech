-- 001_social_distribuicao.sql
-- Modelo multi-rede para distribuição de artigos. PostgreSQL.
-- Substitui o uso exclusivo de linkedin_shares (que não tem migração versionada no repo).
-- Decisões:
--  * 1 linha por (artigo, rede, conta, versão) => UNIQUE impede publicação duplicada.
--  * Estado como CHECK (simples e auditável); ENUM nativo é mais rígido para evoluir.
--  * Métricas em tabela própria (série temporal D+1, D+3, D+7) para não inflar a tabela principal.

CREATE TABLE IF NOT EXISTS social_redes (
    id            SMALLSERIAL PRIMARY KEY,
    codigo        VARCHAR(20) NOT NULL UNIQUE
                  CHECK (codigo IN ('linkedin','facebook','instagram','x','pinterest','tiktok')),
    ativa         BOOLEAN NOT NULL DEFAULT FALSE,   -- circuit breaker / ativação gradual
    motivo_pausa  TEXT,
    pausada_em    TIMESTAMPTZ,
    teto_diario   SMALLINT NOT NULL DEFAULT 1 CHECK (teto_diario >= 0)
);

CREATE TABLE IF NOT EXISTS social_publicacoes (
    id                  BIGSERIAL PRIMARY KEY,
    artigo_id           INTEGER NOT NULL REFERENCES artigos(id) ON DELETE CASCADE,
    rede_id             SMALLINT NOT NULL REFERENCES social_redes(id),
    conta_destino       VARCHAR(120) NOT NULL,          -- URN/ID da conta ou Página
    versao_conteudo     SMALLINT NOT NULL DEFAULT 1,
    estado              VARCHAR(24) NOT NULL DEFAULT 'reservado'
                        CHECK (estado IN ('reservado','enviando','publicado','erro_temporario',
                                          'erro_permanente','requer_conferencia','bloqueado_gate','cancelado')),
    texto               TEXT,
    imagem_url_final    TEXT,
    url_com_utm         TEXT,
    chave_idempotencia  UUID NOT NULL DEFAULT gen_random_uuid(),
    post_id_externo     VARCHAR(200),
    url_post            TEXT,
    tentativas          SMALLINT NOT NULL DEFAULT 0,
    proxima_tentativa_em TIMESTAMPTZ,
    mensagem_erro       TEXT,
    gate_reprovado      VARCHAR(10),                    -- ex.: 'G3'
    criado_em           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    enviado_em          TIMESTAMPTZ,
    publicado_em        TIMESTAMPTZ,
    atualizado_em       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_publicacao UNIQUE (artigo_id, rede_id, conta_destino, versao_conteudo),
    CONSTRAINT ck_publicado_tem_id CHECK (estado <> 'publicado' OR post_id_externo IS NOT NULL)
);
-- Nota: confirme o tipo de artigos.id (INTEGER vs BIGINT) antes de aplicar.

CREATE INDEX IF NOT EXISTS ix_pub_fila
    ON social_publicacoes (rede_id, proxima_tentativa_em)
    WHERE estado IN ('reservado','erro_temporario');

CREATE INDEX IF NOT EXISTS ix_pub_enviando
    ON social_publicacoes (enviado_em) WHERE estado = 'enviando';

CREATE INDEX IF NOT EXISTS ix_pub_publicado_dia
    ON social_publicacoes (rede_id, publicado_em) WHERE estado = 'publicado';

CREATE TABLE IF NOT EXISTS social_metricas (
    id              BIGSERIAL PRIMARY KEY,
    publicacao_id   BIGINT NOT NULL REFERENCES social_publicacoes(id) ON DELETE CASCADE,
    coletado_em     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    janela          VARCHAR(4) NOT NULL CHECK (janela IN ('D1','D3','D7','D30')),
    impressoes      INTEGER,
    alcance         INTEGER,
    reacoes         INTEGER,
    comentarios     INTEGER,
    compartilhamentos INTEGER,
    salvamentos     INTEGER,
    cliques_link    INTEGER,
    novos_seguidores INTEGER,
    bruto           JSONB,
    CONSTRAINT uq_metrica UNIQUE (publicacao_id, janela)
);

CREATE TABLE IF NOT EXISTS social_experimentos (
    id            BIGSERIAL PRIMARY KEY,
    rede_id       SMALLINT NOT NULL REFERENCES social_redes(id),
    variavel      VARCHAR(30) NOT NULL,                 -- 'horario','formato','gancho'
    variante      VARCHAR(60) NOT NULL,
    publicacao_id BIGINT REFERENCES social_publicacoes(id) ON DELETE SET NULL,
    criado_em     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_exp_rede_var ON social_experimentos (rede_id, variavel, variante);

CREATE TABLE IF NOT EXISTS social_auditoria (
    id          BIGSERIAL PRIMARY KEY,
    ocorrido_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    rede_id     SMALLINT REFERENCES social_redes(id),
    publicacao_id BIGINT REFERENCES social_publicacoes(id) ON DELETE SET NULL,
    evento      VARCHAR(40) NOT NULL,
    detalhe     JSONB                                    -- NUNCA incluir tokens
);

INSERT INTO social_redes (codigo, ativa, teto_diario) VALUES
  ('linkedin',  FALSE, 1), ('facebook', FALSE, 2), ('instagram', FALSE, 1),
  ('x',         FALSE, 3), ('pinterest',FALSE, 3), ('tiktok',    FALSE, 0)
ON CONFLICT (codigo) DO NOTHING;

-- Fila de artigos para uma rede (:rede_id e :limite são parâmetros):
-- SELECT a.id, a.titulo, a.slug, a.resumo, a.imagem_url
-- FROM artigos a
-- WHERE a.status = 'publicado'
--   AND NOT EXISTS (SELECT 1 FROM social_publicacoes p
--                   WHERE p.artigo_id = a.id AND p.rede_id = :rede_id
--                     AND p.estado IN ('reservado','enviando','publicado','requer_conferencia','erro_permanente'))
-- ORDER BY a.data_publicacao DESC LIMIT :limite;
