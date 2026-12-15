# Operação da automação de conteúdo

## Rotinas de produção

Os workflows `Gerar Notícias DigitalTech`, `Gerar Artigos DigitalTech` e `Radar Tech DigitalTech` executam no GitHub Actions.

- Notícias: 07:07, 11:07, 15:07 e 19:07 UTC (04:07, 08:07, 12:07 e 16:07 em Brasília).
- Artigos: 09:17 e 17:17 UTC (06:17 e 14:17 em Brasília).
- Radar Tech: 10:17 e 22:17 UTC (07:17 e 19:17 em Brasília).
- Execução técnica sob demanda: disponível nos workflows de geração por `workflow_dispatch`; a distribuição social de produção ocorre automaticamente após os gatilhos programados.

Os eventos `push` em `main` só executam as rotinas de produção quando a mensagem do commit contém `[production-publish]`. Commits comuns são ignorados para evitar geração acidental de conteúdo. Essa condição não bloqueia os horários agendados nem a execução sob demanda.

## Publicação social automática

### Artigos

Depois que o artigo é confirmado no GitHub/site e marcado como publicado no Neon, `agents.publisher.publicar()` chama automaticamente `social.social_service.publicar_artigo_linkedin()`. A publicação usa imagem nativa, texto editorial, URL com UTM e registro idempotente no banco. Falha na rede social é registrada sem desfazer a publicação do artigo no site.

Não existe workflow manual de publicação de artigos no LinkedIn. A distribuição faz parte do pipeline automático de artigos.

### Radar Tech

O workflow `gerar-radar.yml` possui agendamento próprio e executa, em sequência:

1. geração e persistência das atualizações do Radar;
2. validação/aprovação factual conforme o pipeline;
3. distribuição das atualizações aprovadas por `scripts/rodar_distribuicao_radar.py`.

O distribuidor processa atualizações aprovadas e verificadas e tenta publicá-las automaticamente em LinkedIn, Facebook e Instagram. O controle de idempotência e tentativas fica em `radar_social_publications`; uma publicação confirmada não deve ser enviada novamente. Instagram exige imagem pública e confirmação do processamento do container antes da publicação.

A integração Meta usa a Graph API para Facebook e Instagram. São necessárias credenciais próprias e válidas para cada destino; a presença dos nomes de secrets no workflow não comprova que os valores estejam configurados nem que as permissões dos tokens estejam válidas.

### Credenciais sociais

- LinkedIn: `LINKEDIN_ACCESS_TOKEN` e `LINKEDIN_PERSON_URN`.
- Facebook: `FACEBOOK_ACCESS_TOKEN` e `FACEBOOK_PAGE_ID`.
- Instagram: `INSTAGRAM_ACCESS_TOKEN` e `INSTAGRAM_BUSINESS_ACCOUNT_ID`.
- Versão da Meta Graph API: `META_GRAPH_API_VERSION`.

Os tokens devem ser armazenados somente nos GitHub Actions Secrets. Nunca inserir credenciais no repositório, nos logs ou no conteúdo publicado.

## Configuração necessária

- Secret `DT_AGENT_DATABASE_URL`: conexão do Neon de produção com a role `dt_agent_rw`; os workflows expõem o valor ao processo Python como `DATABASE_URL`.
- `DIGITALTECH_PAT`: token com permissão de escrita no repositório `AdminFreitas/DigitalTech`.
- Pelo menos uma chave de provedor de IA configurada. A cadeia de fallback é definida por `FALLBACK_ORDER`.
- `GEMINI_API_KEY` e `GROQ_API_KEY` são atualmente fornecidas aos workflows. O limite TPM da Groq deve avançar para o próximo provedor sem retry curto.
- Credenciais sociais descritas acima, quando a respectiva rede for habilitada.

## Provedores de IA e deduplicação

Os workflows de geração de notícias e artigos compartilham o mesmo grupo de concorrência (`digitaltech-geracao-conteudo`). Assim, não executam chamadas de IA em paralelo, reduzindo colisões nos limites TPM e de requisições dos provedores.

A OpenRouter usa `baidu/ernie-5.5-flash-preview:free` como modelo primário e tenta, em sequência, `nvidia/nemotron-3.5-lightning:free`, `google/gemma-4-26b-a4b-it:free` e `openrouter/free` quando o provedor atual falha. A requisição desativa raciocínio para preservar a saída textual. Todos são modelos gratuitos, sujeitos a limites e disponibilidade dos provedores. A rotina `Validar OpenRouter gratuito` executa uma chamada real isolada, sem gravar conteúdo no Neon.

- A cadeia de fallback prioriza Groq e OpenRouter; Gemini fica como alternativa seguinte, pois o limite gratuito diário foi atingido durante a validação. A OpenRouter usa Baidu ERNIE 5.5 Flash Preview (free) como modelo primário, com alternativas gratuitas da NVIDIA, Google e o roteador OpenRouter. O limite de saída padrão é `OPENROUTER_MAX_TOKENS=1800`.
- Antes de chamar o LLM, o pipeline de notícias consulta `url_fonte` no Neon para não reescrever uma matéria já processada com outro título ou slug.

## Confirmação de publicação

A notícia só deve ser marcada como publicada depois da confirmação do commit no repositório do site. O campo `noticias.publicado_github_em` registra o momento dessa confirmação.

A ausência de notícias novas é uma condição esperada. Erros de geração, revisão, persistência ou publicação devem encerrar o job com falha, para não apresentar execução sem conteúdo como sucesso.

## Testes

O workflow `Testes do Agente DigitalTech` executa os testes automatizados em pushes e pull requests. Testes de API social devem usar mocks ou contas de teste; não disparar posts reais em contas de produção durante CI.
