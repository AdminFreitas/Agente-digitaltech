-- 008: recebimento idempotente de leads e cadastro público restrito de newsletter.
-- Executar primeiro em branch Neon de desenvolvimento, nunca automaticamente em produção.
BEGIN;

DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dt_site_read')
     OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dt_agent_rw') THEN
    RAISE EXCEPTION 'Crie dt_site_read e dt_agent_rw antes da migration 008.';
  END IF;
END $$;

DO $$ BEGIN
  IF pg_get_serial_sequence('public.leads', 'id') IS NOT NULL THEN
    PERFORM setval(pg_get_serial_sequence('public.leads', 'id')::regclass,
      GREATEST(COALESCE((SELECT MAX(id) FROM public.leads), 0) + 1, 1), false);
  END IF;
END $$;
ALTER TABLE public.leads ADD COLUMN IF NOT EXISTS idempotency_key UUID;
CREATE UNIQUE INDEX IF NOT EXISTS leads_idempotency_key_uidx
  ON public.leads(idempotency_key) WHERE idempotency_key IS NOT NULL;

CREATE OR REPLACE FUNCTION public.dt_register_subscriber(
  p_nome text, p_email text, p_telefone text,
  p_receber_email boolean, p_receber_whatsapp boolean,
  p_origem text DEFAULT 'footer'
) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
  v_email text := NULLIF(LOWER(BTRIM(p_email)), '');
  v_telefone text := NULLIF(regexp_replace(COALESCE(p_telefone, ''), '[^0-9]', '', 'g'), '');
  v_nome text := BTRIM(COALESCE(p_nome, ''));
  v_origem text := LEFT(COALESCE(NULLIF(BTRIM(p_origem), ''), 'footer'), 80);
  inserted_count integer;
BEGIN
  IF length(v_nome) < 2 OR length(v_nome) > 100 THEN RETURN false; END IF;
  IF v_email IS NULL AND v_telefone IS NULL THEN RETURN false; END IF;
  IF v_email IS NOT NULL AND (length(v_email) > 254 OR v_email !~ '^[^[:space:]@]+@[^[:space:]@]+\.[^[:space:]@]+$') THEN RETURN false; END IF;
  IF v_telefone IS NOT NULL AND length(v_telefone) NOT BETWEEN 10 AND 15 THEN RETURN false; END IF;
  IF NOT COALESCE(p_receber_email, false) AND NOT COALESCE(p_receber_whatsapp, false) THEN RETURN false; END IF;
  IF COALESCE(p_receber_email, false) AND v_email IS NULL THEN RETURN false; END IF;
  IF COALESCE(p_receber_whatsapp, false) AND v_telefone IS NULL THEN RETURN false; END IF;

  INSERT INTO public.assinantes
    (nome, email, telefone, receber_email, receber_whatsapp, origem, confirmado)
  VALUES
    (v_nome, v_email, v_telefone, COALESCE(p_receber_email, false),
     COALESCE(p_receber_whatsapp, false), v_origem, false)
  ON CONFLICT DO NOTHING;
  GET DIAGNOSTICS inserted_count = ROW_COUNT;
  RETURN inserted_count = 1;
END
$function$;

REVOKE ALL ON FUNCTION public.dt_register_subscriber(text,text,text,boolean,boolean,text) FROM PUBLIC;
REVOKE ALL PRIVILEGES ON TABLE public.assinantes FROM PUBLIC;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dt_site_read') THEN
    REVOKE ALL PRIVILEGES ON TABLE public.assinantes FROM dt_site_read;
    GRANT EXECUTE ON FUNCTION public.dt_register_subscriber(text,text,text,boolean,boolean,text) TO dt_site_read;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dt_agent_rw') THEN
    GRANT INSERT ON public.leads TO dt_agent_rw;
    GRANT SELECT (id, idempotency_key) ON public.leads TO dt_agent_rw;
    GRANT USAGE, SELECT ON SEQUENCE public.leads_id_seq TO dt_agent_rw;
  END IF;
END $$;

COMMIT;
