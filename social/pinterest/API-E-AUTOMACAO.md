# Pinterest — API e automação

## Viabilidade 100% automática: SIM, **depois de obter Standard access** `[OFICIAL]`
Fonte: developers.pinterest.com/docs/key-concepts/access-tiers/ (lida 2026-12-04).

## Trial vs Standard `[OFICIAL]`
| | Trial | Standard |
|---|---|---|
| Criar Pins | Sim, mas **visíveis só ao criador** (sandbox) | Sim, públicos |
| Rate limit | Por dia, por app | Mais granular e maior (por minuto/usuário/app) |

**Consequência:** em Trial o agente "publica", mas ninguém vê. Não conta como entrega.

## Como subir para Standard `[OFICIAL]`
- App já aprovado em Trial e em conformidade com as Developer Guidelines.
- **Vídeo de demonstração** do app fazendo uma ação com a API, mostrando o **fluxo OAuth** e que não guarda dados sensíveis.
- Mesmo sendo o único usuário, o vídeo do OAuth é exigido (aceitam gravação de terminal ou Postman).
- Negações comuns: vídeo sem autenticação, sem integração real, ou uso de login/cookies em vez de OAuth.

## Aviso para apps novos `[OFICIAL]`
App registrado a partir de **14/09/2026** pode receber HTTP 403 `PINNER_DATA_ACCESS_DENIED` ao ler boards/Pins sem
autorização para usuários não business. Leia o changelog antes de depender de leituras. Criar Pins para a própria conta Business tende a não ser afetado, mas isso é `[A-VALIDAR]`.

## Escopos `[A-VALIDAR]` (conferir em "set up authentication")
Pelo menos escopos de escrita de Pins e leitura de boards (ex.: `pins:write`, `boards:read`).

## Fluxo técnico
Criar/obter board → upload/URL de mídia → `POST /v5/pins` com `link`, `title`, `description`, `board_id`.
Campos e limites de tamanho: `[A-VALIDAR]` em developers.pinterest.com/docs/api/v5/pins-create/.

## Testes
Em Trial, validar o fluxo e apagar os Pins de teste; só ativar publicação real após Standard.

## Fonte
developers.pinterest.com/docs/key-concepts/access-tiers/ (2026-12-04)
