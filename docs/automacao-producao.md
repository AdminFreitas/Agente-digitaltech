# Operação da automação de conteúdo

## Rotinas de produção

Os workflows de produção executam no GitHub Actions. Os horários abaixo refletem os crons versionados:

| Rotina | UTC | Horário de Brasília |
|---|---:|---:|
| Notícias — execução principal | 10:05 | 07:05 |
| Notícias — recuperação | 11:05 | 08:05 |
| Artigos — execução principal | 12:41 | 09:41 |
| Artigos — recuperação | 15:41 | 12:41 |
| Radar Tech | 08:13 | 05:13 |
| Investigação Digital | 14:17 | 11:17 |
| Recuperação LinkedIn | 18:15 e 22:15 | 15:15 e 19:15 |

Brasília utiliza UTC-3. A segunda execução de notícias e artigos é recuperação, não uma segunda cota. Os limites transacionais continuam sendo aplicados no banco.

## Concorrência e proteção de publicação

Notícias, artigos, Radar, Investigação Digital e recuperação do LinkedIn possuem grupos de concorrência próprios. Isso impede sobreposição dentro de cada workflow, mas **não constitui um bloqueio global entre todos os workflows**.

Não compartilhar um único grupo global sem implementar uma fila durável: no GitHub Actions, um grupo de concorrência mantém no máximo uma execução pendente; uma nova execução pode substituir a pendente anterior. Isso poderia descartar uma rotina agendada. Uma coordenação global segura exige desenho e testes próprios, sem flexibilizar cotas ou idempotência.

As rotinas de conteúdo devem manter os limites diários e a recuperação idempotente. Falha de pesquisa pode permitir pauta alternativa conforme as regras do pipeline. Falha posterior à geração não autoriza nova geração indiscriminada. Quando o resultado da publicação for indeterminado, preservar a reserva como `uncertain` até reconciliação.

## Neon e conexões

A aplicação FastAPI usa SQLAlchemy com pool limitado por processo. Os valores padrão são:

- `DB_POOL_SIZE=2`
- `DB_MAX_OVERFLOW=0`
- `DB_POOL_TIMEOUT=10` segundos
- `DB_POOL_RECYCLE=300` segundos
- `DB_CONNECT_TIMEOUT=10` segundos para PostgreSQL

Os valores podem ser ajustados por ambiente, dentro dos limites implementados em `config/database.py`. O pool é local a cada processo; portanto, a capacidade total deve considerar quantidade de instâncias e processos. Não aumentar o pool como tentativa de contornar cota de compute.

Erros conhecidos são classificados sem política de retry automático:
- `neon_quota_exceeded`: cota da conta/projeto excedida;
- `database_connection_limit`: limite de conexões PostgreSQL;
- `database_connectivity`: falha de conectividade.

Cota excedida não é erro de schema. Não repetir imediatamente operações de escrita quando o resultado puder ser indeterminado. A indisponibilidade do banco também pode impedir a gravação do próprio journal; nesses casos, o log do GitHub Actions permanece a evidência primária da execução.

## Rastreabilidade das publicações

O journal `automatic_publication_runs` registra o ciclo de vida do conteúdo automático. A migration `011_publication_github_trace.sql` prepara os campos de correlação com `GITHUB_RUN_ID`, tentativa, workflow, evento, SHA, ref e repositório.

A migration 011 está apenas versionada nesta branch. **Não foi aplicada ao Neon.** Até sua aplicação autorizada, o código mantém compatibilidade com o schema atual e grava o journal sem os novos campos. Depois da aplicação e do reinício dos processos, novas execuções poderão ser correlacionadas diretamente. Registros históricos não recebem IDs retroativos inventados.

A migration não substitui os registros nativos do GitHub Actions; ela cria uma chave de ligação entre as duas fontes.

Cada tentativa de recuperação também emite eventos estruturados `started`, `completed`, `failed` ou `deferred_daily_limit` nos logs do workflow. Os eventos incluem o ID do journal, slug, número sequencial da tentativa e IDs da execução/tentativa do GitHub Actions. Isso permite auditar tentativas sem depender de uma nova tabela no Neon; a retenção segue a política de logs do GitHub Actions. Se o Neon estiver indisponível antes da reserva de pendências, não há tentativa de recuperação iniciada para registrar.

## Imagens e gate editorial

A publicação continua bloqueada quando não houver imagem aprovada, relevante e com licença compatível. Falha de disponibilidade de uma fonte deve ser registrada e investigada, mas não autoriza usar imagem genérica, sem licença comprovada ou sem relação com a pauta.

## Ambientes Python

Os workflows principais utilizam Python 3.11; algumas tarefas isoladas utilizam 3.12; o Dockerfile declara 3.13. Não há evidência de que essa diferença tenha causado as falhas de cota ou de imagem. A padronização deve ocorrer somente após validar dependências, extensões nativas e testes nos ambientes afetados.

## Provedores de IA e deduplicação

A ordem de fallback é configurada nos workflows por `FALLBACK_ORDER` e pode variar entre rotinas. Provedores gratuitos estão sujeitos a limites e disponibilidade. O esgotamento de um provedor deve avançar para o próximo conforme a política configurada, sem repetir chamadas curtas que já receberam indicação de limite.

Antes de chamar o LLM, o pipeline de notícias consulta `url_fonte` no Neon para não reescrever uma matéria já processada com outro título ou slug.

## Confirmação de publicação

A notícia só deve ser marcada como publicada depois da confirmação do commit no repositório do site. O campo `noticias.publicado_github_em` registra o momento dessa confirmação.

A ausência de notícias novas é uma condição esperada. Erros de geração, revisão, persistência ou publicação devem encerrar o job com falha, para não apresentar execução sem conteúdo como sucesso.

## Testes

Os testes automatizados são executados pelo fluxo de validação de pull requests. As mudanças nesta branch devem ser consideradas em revisão até que os testes e o CI sejam concluídos. Nenhum workflow editorial deve ser disparado manualmente para simular publicação.
