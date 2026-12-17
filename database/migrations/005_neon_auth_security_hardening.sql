-- DigitalTech security hardening
-- Pré-requisito: criar as roles dt_site_read, dt_agent_rw e dt_admin_api
-- na branch-alvo e executar esta migration como neondb_owner.
-- Não executar diretamente em production antes da validação em branch.

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dt_site_read')
     OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dt_agent_rw')
     OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dt_admin_api') THEN
    RAISE EXCEPTION 'Crie dt_site_read, dt_agent_rw e dt_admin_api antes da migration.';
  END IF;
END $$;

-- Identidade canônica: Neon Auth. O PK inteiro de usuarios é preservado
-- para manter as FKs existentes de favoritos, comentários e logs.
ALTER TABLE public.usuarios ADD COLUMN IF NOT EXISTS auth_user_id UUID;
ALTER TABLE public.usuarios ALTER COLUMN senha_hash DROP NOT NULL;
COMMENT ON COLUMN public.usuarios.auth_user_id IS
  'Identificador canônico do usuário em neon_auth.user.id; Neon Auth é a única fonte de identidade.';
COMMENT ON COLUMN public.usuarios.senha_hash IS
  'LEGADO: não usar para autenticação; credenciais e sessões pertencem ao Neon Auth.';
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'usuarios_auth_user_id_fkey'
  ) THEN
    ALTER TABLE public.usuarios
      ADD CONSTRAINT usuarios_auth_user_id_fkey
      FOREIGN KEY (auth_user_id) REFERENCES neon_auth."user"(id) ON DELETE CASCADE;
  END IF;
END $$;
CREATE UNIQUE INDEX IF NOT EXISTS usuarios_auth_user_id_key
  ON public.usuarios(auth_user_id);

-- Unicidade do cadastro público sem conceder SELECT sobre dados pessoais.
CREATE UNIQUE INDEX IF NOT EXISTS assinantes_telefone_key
  ON public.assinantes(telefone)
  WHERE telefone IS NOT NULL AND telefone <> '';

-- Integridade do Radar Tech.
CREATE UNIQUE INDEX IF NOT EXISTS uq_radar_signals_source_external_id
  ON public.radar_signals(source_type, external_id)
  WHERE external_id <> '';
CREATE UNIQUE INDEX IF NOT EXISTS uq_radar_signals_source_url_without_external_id
  ON public.radar_signals(source_type, source_url)
  WHERE external_id = '';
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'radar_signals_period_check') THEN
    ALTER TABLE public.radar_signals
      ADD CONSTRAINT radar_signals_period_check CHECK (period_start <= period_end);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'radar_updates_classificacao_check') THEN
    ALTER TABLE public.radar_updates
      ADD CONSTRAINT radar_updates_classificacao_check
      CHECK (classificacao IN (
        'sinal_emergente', 'tendencia_identificada',
        'tendencia_em_crescimento', 'tendencia_consolidada',
        'hipotese_em_observacao', 'evidencia_insuficiente'
      ));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'radar_updates_status_check') THEN
    ALTER TABLE public.radar_updates
      ADD CONSTRAINT radar_updates_status_check
      CHECK (status IN ('rascunho', 'aprovado', 'erro_verificacao', 'rejeitado'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'radar_social_attempts_nonnegative_check') THEN
    ALTER TABLE public.radar_social_publications
      ADD CONSTRAINT radar_social_attempts_nonnegative_check CHECK (attempts >= 0);
  END IF;
END $$;
-- correlation_id NÃO é UNIQUE: ele correlaciona uma execução entre plataformas.
-- A unicidade já existente (radar_update_id, platform) é preservada.

-- Funções internas de contexto de identidade. O backend só define o GUC
-- depois de validar a assinatura do JWT do Neon Auth.
CREATE OR REPLACE FUNCTION public.dt_current_auth_user_id()
RETURNS uuid LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$ SELECT NULLIF(current_setting('app.neon_user_id', true), '')::uuid $$;

CREATE OR REPLACE FUNCTION public.dt_current_user_level()
RETURNS text LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
  SELECT u.nivel FROM public.usuarios AS u
  WHERE u.auth_user_id = public.dt_current_auth_user_id()
    AND u.ativo = true
  LIMIT 1
$$;

CREATE OR REPLACE FUNCTION public.dt_current_internal_user_id()
RETURNS integer LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
  SELECT u.id FROM public.usuarios AS u
  WHERE u.auth_user_id = public.dt_current_auth_user_id()
    AND u.ativo = true
  LIMIT 1
$$;

CREATE OR REPLACE FUNCTION public.dt_is_editor_or_admin()
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$ SELECT COALESCE(public.dt_current_user_level() IN ('editor', 'admin'), false) $$;

CREATE OR REPLACE FUNCTION public.dt_is_admin()
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$ SELECT COALESCE(public.dt_current_user_level() = 'admin', false) $$;

-- Leitura controlada da identidade no schema gerenciado pelo Neon.
-- A role da aplicação não recebe SELECT direto em neon_auth.
CREATE OR REPLACE FUNCTION public.dt_auth_user_email(p_user_id uuid)
RETURNS text LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
  SELECT u.email FROM neon_auth."user" AS u
  WHERE u.id = p_user_id AND p_user_id = public.dt_current_auth_user_id()
$function$;

CREATE OR REPLACE FUNCTION public.dt_auth_user_name(p_user_id uuid)
RETURNS text LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
  SELECT u.name FROM neon_auth."user" AS u
  WHERE u.id = p_user_id AND p_user_id = public.dt_current_auth_user_id()
$function$;

CREATE OR REPLACE FUNCTION public.dt_auth_user_verified(p_user_id uuid)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
  SELECT COALESCE(u."emailVerified", false)
  FROM neon_auth."user" AS u
  WHERE u.id = p_user_id AND p_user_id = public.dt_current_auth_user_id()
$function$;

CREATE OR REPLACE FUNCTION public.dt_sync_user_email(p_user_id uuid)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE changed_count integer;
BEGIN
  UPDATE public.usuarios AS profile
  SET email = auth_user.email, atualizado_em = NOW()
  FROM neon_auth."user" AS auth_user
  WHERE profile.auth_user_id = p_user_id
    AND auth_user.id = p_user_id
    AND p_user_id = public.dt_current_auth_user_id()
    AND auth_user."emailVerified" = true
    AND profile.email IS DISTINCT FROM auth_user.email;
  GET DIAGNOSTICS changed_count = ROW_COUNT;
  RETURN changed_count > 0;
END
$function$;

REVOKE ALL ON FUNCTION public.dt_current_auth_user_id() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.dt_current_user_level() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.dt_current_internal_user_id() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.dt_is_editor_or_admin() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.dt_is_admin() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.dt_auth_user_email(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.dt_auth_user_name(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.dt_auth_user_verified(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.dt_sync_user_email(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION
  public.dt_current_auth_user_id(),
  public.dt_current_user_level(),
  public.dt_current_internal_user_id(),
  public.dt_is_editor_or_admin(),
  public.dt_is_admin(),
  public.dt_auth_user_email(uuid),
  public.dt_auth_user_name(uuid),
  public.dt_auth_user_verified(uuid),
  public.dt_sync_user_email(uuid)
TO dt_admin_api;

-- Remover permissões amplas criadas durante a provisão das roles.
REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public
  FROM dt_site_read, dt_agent_rw, dt_admin_api;
REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public
  FROM dt_site_read, dt_agent_rw, dt_admin_api;
ALTER DEFAULT PRIVILEGES FOR ROLE neondb_owner IN SCHEMA public
  REVOKE ALL ON TABLES FROM dt_site_read, dt_agent_rw, dt_admin_api;
ALTER DEFAULT PRIVILEGES FOR ROLE neondb_owner IN SCHEMA public
  REVOKE ALL ON SEQUENCES FROM dt_site_read, dt_agent_rw, dt_admin_api;
GRANT USAGE ON SCHEMA public TO dt_site_read, dt_agent_rw, dt_admin_api;

-- Site: leitura de conteúdo público + execução de função SQL restrita para cadastro de assinantes.
GRANT SELECT ON public.artigos, public.noticias, public.categorias,
  public.imagens, public.radar_updates TO dt_site_read;
-- O site só pode executar esta função; não recebe INSERT/SELECT direto na tabela.
CREATE OR REPLACE FUNCTION public.dt_register_subscriber(
  p_nome text, p_email text, p_telefone text,
  p_receber_email boolean, p_receber_whatsapp boolean,
  p_origem text DEFAULT 'footer'
) RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE inserted_count integer;
BEGIN
  IF NULLIF(BTRIM(p_nome), '') IS NULL
     OR (NULLIF(BTRIM(p_email), '') IS NULL AND NULLIF(BTRIM(p_telefone), '') IS NULL)
     OR (NOT COALESCE(p_receber_email, false) AND NOT COALESCE(p_receber_whatsapp, false)) THEN
    RETURN false;
  END IF;
  INSERT INTO public.assinantes
    (nome, email, telefone, receber_email, receber_whatsapp, origem, confirmado)
  VALUES
    (BTRIM(p_nome), NULLIF(LOWER(BTRIM(p_email)), ''), NULLIF(BTRIM(p_telefone), ''),
     COALESCE(p_receber_email, false), COALESCE(p_receber_whatsapp, false),
     COALESCE(NULLIF(BTRIM(p_origem), ''), 'footer'), true)
  ON CONFLICT DO NOTHING;
  GET DIAGNOSTICS inserted_count = ROW_COUNT;
  RETURN inserted_count = 1;
END
$function$;
REVOKE ALL ON FUNCTION public.dt_register_subscriber(text,text,text,boolean,boolean,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.dt_register_subscriber(text,text,text,boolean,boolean,text) TO dt_site_read;

-- Agente: escrita operacional somente nas tabelas usadas pelos pipelines.
GRANT SELECT, INSERT, UPDATE, DELETE ON
  public.artigos, public.noticias, public.categorias, public.autores,
  public.imagens, public.tags, public.noticia_tags, public.social_redes,
  public.social_publicacoes, public.linkedin_shares, public.analytics,
  public.configuracoes, public.logs, public.newsletter_envios
TO dt_agent_rw;

-- Radar: preservar o menor privilégio já estabelecido nas migrations 003/004.
GRANT SELECT, INSERT ON public.radar_signals, public.radar_updates TO dt_agent_rw;
GRANT SELECT, INSERT, UPDATE ON public.radar_social_publications TO dt_agent_rw;
GRANT USAGE, SELECT ON SEQUENCE
  public.artigos_id_seq, public.noticias_id_seq, public.categorias_id_seq,
  public.autores_id_seq, public.imagens_id_seq, public.tags_id_seq,
  public.radar_signals_id_seq, public.radar_updates_id_seq,
  public.radar_social_publications_id_seq, public.social_redes_id_seq,
  public.social_publicacoes_id_seq, public.logs_id_seq
TO dt_agent_rw;

-- Painel: acesso administrativo, condicionado ao perfil Neon Auth.
GRANT SELECT, INSERT, UPDATE, DELETE ON
  public.artigos, public.noticias, public.categorias, public.autores,
  public.imagens, public.tags, public.noticia_tags, public.radar_updates,
  public.radar_social_publications, public.favoritos, public.comentarios,
  public.logs, public.assinantes, public.social_redes,
  public.social_publicacoes, public.linkedin_shares
TO dt_admin_api;
GRANT SELECT (id, nome, email, foto_url, nivel, ativo, ultimo_login,
  criado_em, atualizado_em, auth_user_id) ON public.usuarios TO dt_admin_api;
GRANT INSERT (nome, email, nivel, ativo, auth_user_id) ON public.usuarios TO dt_admin_api;
GRANT UPDATE (nome, foto_url, nivel, ativo, ultimo_login, atualizado_em)
  ON public.usuarios TO dt_admin_api;
GRANT USAGE, SELECT ON SEQUENCE
  public.artigos_id_seq, public.noticias_id_seq, public.categorias_id_seq,
  public.autores_id_seq, public.imagens_id_seq, public.tags_id_seq,
  public.radar_updates_id_seq, public.radar_social_publications_id_seq,
  public.usuarios_id_seq, public.comentarios_id_seq, public.logs_id_seq,
  public.assinantes_id_seq, public.social_redes_id_seq, public.social_publicacoes_id_seq
TO dt_admin_api;

-- RLS: conteúdo público, filas internas e dados pessoais.
ALTER TABLE public.artigos ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.noticias ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.categorias ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.autores ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tags ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.noticia_tags ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.imagens ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.radar_updates ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.radar_signals ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.radar_social_publications ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.social_redes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.social_publicacoes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.linkedin_shares ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.usuarios ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.favoritos ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.comentarios ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.assinantes ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS dt_agent_all ON public.tags;
CREATE POLICY dt_agent_all ON public.tags
  FOR ALL TO dt_agent_rw USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS dt_admin_editor_all ON public.tags;
CREATE POLICY dt_admin_editor_all ON public.tags
  FOR ALL TO dt_admin_api
  USING (public.dt_is_editor_or_admin())
  WITH CHECK (public.dt_is_editor_or_admin());

DROP POLICY IF EXISTS dt_agent_all ON public.noticia_tags;
CREATE POLICY dt_agent_all ON public.noticia_tags
  FOR ALL TO dt_agent_rw USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS dt_admin_editor_all ON public.noticia_tags;
CREATE POLICY dt_admin_editor_all ON public.noticia_tags
  FOR ALL TO dt_admin_api
  USING (public.dt_is_editor_or_admin())
  WITH CHECK (public.dt_is_editor_or_admin());

DROP POLICY IF EXISTS dt_site_active_categories ON public.categorias;
CREATE POLICY dt_site_active_categories ON public.categorias
  FOR SELECT TO dt_site_read USING (ativo = true);
DROP POLICY IF EXISTS dt_agent_all ON public.categorias;
CREATE POLICY dt_agent_all ON public.categorias
  FOR ALL TO dt_agent_rw USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS dt_admin_editor_all ON public.categorias;
CREATE POLICY dt_admin_editor_all ON public.categorias
  FOR ALL TO dt_admin_api
  USING (public.dt_is_editor_or_admin())
  WITH CHECK (public.dt_is_editor_or_admin());

DROP POLICY IF EXISTS dt_agent_all ON public.autores;
CREATE POLICY dt_agent_all ON public.autores
  FOR ALL TO dt_agent_rw USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS dt_admin_editor_all ON public.autores;
CREATE POLICY dt_admin_editor_all ON public.autores
  FOR ALL TO dt_admin_api
  USING (public.dt_is_editor_or_admin())
  WITH CHECK (public.dt_is_editor_or_admin());

DROP POLICY IF EXISTS dt_site_read_published ON public.artigos;
CREATE POLICY dt_site_read_published ON public.artigos
  FOR SELECT TO dt_site_read USING (status = 'publicado');
DROP POLICY IF EXISTS dt_agent_all ON public.artigos;
CREATE POLICY dt_agent_all ON public.artigos
  FOR ALL TO dt_agent_rw USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS dt_admin_editor_read_write ON public.artigos;
CREATE POLICY dt_admin_editor_read_write ON public.artigos
  FOR ALL TO dt_admin_api
  USING (public.dt_is_editor_or_admin())
  WITH CHECK (public.dt_is_editor_or_admin());

DROP POLICY IF EXISTS dt_site_read_published ON public.noticias;
CREATE POLICY dt_site_read_published ON public.noticias
  FOR SELECT TO dt_site_read USING (status = 'publicado');
DROP POLICY IF EXISTS dt_agent_all ON public.noticias;
CREATE POLICY dt_agent_all ON public.noticias
  FOR ALL TO dt_agent_rw USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS dt_admin_editor_read_write ON public.noticias;
CREATE POLICY dt_admin_editor_read_write ON public.noticias
  FOR ALL TO dt_admin_api
  USING (public.dt_is_editor_or_admin())
  WITH CHECK (public.dt_is_editor_or_admin());

DROP POLICY IF EXISTS dt_site_read_published_image ON public.imagens;
CREATE POLICY dt_site_read_published_image ON public.imagens
  FOR SELECT TO dt_site_read
  USING (EXISTS (
    SELECT 1 FROM public.noticias n
    WHERE n.id = imagens.noticia_id AND n.status = 'publicado'
  ));
DROP POLICY IF EXISTS dt_agent_all ON public.imagens;
CREATE POLICY dt_agent_all ON public.imagens
  FOR ALL TO dt_agent_rw USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS dt_admin_editor_all ON public.imagens;
CREATE POLICY dt_admin_editor_all ON public.imagens
  FOR ALL TO dt_admin_api
  USING (public.dt_is_editor_or_admin())
  WITH CHECK (public.dt_is_editor_or_admin());

DROP POLICY IF EXISTS dt_site_read_approved ON public.radar_updates;
CREATE POLICY dt_site_read_approved ON public.radar_updates
  FOR SELECT TO dt_site_read USING (status = 'aprovado');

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
DROP POLICY IF EXISTS dt_admin_editor_all ON public.radar_updates;
CREATE POLICY dt_admin_editor_all ON public.radar_updates
  FOR ALL TO dt_admin_api
  USING (public.dt_is_editor_or_admin())
  WITH CHECK (public.dt_is_editor_or_admin());

DROP POLICY IF EXISTS dt_agent_all ON public.radar_signals;
DROP POLICY IF EXISTS dt_agent_select ON public.radar_signals;
DROP POLICY IF EXISTS dt_agent_insert ON public.radar_signals;
CREATE POLICY dt_agent_select ON public.radar_signals
  FOR SELECT TO dt_agent_rw USING (true);
CREATE POLICY dt_agent_insert ON public.radar_signals
  FOR INSERT TO dt_agent_rw WITH CHECK (true);
DROP POLICY IF EXISTS dt_admin_read ON public.radar_signals;
CREATE POLICY dt_admin_read ON public.radar_signals
  FOR SELECT TO dt_admin_api USING (public.dt_is_editor_or_admin());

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
DROP POLICY IF EXISTS dt_admin_read ON public.radar_social_publications;
CREATE POLICY dt_admin_read ON public.radar_social_publications
  FOR SELECT TO dt_admin_api USING (public.dt_is_editor_or_admin());

DROP POLICY IF EXISTS dt_agent_all ON public.social_redes;
CREATE POLICY dt_agent_all ON public.social_redes
  FOR ALL TO dt_agent_rw USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS dt_admin_editor_all ON public.social_redes;
CREATE POLICY dt_admin_editor_all ON public.social_redes
  FOR ALL TO dt_admin_api
  USING (public.dt_is_editor_or_admin())
  WITH CHECK (public.dt_is_editor_or_admin());

DROP POLICY IF EXISTS dt_agent_all ON public.social_publicacoes;
CREATE POLICY dt_agent_all ON public.social_publicacoes
  FOR ALL TO dt_agent_rw USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS dt_admin_editor_all ON public.social_publicacoes;
CREATE POLICY dt_admin_editor_all ON public.social_publicacoes
  FOR ALL TO dt_admin_api
  USING (public.dt_is_editor_or_admin())
  WITH CHECK (public.dt_is_editor_or_admin());

DROP POLICY IF EXISTS dt_agent_all ON public.linkedin_shares;
CREATE POLICY dt_agent_all ON public.linkedin_shares
  FOR ALL TO dt_agent_rw USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS dt_admin_editor_all ON public.linkedin_shares;
CREATE POLICY dt_admin_editor_all ON public.linkedin_shares
  FOR ALL TO dt_admin_api
  USING (public.dt_is_editor_or_admin())
  WITH CHECK (public.dt_is_editor_or_admin());

DROP POLICY IF EXISTS dt_admin_editor_assinantes ON public.assinantes;
CREATE POLICY dt_admin_editor_assinantes ON public.assinantes
  FOR ALL TO dt_admin_api
  USING (public.dt_is_editor_or_admin())
  WITH CHECK (public.dt_is_editor_or_admin());

DROP POLICY IF EXISTS dt_admin_users_select ON public.usuarios;
CREATE POLICY dt_admin_users_select ON public.usuarios
  FOR SELECT TO dt_admin_api
  USING (auth_user_id = public.dt_current_auth_user_id() OR public.dt_is_admin());
DROP POLICY IF EXISTS dt_admin_users_insert ON public.usuarios;
CREATE POLICY dt_admin_users_insert ON public.usuarios
  FOR INSERT TO dt_admin_api
  WITH CHECK (
    (auth_user_id = public.dt_current_auth_user_id() AND nivel = 'leitor' AND ativo = true)
    OR public.dt_is_admin()
  );
DROP POLICY IF EXISTS dt_admin_users_update ON public.usuarios;
CREATE POLICY dt_admin_users_update ON public.usuarios
  FOR UPDATE TO dt_admin_api
  USING (auth_user_id = public.dt_current_auth_user_id() OR public.dt_is_admin())
  WITH CHECK (
    (auth_user_id = public.dt_current_auth_user_id()
      AND nivel = public.dt_current_user_level())
    OR public.dt_is_admin()
  );

DROP POLICY IF EXISTS dt_admin_favoritos_own ON public.favoritos;
CREATE POLICY dt_admin_favoritos_own ON public.favoritos
  FOR ALL TO dt_admin_api
  USING (usuario_id = public.dt_current_internal_user_id() OR public.dt_is_admin())
  WITH CHECK (usuario_id = public.dt_current_internal_user_id() OR public.dt_is_admin());

DROP POLICY IF EXISTS dt_admin_comentarios_select ON public.comentarios;
CREATE POLICY dt_admin_comentarios_select ON public.comentarios
  FOR SELECT TO dt_admin_api
  USING (
    aprovado = true
    OR usuario_id = public.dt_current_internal_user_id()
    OR public.dt_is_admin()
  );
DROP POLICY IF EXISTS dt_admin_comentarios_insert ON public.comentarios;
CREATE POLICY dt_admin_comentarios_insert ON public.comentarios
  FOR INSERT TO dt_admin_api
  WITH CHECK (usuario_id = public.dt_current_internal_user_id() OR public.dt_is_admin());
DROP POLICY IF EXISTS dt_admin_comentarios_update ON public.comentarios;
CREATE POLICY dt_admin_comentarios_update ON public.comentarios
  FOR UPDATE TO dt_admin_api
  USING (public.dt_is_admin()) WITH CHECK (public.dt_is_admin());
DROP POLICY IF EXISTS dt_admin_comentarios_delete ON public.comentarios;
CREATE POLICY dt_admin_comentarios_delete ON public.comentarios
  FOR DELETE TO dt_admin_api
  USING (usuario_id = public.dt_current_internal_user_id() OR public.dt_is_admin());

DROP POLICY IF EXISTS dt_agent_logs_insert ON public.logs;
CREATE POLICY dt_agent_logs_insert ON public.logs
  FOR INSERT TO dt_agent_rw WITH CHECK (true);
DROP POLICY IF EXISTS dt_admin_logs_select ON public.logs;
CREATE POLICY dt_admin_logs_select ON public.logs
  FOR SELECT TO dt_admin_api USING (public.dt_is_admin());
DROP POLICY IF EXISTS dt_admin_logs_insert ON public.logs;
CREATE POLICY dt_admin_logs_insert ON public.logs
  FOR INSERT TO dt_admin_api
  WITH CHECK (usuario_id = public.dt_current_internal_user_id() OR public.dt_is_admin());
