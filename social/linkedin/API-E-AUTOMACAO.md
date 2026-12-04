# LinkedIn — API e automação

## Viabilidade de publicação 100% automática: SIM (perfil pessoal) `[OFICIAL]`
`w_member_social` permite postar em nome do membro autenticado; posts de imagem são suportados
(Posts API, learn.microsoft.com, atualizada 13/05/2026).

## Correção do problema original
Hoje: `content.article` + `thumbnail` → cartão de link pequeno. A doc diz que no article post a API
**não faz scraping da URL**; o parceiro informa `thumbnail`, `title` e `description`.

Mudar para **post de imagem**: upload (Images API, já implementado em `_fazer_upload_imagem`) e
publicar com `content.media` + link no `commentary`:

```json
{
  "author": "urn:li:person:XXXX",
  "commentary": "<gancho>\n\n<pontos>\n\nLeia: https://digitaltech.digital/artigos/<slug>?utm_source=linkedin&...",
  "visibility": "PUBLIC",
  "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
  "content": {"media": {"id": "urn:li:image:XXXX"}},
  "lifecycleState": "PUBLISHED",
  "isReshareDisabledByAuthor": false
}
```
- A doc mostra `content.media.id` no exemplo de vídeo e diz que post de imagem usa o `urn:li:image:{id}`
  da Images API. O exemplo exato de imagem e o campo de texto alternativo (`altText`): `[A-VALIDAR]` no schema
  (post-api-schema). **Teste com um post real antes de ativar.**
- Sucesso: **201** + header `x-restli-id` com o ID do post. `[OFICIAL]`
- Caracteres especiais no `commentary` seguem o formato "little text": `[A-VALIDAR]`.

## URGENTE: versão da API `[OFICIAL]`
O código usa `LINKEDIN_API_VERSION = "202601"`; a doc avisa que será **desativada em 15/01/2027**.
Migrar para versão atual (`YYYYMM`) e retestar upload + post.

## Autenticação
- OAuth 2.0 3-legged; guardar expiração do token e alertar antes (validade exata `[A-VALIDAR]`).
- `LINKEDIN_PERSON_URN` obrigatório (`urn:li:person:{id}`).
- `r_member_social` é **restrito** (só usuários aprovados) `[OFICIAL]` → métricas do post podem não estar
  disponíveis; planejar medição por UTM/analytics do site (ver `../METRICAS-E-ANALISE.md`).

## Limites e erros `[OFICIAL]`
| HTTP | Significado | Ação do agente |
|---|---|---|
| 400 | URN/campo inválido, texto longo | `erro_permanente` |
| 401 | Token vazio/expirado | circuit breaker |
| 403 | Permissão insuficiente | circuit breaker |
| 409 | Conflito de escrita | retry |
| 429 | Limite excedido | backoff |
| 5xx | Falha do LinkedIn | retry + reconciliação |

Cotas numéricas: `[A-VALIDAR]` no portal do desenvolvedor. Teto do projeto: 1 post/dia.

## Testes
- Unitário: montagem do payload (sem rede).
- Integração: 1 post de teste e remoção via `DELETE /rest/posts/{urn}` (204).
- Falhas: imagem inexistente, WebP (já convertido), texto longo, 401, 429, queda após o 201.

## Fontes
learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api (2026-12-04) ·
news.linkedin.com/2026/ImprovingTheFeed (2026-12-04)
