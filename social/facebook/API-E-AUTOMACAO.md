# Facebook — API e automação

## Viabilidade 100% automática: SIM, em **Página** `[OFICIAL]`
Fonte: developers.facebook.com/documentation/pages-api/posts (lida 2026-12-04).

## Endpoints `[OFICIAL]`
| Ação | Chamada |
|---|---|
| Post de texto/link | `POST /{page_id}/feed` com `message`, `link`, `published` |
| **Post de foto** | `POST /{page_id}/photos` com `url` da imagem (retorna `id` e `post_id`) |
| Agendar | `published=false` + `scheduled_publish_time` (entre 10 min e 30 dias à frente) |
| Apagar | `DELETE /{page_post_id}` |
| Editar | só posts criados pelo mesmo app |

A versão da Graph API no exemplo da doc é `v27.0`; confirmar a versão vigente e fixar no código. `[A-VALIDAR]`

## Recomendação
Usar `/photos` com a imagem do criativo e `message` com o texto + link (com UTM). A imagem deve estar em
URL **pública** acessível pelo Facebook. Tamanho/limites de `message`: `[A-VALIDAR]`.

## Tokens
Token de Página (long-lived) para app que serve só sua própria Página: confirmar o fluxo de obtenção e a
validade. `[A-VALIDAR]`. Guardar expiração e alertar.

## Erros e circuit breaker
Códigos de erro da Graph API e tratamento: consultar a doc de erros. `[A-VALIDAR]`. Regra do projeto:
erro de token/permissão → pausa a rede; erro de rede/5xx → retry com reconciliação (buscar `/{page_id}/feed`).

## Testes
Publicar em Página de teste; checar idempotência (reconciliar após queda simulada); testar imagem inacessível.

## Fontes
developers.facebook.com/documentation/pages-api/posts (2026-12-04)
