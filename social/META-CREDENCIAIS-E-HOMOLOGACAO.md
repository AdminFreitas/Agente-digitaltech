# Credenciais e homologação — Facebook e Instagram

Os dois publicadores usam a Meta Graph API oficial, a persistência central `social_publicacoes` e a auditoria `social_auditoria`. Não crie tabelas legadas `facebook_shares` ou `instagram_shares`.

## Secrets do GitHub

A Meta não fornece uma API Key simples para esse fluxo: a autenticação é feita com **Access Tokens** vinculados ao App e aos ativos. Configure os valores em **Settings → Secrets and variables → Actions**. Nunca grave tokens no código, issues, logs ou Neon.

| Secret | Valor |
|---|---|
| `FACEBOOK_ACCESS_TOKEN` | Page Access Token da Página DigitalTech |
| `FACEBOOK_PAGE_ID` | ID numérico da Página |
| `INSTAGRAM_ACCESS_TOKEN` | Token autorizado a publicar na conta profissional |
| `INSTAGRAM_BUSINESS_ACCOUNT_ID` | ID da conta profissional do Instagram |
| `META_GRAPH_API_VERSION` | O workflow usa `v27.0`; não é segredo |
| `DATABASE_URL` | Já existente; conexão do Neon de produção |

Esta implementação usa exclusivamente o fluxo **Facebook Login** e o host `graph.facebook.com`. A conta profissional do Instagram precisa estar vinculada à Página do Facebook. O Page Access Token pode ser cadastrado também em `INSTAGRAM_ACCESS_TOKEN`, desde que tenha as permissões de Instagram necessárias. O fluxo alternativo Instagram Login (host `graph.instagram.com`) não está implementado neste código.

## Permissões e requisitos

- **Facebook Pages:** Page Access Token de uma pessoa com tarefa/permissão de criar conteúdo na Página; permissões `pages_manage_posts`, `pages_read_engagement` e `pages_show_list`.
- **Instagram:** conta profissional (Business ou Creator) vinculada à Página; permissões `instagram_basic` e `instagram_content_publish`, além das permissões de Página exigidas pelo fluxo. Conclua eventual Page Publishing Authorization.
- O App Meta precisa estar ativo e com os níveis de acesso/revisão exigidos para os usuários e ativos que serão administrados. Para Instagram com Facebook Login, a documentação da Meta lista `instagram_basic`, `instagram_content_publish` e `pages_read_engagement`. Conclua eventual Page Publishing Authorization. A aprovação depende da configuração real do App e da conta; o código não consegue concedê-la.

## Workflows

- `publicar-facebook.yml` e `publicar-instagram.yml` são somente `workflow_dispatch`; não possuem cron.
- A ação padrão é `validar`: testa token e ID do ativo sem criar container nem publicar.
- A ação `publicar` exige `article_id`; o código consulta o Neon e só aceita `artigos.status='publicado'` com slug, resumo e capa.
- Ambos os modos executam os testes automatizados antes da chamada externa.
- A rede precisa estar ativa em `social_redes`. Facebook e Instagram permanecem inativos por padrão até a homologação.
- A chave de idempotência é a restrição única por artigo/rede/conta/versão. Estados `publicado`, `enviando` e `requer_conferencia` bloqueiam repetição.
- Timeout ou resposta ambígua gera `requer_conferencia`; não há retry automático.
- HTTP 401/403 pausa a rede em `social_redes`. Corrija a permissão/token e reative somente após teste.

## Homologação

1. Adicione os Secrets sem compartilhá-los no chat.
2. Confirme que a Meta liberou as permissões e que os IDs pertencem aos ativos corretos.
3. Valide primeiro com uma Página/conta de teste ou publicação autorizada de baixo risco.
4. Ative a rede no Neon somente após a validação de credenciais e permissões:
   `UPDATE social_redes SET ativa=TRUE, motivo_pausa=NULL, pausada_em=NULL WHERE codigo='facebook';`
   e, separadamente, `codigo='instagram'`.
5. Execute o workflow manual com o ID de um artigo publicado e confira o post na plataforma e o registro em `social_publicacoes`/ `social_auditoria`.
6. Só depois de homologação real deve ser avaliada a distribuição automática por agendamento.

Não execute os comandos de ativação antes da aprovação e do teste. A ativação não é feita automaticamente pelo workflow.

## Endpoints

- Facebook: publicação de foto na Página em `/{page-id}/photos`, com a imagem hospedada publicamente e a URL rastreável no texto.
- Instagram: criação de container em `/{ig-user-id}/media` e publicação em `/{ig-user-id}/media_publish`. A capa precisa estar em JPEG e publicamente acessível por HTTPS. A Meta busca a imagem no servidor público durante a publicação.
- A ação `validar` confirma token e ID do ativo, mas não prova sozinha que a permissão de publicação foi concedida. A permissão efetiva só fica comprovada após a homologação controlada de uma publicação real.
- A renovação automática do token ainda não está implementada. Se o token expirar ou for revogado, atualize o Secret; HTTP 401/403 pausa a rede automaticamente e exige reativação depois da correção.
- Versão Graph API configurada: `v27.0` (confirmar novamente ao homologar, pois a Meta versiona e descontinua versões).

Referências oficiais:
- https://developers.facebook.com/docs/graph-api/
- https://developers.facebook.com/docs/graph-api/reference/page/feed/
- https://developers.facebook.com/docs/graph-api/reference/page/photos/
- https://developers.facebook.com/docs/instagram-platform/content-publishing/
