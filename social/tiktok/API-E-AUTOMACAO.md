# TikTok — API e automação

## Viabilidade 100% automática e **pública**: NÃO, no modelo atual `[OFICIAL]`
Fonte: developers.tiktok.com/docs/en/content-sharing-guidelines (atualizada 04/08/2026, lida 2026-12-04).

| Cenário | Resultado |
|---|---|
| App sem auditoria | Só posts `SELF_ONLY`; até 5 usuários/24 h; contas privadas |
| Auditoria para uso em contas próprias/equipe | Descrito como "não aceitável" |
| Auditado | Cap de posts por criador/24 h (≈15) e UX obrigatória com decisões do usuário |

## Opções realistas (decisão do Michel)
| Opção | Prós | Contras |
|---|---|---|
| A. **Deixar TikTok fora da fase 1** (recomendado) | Sem risco de política; foco nas 5 redes viáveis | Sem presença automática no TikTok |
| B. Gerar o vídeo automaticamente e enviar como **rascunho/upload** para finalização manual no app | Aproveita pipeline de vídeo | Não é "sem humano"; endpoint e escopo `[A-VALIDAR]` (docs de Content Posting API, upload vs direct post) |
| C. Pedir auditoria | Possível acesso público | Provável reprovação pelo critério de "conta própria"; exige UX completa |

Recomendação direta: **opção A agora, B depois**, e só se houver demanda real. Não construir TikTok sobre promessa de postagem pública autônoma.

## Segredo
`client_secret` não pode ser compartilhado nem embutido em projeto open source `[OFICIAL]` — relevante porque o repositório é público: usar só GitHub Secrets/variáveis de ambiente.

## Fonte
developers.tiktok.com/docs/en/content-sharing-guidelines (2026-12-04)
