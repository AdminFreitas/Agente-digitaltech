# Estratégia geral

## 1. Objetivo
Transformar cada **artigo** publicado no DigitalTech em publicações nativas com texto adaptado e imagem licenciada quando disponível e adequada. O LinkedIn mantém fallback textual quando não houver imagem; Instagram continua exigindo mídia. `[PROJETO]`

## 2. Escopo
- Entram: **artigos** (`artigos.status = 'publicado'`). `[PROJETO]`
- Ficam fora: **notícias**. `[PROJETO]`
- Publicação **100% automática**, sem aprovação humana. `[PROJETO]`
  - A segurança vem de **gates automáticos** (ver `FLUXO-DE-DISTRIBUICAO.md`), não de um humano no meio.

## 3. Formato de publicação no LinkedIn
Quando existe imagem licenciada e validada, o agente publica um post com `content.media` e coloca o link no texto. Sem imagem, publica somente `commentary`, formato orgânico aceito pela Posts API. Não cria imagens genéricas nem bloqueia o artigo no LinkedIn apenas pela ausência de capa.

## 4. O que NÃO é possível prometer (honestidade obrigatória)
1. **Nenhuma plataforma publica uma fórmula que garanta viralização.** `[OFICIAL]` em termos gerais: as
   páginas oficiais descrevem sinais, não pesos. Qualquer "melhor horário" é `[HIPÓTESE]` até o agente medir.
2. Crescimento orgânico depende de qualidade, consistência e público. O agente otimiza **chances**, não resultados.
3. Automatizar volume e repetição **reduz** alcance e arrisca bloqueio. O LinkedIn declarou, em 12/03/2026,
   que está reduzindo conteúdo genérico/reciclado e engagement bait. `[OFICIAL]`
4. TikTok público e 100% autônomo **não deve ser ativado** sem auditoria do app e implementação do fluxo de consulta/consentimento explícito do criador exigido pela Content Posting API (ver `tiktok/`).

## 4.1 Decisão de arquitetura: automático ≠ sem controle
"Sem aprovação humana" é mantido, mas o agente precisa de:
- **Kill switch** (variável de ambiente/flag no banco) que pausa tudo;
- **Circuit breaker**: após N erros de política/autenticação, a rede é pausada sozinha;
- **Orçamento diário** por rede; nenhuma integração pode gerar cobrança, crédito pago ou auto-recharge;
- **Log de auditoria** imutável de tudo que foi publicado.
Humano só é notificado (e-mail/alerta) em falha, nunca para liberar publicação.

## 5. Ordem de implementação recomendada
| Fase | Entrega | Por quê |
|---|---|---|
| 0 | Corrigir problemas da `AUDITORIA-DO-REPOSITORIO.md` | Hoje nada chama o módulo social |
| 1 | Banco: `sql/001_social_distribuicao.sql` | Modelar primeiro (prioridade do projeto) |
| 2 | LinkedIn com imagem quando disponível e fallback textual | Mantém distribuição sem inventar ou exigir mídia |
| 3 | Facebook + Instagram (mesma família Meta) | Reaproveitam app e tokens |
| 4 | X fora da automação | API cobra por post, inclusive sem URL; incompatível com custo zero |
| 5 | Pinterest (após Standard access) | Depende de aprovação |
| 6 | TikTok | Só com decisão sobre auditoria/modo rascunho |
| 7 | Métricas e otimização | Precisa de dados reais acumulados |

Ativar somente redes com publicação oficial sem custo e uma a uma, não todas de uma vez: um erro de política derruba só uma.
