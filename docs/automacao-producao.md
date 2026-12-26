# Operação da automação de conteúdo

## Rotinas de produção

Os workflows `Gerar Notícias DigitalTech` e `Gerar Artigos DigitalTech` executam no GitHub Actions.

- Notícias: **10:27 UTC (07:27 em Brasília)** — uma execução agendada por dia.
- Artigos: **12:41 UTC (09:41 em Brasília)** — tentativa principal diária; **15:41 UTC (12:41 em Brasília)** — segunda tentativa de recuperação no mesmo dia. A cota diária transacional mantém o máximo de um artigo publicado por dia e transforma a segunda execução em encerramento sem duplicação quando a primeira já publicou.
- Execução manual: disponível em **Actions** por `workflow_dispatch`.

Os horários dos workflows são definidos em UTC pelo GitHub Actions. Brasília utiliza UTC-3. As janelas históricas de quatro execuções diárias de notícias e os horários antigos de artigos foram substituídos pela tentativa principal e pela retentativa de recuperação descritas acima. A execução das 12:41 é uma retentativa, não uma segunda cota de publicação.

Os eventos `push` em `main` só executam as rotinas de produção quando a mensagem do commit contém `[production-publish]`. Commits comuns são ignorados para evitar geração acidental de conteúdo. Essa condição não bloqueia os horários agendados nem a execução manual.

## Configuração necessária

- `DATABASE_URL`: conexão com o Neon de produção.
- `DIGITALTECH_PAT`: token com permissão de escrita no repositório `AdminFreitas/DigitalTech`.
- Pelo menos uma chave de provedor de IA configurada. A cadeia de fallback é definida por `FALLBACK_ORDER`.
- `GEMINI_API_KEY` e `GROQ_API_KEY` são atualmente fornecidas aos workflows. O limite TPM da Groq deve avançar para o próximo provedor sem retry curto.

## Provedores de IA e deduplicação
Os workflows de geração de notícias e artigos compartilham o mesmo grupo de concorrência (`digitaltech-geracao-conteudo`). Assim, não executam chamadas de IA em paralelo, reduzindo colisões nos limites TPM e de requisições dos provedores.

A OpenRouter usa `nvidia/nemotron-3.5-lightning:free` como modelo primário e tenta, em sequência, `google/gemma-4-26b-a4b-it:free` e `openrouter/free` quando o provedor atual falha. A requisição desativa raciocínio para preservar a saída textual. Todos são modelos gratuitos, sujeitos a limites e disponibilidade dos provedores. A rotina `Validar OpenRouter gratuito` executa uma chamada real isolada, sem gravar conteúdo no Neon.


- A cadeia de fallback prioriza Groq e OpenRouter; Gemini fica como alternativa seguinte, pois o limite gratuito diário foi atingido durante a validação. A OpenRouter usa NVIDIA Nemotron 3.5 Lightning (free) como modelo primário, com alternativas gratuitas do Google e do roteador OpenRouter. O limite de saída padrão é `OPENROUTER_MAX_TOKENS=1800`.
- Antes de chamar o LLM, o pipeline de notícias consulta `url_fonte` no Neon para não reescrever uma matéria já processada com outro título ou slug.

## Confirmação de publicação

A notícia só deve ser marcada como publicada depois da confirmação do commit no repositório do site. O campo `noticias.publicado_github_em` registra o momento dessa confirmação.

A ausência de notícias novas é uma condição esperada. Erros de geração, revisão, persistência ou publicação devem encerrar o job com falha, para não apresentar execução sem conteúdo como sucesso.

## Testes

O workflow `Testes do Agente DigitalTech` executa os testes automatizados em pushes e pull requests.