-- CRM DigitalTech: campanhas de e-mail e WhatsApp
CREATE TABLE IF NOT EXISTS crm_email_campaigns (
  id BIGSERIAL PRIMARY KEY,
  assunto VARCHAR(250) NOT NULL,
  remetente VARCHAR(254) NOT NULL DEFAULT 'digitaltech.digital@zohomail.com',
  corpo_html TEXT NOT NULL,
  imagens JSONB NOT NULL DEFAULT '[]'::jsonb,
  status VARCHAR(20) NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','sending','completed','cancelled','failed')),
  total_destinatarios INTEGER NOT NULL DEFAULT 0,
  conteudo JSONB NOT NULL,
  enviados INTEGER NOT NULL DEFAULT 0,
  falhas INTEGER NOT NULL DEFAULT 0,
  criado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  iniciado_em TIMESTAMPTZ,
  concluido_em TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS crm_email_campaign_recipients (
  id BIGSERIAL PRIMARY KEY,
  campanha_id BIGINT NOT NULL REFERENCES crm_email_campaigns(id) ON DELETE CASCADE,
  email VARCHAR(254) NOT NULL,
  status VARCHAR(16) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','sent','failed')),
  erro TEXT,
  enviado_em TIMESTAMPTZ,
  UNIQUE (campanha_id,email)
);
CREATE INDEX IF NOT EXISTS ix_crm_email_recipients_queue ON crm_email_campaign_recipients(campanha_id,status,id);

CREATE TABLE IF NOT EXISTS crm_whatsapp_auth_state (
  session_id VARCHAR(80) NOT NULL,
  key_type VARCHAR(100) NOT NULL,
  key_id VARCHAR(255) NOT NULL,
  value JSONB NOT NULL,
  atualizado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  PRIMARY KEY(session_id,key_type,key_id)
);
CREATE TABLE IF NOT EXISTS crm_whatsapp_messages (
  id BIGSERIAL PRIMARY KEY,
  message_id VARCHAR(255) UNIQUE,
  telefone VARCHAR(32) NOT NULL,
  direcao VARCHAR(8) NOT NULL CHECK (direcao IN ('in','out')),
  tipo VARCHAR(20) NOT NULL DEFAULT 'text',
  texto TEXT,
  media_url TEXT,
  status VARCHAR(20) NOT NULL DEFAULT 'received',
  ocorrido_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_crm_whatsapp_messages_phone ON crm_whatsapp_messages(telefone,ocorrido_em DESC);
CREATE TABLE IF NOT EXISTS crm_whatsapp_campaigns (
  id BIGSERIAL PRIMARY KEY,
  status VARCHAR(20) NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','sending','completed','cancelled','failed')),
  total_destinatarios INTEGER NOT NULL DEFAULT 0,
  enviados INTEGER NOT NULL DEFAULT 0,
  falhas INTEGER NOT NULL DEFAULT 0,
  criado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  concluido_em TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS crm_whatsapp_campaign_recipients (
  id BIGSERIAL PRIMARY KEY,
  campanha_id BIGINT NOT NULL REFERENCES crm_whatsapp_campaigns(id) ON DELETE CASCADE,
  telefone VARCHAR(32) NOT NULL,
  status VARCHAR(16) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','sent','failed')),
  erro TEXT,
  enviado_em TIMESTAMPTZ,
  UNIQUE(campanha_id,telefone)
);
CREATE INDEX IF NOT EXISTS ix_crm_whatsapp_queue ON crm_whatsapp_campaign_recipients(campanha_id,status,id);
