-- CRM DigitalTech: financeiro e afiliados
CREATE TABLE crm_finance_transactions (
  id BIGSERIAL PRIMARY KEY,
  tipo VARCHAR(12) NOT NULL CHECK (tipo IN ('receita','despesa')),
  descricao VARCHAR(250) NOT NULL,
  categoria VARCHAR(80) NOT NULL,
  valor NUMERIC(14,2) NOT NULL CHECK (valor > 0),
  status VARCHAR(16) NOT NULL DEFAULT 'confirmado' CHECK (status IN ('pendente','confirmado','cancelado')),
  data_movimento DATE NOT NULL DEFAULT CURRENT_DATE,
  origem VARCHAR(120),
  observacoes TEXT,
  criado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  atualizado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX ix_crm_finance_data ON crm_finance_transactions (data_movimento DESC);
CREATE INDEX ix_crm_finance_tipo_status ON crm_finance_transactions (tipo, status);

CREATE TABLE crm_affiliate_offers (
  id BIGSERIAL PRIMARY KEY,
  nome VARCHAR(200) NOT NULL,
  plataforma VARCHAR(40) NOT NULL CHECK (plataforma IN ('Amazon','Shopee','Hotmart','Mercado Livre','Outra')),
  url_destino TEXT NOT NULL,
  slug VARCHAR(100) NOT NULL UNIQUE,
  tipo_comissao VARCHAR(12) NOT NULL CHECK (tipo_comissao IN ('percentual','fixa')),
  valor_comissao NUMERIC(12,2) NOT NULL CHECK (valor_comissao >= 0),
  ativo BOOLEAN NOT NULL DEFAULT TRUE,
  observacoes TEXT,
  criado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  atualizado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX ix_crm_affiliate_active ON crm_affiliate_offers (ativo, plataforma);

CREATE TABLE crm_affiliate_events (
  id BIGSERIAL PRIMARY KEY,
  oferta_id BIGINT NOT NULL REFERENCES crm_affiliate_offers(id) ON DELETE CASCADE,
  tipo VARCHAR(16) NOT NULL CHECK (tipo IN ('clique','conversao')),
  valor NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (valor >= 0),
  referencia_externa VARCHAR(160),
  metadados JSONB NOT NULL DEFAULT '{}'::jsonb,
  ocorrido_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX ix_crm_affiliate_events_offer ON crm_affiliate_events (oferta_id, ocorrido_em DESC);
CREATE INDEX ix_crm_affiliate_events_type ON crm_affiliate_events (tipo, ocorrido_em DESC);
