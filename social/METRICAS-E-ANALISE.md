# Métricas e aprendizado

## 1. Princípio: o agente aprende com dados próprios, não com "melhor horário" de internet
Estudos de terceiros (Buffer, Sprout Social etc.) servem como **ponto de partida** `[HIPÓTESE]`.
A conta do DigitalTech tem público e fuso próprios; o agente deve **medir**.

## 2. O que medir
| Indicador | Origem | Observação |
|---|---|---|
| Impressões, alcance | API da rede | Disponibilidade varia por rede e permissão (ver cada `API-E-AUTOMACAO.md`) |
| Reações, comentários, compartilhamentos, salvamentos | API da rede | idem |
| **Cliques/visitas ao site** | UTM + analytics do site | **Fonte mais confiável**, independe da API social |
| Novos seguidores | API da rede | Quando disponível |

No LinkedIn, `r_member_social` é restrito `[OFICIAL]`; por isso as **UTMs são a métrica principal** de resultado.

## 3. UTM `[PROJETO]`
`utm_source=<rede>&utm_medium=social&utm_campaign=distribuicao_artigos&utm_content=artigo_<id>_v<versao>`
O site precisa registrar esses parâmetros (analytics ou tabela própria), senão a métrica não existe.

## 4. Janelas de coleta
D+1, D+3, D+7 (e D+30 opcional) em `social_metricas`. Coleta é leitura (GET): respeitar custo no X
(leitura de Posts custa por recurso `[OFICIAL]`; leituras do próprio dado são mais baratas) .

## 5. Como o agente otimiza horário e formato (sem inventar)
Método simples e auditável, adequado para volume baixo (1-3 posts/dia):
1. Definir **variantes** (ex.: horários 07:30, 12:00, 18:30 BRT; formatos retrato/horizontal; ganchos pergunta/fato).
2. **Alternar** variantes por artigo (rodízio), registrando em `social_experimentos`.
3. Após **N ≥ 8 posts por variante**, comparar mediana de impressões e de cliques UTM. Com menos dados, **não concluir**.
4. Estratégia *epsilon-greedy*: 80% do tempo usar a melhor variante atual, 20% explorar outras.
5. Nunca mudar duas variáveis ao mesmo tempo no mesmo experimento.

Limitação honesta: com poucos posts e tráfego pequeno, o ruído é maior que o efeito. O agente deve
reportar "inconclusivo" em vez de forçar uma conclusão.

## 6. Horários iniciais (ponto de partida, `[HIPÓTESE]`)
Fuso: America/Sao_Paulo. Partir de manhã de dia útil e fim de tarde, e deixar o experimento decidir.
Nenhum horário foi confirmado em fonte oficial da plataforma.

## 7. Relatório
Job semanal grava um resumo (MD ou tabela): top artigos por cliques UTM, melhor variante por rede, redes pausadas, custo no X.
