# LinkedIn — Como a distribuição funciona

## O que a plataforma afirma `[OFICIAL]`
Fonte: news.linkedin.com/2026/ImprovingTheFeed (12/03/2026).
- O Feed usa modelos de recomendação generativos (*Generative Recommenders*) com LLMs para entender
  **sobre o que o post fala** e como os interesses do membro mudam.
- Sinais citados: setor, habilidades, experiência, geografia e como o membro engaja com conteúdo ao longo do tempo.
- Menos distribuição para conteúdo genérico, reciclado e engagement bait; vídeo que não combina com o texto é desfavorecido.

## Implicações para o agente `[BOA-PRÁTICA]` (inferência, não garantia)
- O sistema "lê" o post: o **tema precisa estar claro no texto**, não só na imagem.
- Insight real > resumo genérico. Escrever 1 ideia útil que se sustente sem clicar.
- Consistência de tema no perfil ajuda a plataforma a saber para quem entregar. `[HIPÓTESE]`

## Hipóteses para testar (NÃO tratar como fato)
| Hipótese | Como testar |
|---|---|
| Link no corpo reduz alcance versus link em comentário | Alternar por artigo; comparar impressões e cliques |
| Imagem retrato (1080x1350) rende mais que 1200x627 | Alternar formato |
| Manhã em dia útil rende mais | Experimentos de horário (ver `../METRICAS-E-ANALISE.md`) |
| Pergunta genuína gera mais comentários | Alternar gancho |

Muitos guias na internet afirmam essas regras como certas. **Nenhuma consta na documentação oficial lida
nesta revisão.** O agente deve medir.

## Formato inicial `[PROJETO]`
Post de **imagem** (criativo próprio) + texto de 600-1.200 caracteres + link no texto.
Limites exatos de caracteres e imagem: `[A-VALIDAR]`.
