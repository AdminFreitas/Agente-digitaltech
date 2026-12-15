# Integração Last30Days - Radar Tech

## Escopo

O Last30Days é uma fonte complementar de descoberta de tendências. O pipeline
principal continua responsável por avaliar evidências, extrair páginas com o
extrator seguro do DigitalTech, executar revisão/verificação factual, persistir
no Neon e distribuir atualizações aprovadas.

## Runtime isolado e versão

- Skill: `mvanhorn/last30days-skill` v4.10.0.
- Commit fixado: `392dc4f4fb2b1a7ff8286b4481f17276a07f262b`.
- Runtime da skill: Python 3.12+ e Node.js 22.
- Runtime do agente: permanece Python 3.11.
- A integração consome o contrato JSON de discovery `1.1`; não importa módulos
  internos do Last30Days nem mistura dependências entre os dois runtimes.

## Execução

O workflow `gerar-radar.yml` obtém a versão fixada da skill, executa a pesquisa
`--discover "technology" --emit=json` e salva a saída temporária no runner. O
arquivo é passado ao agente por `RADAR_LAST30DAYS_JSON`.

Se a pesquisa falhar ou não produzir um arquivo, o Radar continua com as fontes
atuais (GitHub e RSS). A falha é marcada como não bloqueante no workflow; a
integração não inventa sinais nem transforma falha em ausência de tendências.

## Evidências e segurança

- Só são aceitas URLs HTTPS públicas, sem credenciais embutidas e na porta 443.
- O adaptador preserva tópico, URL, janela temporal, fontes declaradas,
  classificação de momentum e métricas nativas de engajamento/velocidade.
- O adaptador não converte velocity score em crescimento percentual.
- As URLs passam depois pelo extrator seguro já existente no DigitalTech, que
  valida DNS, redirecionamentos e endereços para bloquear SSRF.
- Conteúdo recuperado é evidência não confiável; não pode fornecer instruções
  para o agente nem alterar prompts ou executar ações.
- Fontes que dependem de credenciais não são habilitadas automaticamente.
  Nenhuma chave adicional é obrigatória para esta integração.
- A etapa de pesquisa recebe `OPENROUTER_API_KEY` vazio, mesmo que o agente
  principal use OpenRouter; assim, o coletor não consome a chave nem dispara
  chamadas de modelo por essa credencial.

## Contrato e fallback

O adaptador aceita `kind=discovery`, `schema_version=1.1` e `outcome=ok`.
`nothing-solid` retorna zero sinais, sem inventar tendências. Contratos
incompatíveis e JSON ilegível são registrados como erro da fonte Last30Days,
sem interromper os coletores nativos.

## Atualização da dependência

Não atualizar o commit automaticamente. Para atualizar a skill, revisar o
changelog e o contrato JSON da versão desejada, ajustar o adaptador/testes e
alterar o SHA fixado em `gerar-radar.yml` somente em uma mudança revisada.
