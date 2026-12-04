# X — API e automação

## Viabilidade 100% automática: SIM, **com custo por post** `[OFICIAL]`
Fonte: docs.x.com/x-api/getting-started/pricing (lida 2026-12-04).

## Preço (pay-per-usage) `[OFICIAL]`
| Ação | Custo |
|---|---|
| Post: Create (sem URL) | US$ 0,015 por requisição |
| **Post: Create (com URL)** | **US$ 0,200 por requisição** (≈ 13x) |
| Post: Read | US$ 0,005 por recurso |
| Leituras dos próprios dados ("Owned Reads") | US$ 0,001 por recurso |

"Prices are subject to change": conferir no Developer Console antes de ativar.

### Consequência de projeto
Com 3 posts/dia **todos com URL**: ≈ US$ 0,60/dia ≈ US$ 18/mês. Sem URL: ≈ US$ 1,35/mês.
Decisão sugerida `[PROJETO]`: **post com URL** só para artigos de maior potencial (ex.: 1 por dia) e os demais
sem URL (ideia + imagem). Definir `X_ORCAMENTO_MENSAL_USD` e deixar o agente **parar** ao atingir o teto
(a API também permite *spending limit* no console `[OFICIAL]`).
Não se sabe se uma **resposta** contendo URL também é cobrada como "com URL"; assumir que sim até testar. `[A-VALIDAR]`

## Créditos
Compra de créditos no Developer Console; **auto-recharge** com limites de segurança (1 recarga por 5 min; pausa com saldo zero ou negativo). Se o saldo zerar, as chamadas são bloqueadas: tratar como erro operacional (alerta), não como violação.

## Autenticação e mídia
Para postar com imagem é preciso enviar mídia pela API de mídia e depois criar o post com o `media_id`. Endpoints,
tamanhos e formatos: `[A-VALIDAR]` (docs.x.com/x-api/media). Contagem de caracteres: usar a regra oficial de
contagem do X (URLs contam de forma especial) `[A-VALIDAR]` em docs.x.com/fundamentals/counting-characters.

## Limites
`[A-VALIDAR]` em docs.x.com/x-api/fundamentals/rate-limits. Tratar 429 com backoff.

## Testes
Conta de teste com orçamento pequeno; testar post com e sem URL e medir o custo real no console; testar saldo zerado.

## Fonte
docs.x.com/x-api/getting-started/pricing (2026-12-04)
