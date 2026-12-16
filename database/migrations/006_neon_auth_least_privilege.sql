-- Tighten the application roles after reviewing actual repository usage.
-- analytics, configuracoes and newsletter_envios are not queried by the current
-- agent/site code; do not leave them exposed to the operational DB role.
REVOKE ALL PRIVILEGES ON TABLE
  public.analytics,
  public.configuracoes,
  public.newsletter_envios
FROM dt_site_read, dt_agent_rw, dt_admin_api;

REVOKE ALL PRIVILEGES ON SEQUENCE
  public.analytics_id_seq,
  public.newsletter_envios_id_seq
FROM dt_site_read, dt_agent_rw, dt_admin_api;

-- The admin policy already restricts signal visibility to editors/admins.
-- Grant the matching SELECT privilege so the policy is effective.
GRANT SELECT ON public.radar_signals TO dt_admin_api;
