# Operação da automação de conteúdo

## Rotinas de produção

Os workflows `Gerar Notícias DigitalTech` e `Gerar Artigos DigitalTech` executam no GitHub Actions.

- Notícias: 07:07, 11:07, 15:07 e 19:07 UTC (04:07, 08:07, 12:07 e 16:07 em Brasília).
- Artigos: 09:17 e 17:17 UTC (06:17 e 14:17 em Brasília).
- Execução manual: disponível em **Actions** por `workflow_dispatch`.

Os eventos `push` em `main` só executam as rotinas de produção quando a mensagem do commit contém `[production-publish]`. Commits comuns são ignorados para evitar geração acidental de conteúdo. Essa condição não bloqueia os horários agendados nem a execução manual.

## Configuração necessária

- `DATABASE_URL`: conexão com o Neon de produção.
- `DIGITALTECH_PAT`: token com permissão de escrita no repositório `AdminFreitas/DigitalTech`.
- Pelo menos uma chave de provedor de IA configurada. A cadeia de fallback é definida por `FALLBACK_ORDER`.
- `GEMINI_API_KEY` e `GROQ_API_KEY` são atualmente fornecidas aos workflows. O limite TPM da Groq deve avançar para o próximo provedor sem retry curto.

## Provedores de IA e deduplicação
A OpenRouter usa `google/gemma-4-26b-a4b-it:free` por padrão, com `OPENROUTER_MAX_TOKENS=1800` e raciocínio desativado na requisição para preservar o orçamento de saída textual. O modelo é gratuito, mas continua sujeito aos limites de uso do provedor.


- A cadeia de fallback prioriza Groq, Gemini e OpenRouter. OpenRouter usa `OPENROUTER_MAX_TOKENS=1000` por padrão, limitado a 1.100 para respeitar a capacidade de reserva atualmente observada.
- Antes de chamar o LLM, o pipeline de notícias consulta `url_fonte` no Neon para não reescrever uma matéria já processada com outro título ou slug.

## Confirmação de publicação

A notícia só deve ser marcada como publicada depois da confirmação do commit no repositório do site. O campo `noticias.publicado_github_em` registra o momento dessa confirmação.

A ausência de notícias novas é uma condição esperada. Erros de geração, revisão, persistência ou publicação devem encerrar o job com falha, para não apresentar execução sem conteúdo como sucesso.

## Testes

O workflow `Testes do Agente DigitalTech` executa os testes automatizados em pushes e pull requests.