# Instagram — API e automação

## Viabilidade 100% automática: SIM, em conta profissional própria `[OFICIAL]`
Fonte: developers.facebook.com/docs/instagram-platform/overview (lida 2026-12-04).

## Duas configurações `[OFICIAL]`
| | Login do Instagram (Business Login) | Login do Facebook (Facebook Login for Business) |
|---|---|---|
| Exige Página do Facebook | Não | **Sim** (conta IG ligada a uma Página) |
| Host | `graph.instagram.com` | `graph.facebook.com` |
| Permissão de publicação | `instagram_business_content_publish` | `instagram_content_publish` |

Como o projeto já terá Página do Facebook, a segunda opção reaproveita app e tokens. Escolha final: decisão de arquitetura a registrar.

## Tokens `[OFICIAL]`
Código de autorização vale 1 h; token curto 1 h; **token longo 60 dias, renovável antes de expirar**.
Para app que serve só a própria conta, não é necessário implementar fluxo de login completo, mas é preciso
obter ID/segredo do app e token longo. O agente deve renovar o token **automaticamente antes dos 60 dias** e alertar se falhar.

## Fluxo de publicação (container + publish)
O fluxo oficial costuma ser em 2 passos (criar *media container* com `image_url` e depois publicar). O
detalhe exato de endpoints/parâmetros e formatos de imagem aceitos: `[A-VALIDAR]` na referência de
"Content Publishing". A imagem precisa estar em URL pública.

## Limites `[OFICIAL]` / `[A-VALIDAR]`
- Limite de chamadas: `4800 × impressões` (24 h). `[OFICIAL]`
- Limite diário de **posts por API**: `[A-VALIDAR]`.

## Testes
Conta profissional de teste; verificar token longo e renovação; testar imagem inacessível; reconciliar via listagem de mídia após queda.

## Fonte
developers.facebook.com/docs/instagram-platform/overview (2026-12-04)
