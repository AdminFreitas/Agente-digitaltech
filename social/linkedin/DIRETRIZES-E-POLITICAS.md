# LinkedIn — Diretrizes e políticas

Leitura em 2026-12-04.

## Regras
| Regra | Tipo | Fonte |
|---|---|---|
| O LinkedIn combate comentário automatizado, pods de engajamento e ferramentas de terceiros não autorizadas | `[OFICIAL]` | news.linkedin.com/2026/ImprovingTheFeed (12/03/2026) |
| O LinkedIn reduz conteúdo reciclado/repetitivo e engagement bait ("comente para concordar") | `[OFICIAL]` | idem |
| Publicar via Posts API com permissão `w_member_social` (membro) ou `w_organization_social` (página) | `[OFICIAL]` | learn.microsoft.com Posts API (atualizada 13/05/2026) |
| Automação por navegador/scraper/bot de interface | `[A-VALIDAR]` nos termos do LinkedIn (a página dos termos não pôde ser lida nesta revisão); **proibido pelo projeto** | `[PROJETO]` |

## O agente DEVE
- Postar só via API oficial, na conta autorizada.
- Não comentar, curtir ou conectar automaticamente em posts de terceiros.

## O agente NÃO PODE
- Pedir engajamento artificial; republicar o mesmo texto; usar pod; automatizar interações.

## Antes de ativar
Ler os Termos da API do LinkedIn (legal.linkedin.com/api-terms-of-use) e confirmar que publicar no
**próprio perfil** com `w_member_social` é uso permitido para o seu caso. `[A-VALIDAR]`
