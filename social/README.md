# sociais/ — Distribuição automática de artigos do DigitalTech

> Documentação normativa para o agente **Agente-digitaltech**. O agente DEVE ler e obedecer estes arquivos
> antes de gerar ou publicar qualquer conteúdo em rede social.

Última revisão geral: **2026-12-26**

## Como ler os rótulos de confiança

Todo fato nestes documentos recebe um rótulo. O agente **só pode tratar como regra obrigatória** o que for `[OFICIAL]`.

| Rótulo | Significado |
|---|---|
| `[OFICIAL]` | Está escrito na documentação oficial da plataforma (fonte e data de leitura indicadas). |
| `[PROJETO]` | Decisão do projeto DigitalTech (regra interna, obrigatória para o agente). |
| `[BOA-PRÁTICA]` | Recomendação editorial comum, sem garantia da plataforma. |
| `[HIPÓTESE]` | Algo plausível que o agente deve **testar** com métricas, nunca tratar como verdade. |
| `[A-VALIDAR]` | Não foi confirmado numa fonte oficial nesta revisão. Confirmar antes de implementar. |

## Índice

| Arquivo | Conteúdo |
|---|---|
| `ESTRATEGIA-GERAL.md` | Objetivo, escopo, o que é possível e o que NÃO é (leitura obrigatória) |
| `AUDITORIA-DO-REPOSITORIO.md` | O que o código atual faz de fato e os problemas encontrados |
| `POLITICA-GLOBAL-DE-SEGURANCA.md` | Regras que valem para todas as redes (anti-bloqueio, anti-duplicação, kill switch) |
| `FLUXO-DE-DISTRIBUICAO.md` | Pipeline do artigo à publicação, máquina de estados, quality gates automáticos |
| `PADRAO-DE-CONTEUDO.md` | Como adaptar o artigo para cada rede, imagens, UTM, proibições |
| `METRICAS-E-ANALISE.md` | O que medir, como o agente aprende horários/formatos sem inventar |
| `sql/001_social_distribuicao.sql` | Modelagem PostgreSQL (substitui `linkedin_shares` por tabela multi-rede) |
| `<rede>/DIRETRIZES-E-POLITICAS.md` | Regras e limites da rede (evitar bloqueio) |
| `<rede>/ALGORITMO-E-DISTRIBUICAO.md` | Como a rede entrega conteúdo, formatos, horários (o "SEO" da rede) |
| `<rede>/API-E-AUTOMACAO.md` | API oficial, permissões, limites, viabilidade de publicação 100% automática |

## Resumo de viabilidade (publicação 100% automática, sem aprovação humana)

| Rede | Viável hoje? | Motivo central |
|---|---|---|
| LinkedIn | Sim (perfil pessoal) | `w_member_social` permite post textual ou com imagem nativa; imagem é opcional quando não há capa licenciada |
| Facebook | Sim (Página) | Pages API publica foto + texto; precisa Página e token de Página |
| Instagram | Sim (conta profissional própria) | Standard Access basta para conta própria |
| X | **Não, por requisito de custo zero** | A criação via API custa US$ 0,015 mesmo sem URL; com URL, US$ 0,20. Não ativar API paga. |
| Pinterest | Sim, **após aprovar Standard access** | Em Trial os Pins ficam visíveis só ao criador |
| TikTok | **Não como rotina pública 100% autônoma no estado atual** | Sem auditoria, Direct Post fica privado; o fluxo exige consentimento explícito do criador. Fotos e vídeos são suportados após cumprir os requisitos oficiais. |
