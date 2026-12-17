# Segurança e permissões — DigitalTech

## Estado desta implementação

A implementação está em revisão na branch Git `integration/api-central-reconciliation`, criada a partir da `main`. Nenhuma migration foi aplicada ao Neon nesta etapa. Não executar em `production` antes da validação da branch de integração.

O entrypoint único é `uvicorn app:app` (Dockerfile/Procfile). `api.py` é apenas um alias de compatibilidade que importa a mesma instância `app`; não cria um segundo servidor. As rotas do CRM são montadas por `routers/central_api.py` via `include_router`.

## Fonte única de identidade

**Neon Auth (Managed Better Auth)** é a autoridade de identidade. O JWT fornece o `sub` UUID; o backend valida a assinatura com o JWKS do Neon Auth e consulta os dados de e-mail/nome/verificação por funções SQL restritas. O campo `public.usuarios.auth_user_id` referencia `neon_auth.user.id`.

A tabela `public.usuarios` continua sendo o perfil e o mapa de permissões da aplicação:
- `leitor`: sem acesso ao painel;
- `colaborador`: perfil ainda sem permissão de edição nesta primeira política;
- `editor`: pode gerenciar conteúdo e Radar;
- `admin`: pode gerenciar conteúdo, perfis, comentários e logs.

O site público atual não possui rotas de login nem recursos ativos de favoritos/comentários para visitantes; por isso, continua anônimo e usa apenas a role de leitura. O painel administrativo é a primeira interface autenticada. Se o site passar a oferecer contas, favoritos ou comentários, deverá reutilizar este mesmo Neon Auth e o mesmo vínculo `auth_user_id`, sem criar outro cadastro de senhas.\n\nA senha nunca é armazenada em `public.usuarios`. `senha_hash` permanece apenas como coluna legada nullable e não deve ser usada.

## Credenciais PostgreSQL

| Consumidor | Role | Variável | Permissões |
|---|---|---|---|
| Site DigitalTech | `dt_site_read` | `DATABASE_URL` no projeto do site | SELECT em conteúdo público; EXECUTE na função restrita de cadastro de assinantes |
| Agente/pipelines | `dt_agent_rw` | `DATABASE_URL` no serviço FastAPI; secret `DT_AGENT_DATABASE_URL` nos workflows GitHub Actions (mapeado para `DATABASE_URL`) | CRUD operacional nas tabelas de conteúdo, Radar e distribuição |
| Painel administrativo | `dt_admin_api` | `ADMIN_DATABASE_URL` no serviço FastAPI | operações condicionadas a JWT e perfil RLS |
| Migrations/manutenção | `neondb_owner` | não configurar na aplicação | uso manual e controlado para migrations |

As três roles da aplicação não são superusuárias e não têm `BYPASSRLS`. Não reutilize `neondb_owner` em Vercel, GitHub Actions, FastAPI, site ou navegador. Não publique URLs de conexão, senhas ou tokens.

### Variáveis do serviço FastAPI

- `DATABASE_URL`: connection string da role `dt_agent_rw` no serviço FastAPI.
- GitHub Actions: os workflows atuais ainda leem o secret `DATABASE_URL`, que deve conter exclusivamente a connection string da role `dt_agent_rw`. A migração para o nome dedicado `DT_AGENT_DATABASE_URL` fica condicionada à confirmação de que o novo secret foi cadastrado; não adicionar fallback entre credenciais.
- `ADMIN_DATABASE_URL`: connection string direta (não pooled) da role `dt_admin_api`; o contexto RLS usa variável de sessão e precisa persistir entre commits da requisição.
- `NEON_AUTH_BASE_URL`: Auth URL da branch ativa.
- `NEON_AUTH_JWKS_URL`: URL JWKS da mesma branch.\n- `NEON_AUTH_ISSUER`: valor exato de `iss` emitido pelo Neon Auth.\n- `NEON_AUTH_AUDIENCE`: audiência exata esperada pela API.\n- `ADMIN_DATABASE_URL`: connection string direta da role `dt_admin_api`.
- `CORS_ORIGINS`: lista separada por vírgula com as origens exatas do painel; nunca use `*` com credenciais.

### Variáveis do site

O `DATABASE_URL` do projeto Vercel deve usar `dt_site_read`. A variável é consumida no servidor por `src/lib/db.ts`; não a renomeie para `VITE_*` nem a exponha ao bundle do navegador.

## Fluxo de autenticação do painel

1. O painel chama `/auth/config` e inicializa `@neon/auth`.
2. O usuário entra ou cria uma conta no Neon Auth. O cadastro exige verificação de e-mail.
3. O painel obtém o JWT e envia `Authorization: Bearer ...` nas chamadas `/api/*).
4. O middleware valida a assinatura EdDSA/Ed25519 com `NEON_AUTH_JWKS_URL`, expiração, emissor `iss`, audiência `aud`, papel `authenticated` e UUID `sub`. No Managed Better Auth do Neon, `iss` e `aud` são a origem de `NEON_AUTH_BASE_URL`, sem o caminho `/neondb/auth`.
5. `/api/me` usa uma sessão autenticada sem privilégio administrativo e cria o perfil como `leitor` no primeiro acesso. O backend aplica o UUID validado à conexão com `set_config('app.neon_user_id', ..., false)`.
6. Todas as demais rotas `/api/*` usam `get_admin_db`, que exige perfil `editor` ou `admin` antes de executar a operação. Isso também bloqueia chamadas de geração de conteúdo por contas leitoras.
7. As policies RLS consultam o perfil no PostgreSQL. Um usuário comum não pode elevar o próprio nível.
8. A conexão administrativa usa URL direta (sem PgBouncer/`-pooler`), mantém uma conexão física durante a requisição e limpa o contexto de usuário antes de devolver a conexão ao pool local do SQLAlchemy.

A chave `X-API-Key` permanece somente para endpoints máquina-a-máquina fora de `/api/*`; ela não é enviada pelo JavaScript do painel e não representa uma pessoa.

## Primeiro administrador

Após criar a conta e verificar o e-mail no ambiente de desenvolvimento, entre no painel uma vez para provisionar o perfil `leitor`. Depois, como operador do PostgreSQL, promova explicitamente o UUID correspondente:

```sql
UPDATE public.usuarios
SET nivel = 'admin', atualizado_em = NOW()
WHERE email = lower('EMAIL_VERIFICADO')
  AND auth_user_id IS NOT NULL;
```

Confirme que exatamente uma linha foi alterada. Não coloque esse SQL em endpoint público nem em rotina automática. Os demais usuários permanecem `leitor` até aprovação administrativa.

## RLS e integridade do Radar

A migration `database/migrations/005_neon_auth_security_hardening.sql` (após as migrations Radar `001`–`004`):
- remove grants amplos e concede privilégios por consumidor;
- restringe artigos/notícias publicados ao site;
- restringe Radar público a atualizações com status `aprovado`;
- permite ao agente operar as tabelas de coleta e distribuição;
- limita favoritos e comentários ao usuário proprietário, com moderação administrativa;
- restringe assinantes a uma função SQL de cadastro com validação; a role do site não recebe SELECT nem INSERT direto na tabela;
- vincula o perfil ao UUID Neon Auth;
- cria unicidade de sinal por `source_type + external_id`, ou por `source_type + source_url` quando `external_id` é vazio;
- valida período do sinal, classificação/status do Radar e tentativas não negativas;
- preserva a unicidade `radar_update_id + platform` e NÃO torna `correlation_id` único.

## Aplicação por ambiente

1. Criar as roles com senhas próprias na branch de destino.
2. Executar a migration como `neondb_owner`.
3. Configurar as variáveis do site, do serviço FastAPI e dos workflows separadamente.
4. Cadastrar a origem real do painel na lista de trusted origins do Neon Auth e em `CORS_ORIGINS`.
5. Testar login, logout, e-mail não verificado, perfil leitor, editor e admin; testar cada role diretamente no PostgreSQL.
6. Só depois repetir o procedimento em produção, com backup e janela de mudança.

O Neon Auth usa código OTP de seis dígitos porque o provedor SMTP compartilhado não suporta links de verificação. A tela do painel implementa envio, validação e reenvio do código. Em produção, o SMTP deve ser configurado de acordo com o checklist do Neon antes do uso com usuários reais.\n\nOs valores `NEON_AUTH_BASE_URL`, `NEON_AUTH_JWKS_URL`, `NEON_AUTH_ISSUER` e `NEON_AUTH_AUDIENCE` são específicos do ambiente. Obtenha-os na configuração da branch Neon de destino; não reutilize valores de desenvolvimento em produção. O backend falha de forma fechada se emissor, audiência ou JWKS não estiverem configurados.\n