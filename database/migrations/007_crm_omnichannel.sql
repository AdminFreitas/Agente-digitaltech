-- Central de Atendimento Omnichannel: modelo comum para contatos, conversas e mensagens.
CREATE TABLE IF NOT EXISTS crm_contacts (
  id BIGSERIAL PRIMARY KEY,
  display_name VARCHAR(180) NOT NULL,
  email VARCHAR(254),
  phone VARCHAR(40),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS crm_contact_identities (
  id BIGSERIAL PRIMARY KEY,
  contact_id BIGINT NOT NULL REFERENCES crm_contacts(id) ON DELETE CASCADE,
  channel VARCHAR(20) NOT NULL CHECK (channel IN ('whatsapp','instagram','facebook','tiktok','email')),
  external_id VARCHAR(255) NOT NULL,
  username VARCHAR(180),
  display_name VARCHAR(180),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE(channel, external_id)
);
CREATE INDEX IF NOT EXISTS ix_crm_contact_identities_contact ON crm_contact_identities(contact_id);
CREATE TABLE IF NOT EXISTS crm_conversations (
  id BIGSERIAL PRIMARY KEY,
  contact_id BIGINT NOT NULL REFERENCES crm_contacts(id),
  channel VARCHAR(20) NOT NULL CHECK (channel IN ('whatsapp','instagram','facebook','tiktok','email')),
  external_thread_id VARCHAR(255),
  status VARCHAR(24) NOT NULL DEFAULT 'new' CHECK (status IN ('new','pending','in_progress','waiting_customer','resolved','archived')),
  is_read BOOLEAN NOT NULL DEFAULT FALSE,
  assigned_to VARCHAR(180),
  subject VARCHAR(250),
  last_message_preview TEXT,
  last_message_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE(channel, external_thread_id)
);
CREATE INDEX IF NOT EXISTS ix_crm_conversations_inbox ON crm_conversations(status,is_read,last_message_at DESC);
CREATE INDEX IF NOT EXISTS ix_crm_conversations_contact ON crm_conversations(contact_id,last_message_at DESC);
CREATE TABLE IF NOT EXISTS crm_messages (
  id BIGSERIAL PRIMARY KEY,
  conversation_id BIGINT NOT NULL REFERENCES crm_conversations(id) ON DELETE CASCADE,
  external_message_id VARCHAR(255),
  direction VARCHAR(8) NOT NULL CHECK (direction IN ('in','out','internal')),
  message_type VARCHAR(24) NOT NULL DEFAULT 'text',
  body TEXT,
  attachments JSONB NOT NULL DEFAULT '[]'::jsonb,
  delivery_status VARCHAR(24) NOT NULL DEFAULT 'received',
  sender_name VARCHAR(180),
  occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE(conversation_id,external_message_id)
);
CREATE INDEX IF NOT EXISTS ix_crm_messages_conversation ON crm_messages(conversation_id,occurred_at,id);
CREATE TABLE IF NOT EXISTS crm_conversation_labels (
  conversation_id BIGINT NOT NULL REFERENCES crm_conversations(id) ON DELETE CASCADE,
  label VARCHAR(60) NOT NULL,
  PRIMARY KEY(conversation_id,label)
);
CREATE TABLE IF NOT EXISTS crm_conversation_audit (
  id BIGSERIAL PRIMARY KEY,
  conversation_id BIGINT NOT NULL REFERENCES crm_conversations(id) ON DELETE CASCADE,
  actor VARCHAR(180) NOT NULL DEFAULT 'admin',
  action VARCHAR(40) NOT NULL,
  details JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS crm_channel_connections (
  channel VARCHAR(20) PRIMARY KEY CHECK (channel IN ('whatsapp','instagram','facebook','tiktok','email')),
  enabled BOOLEAN NOT NULL DEFAULT FALSE,
  connection_status VARCHAR(24) NOT NULL DEFAULT 'not_configured',
  account_label VARCHAR(180),
  last_error TEXT,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
