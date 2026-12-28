# Operação da automação de conteúdo

## Rotinas de produção

Os workflows de produção executam no GitHub Actions. Os horários abaixo foram conferidos nos arquivos YAML da branch principal em 28/12/2026. O GitHub interpreta os campos `cron` em UTC; Brasília utiliza UTC-3.

| Pipeline | Cron UTC | Horário de Brasília | Função |
|---|---:|---:|---|
| Notícias | `5 10 * * *` | 07:05 | Tentativa principal diária |
| Notícias | `5 11 * * *` | 08:05 | Segunda tentativa/recuperação |
| Artigos | `41 12 * * *` | 09:41 | Tentativa principal diária |
| Artigos | `41 15 * * *` | 12:41 | Segunda tentativa/recuperação |
| Radar Tech | `13 8 * * *` | 05:13 | Uma atualização diária |

Os segundos horários de Notícias e Artigos não representam uma segunda cota de publicação. As reservas transacionais em `services/daily_publication_limits.py` limitam cada categoria a uma publicação por dia local (`America/Sao_Paulo`):

- notícia: 1;
- artigo: 1;
- investigação: 1;
- Radar: 1 atualização.

Uma tentativa posterior pode recuperar uma falha anterior, mas não autoriza duplicar uma publicação já confirmada ou de resultado incerto. O Radar também usa `RADAR_MAX_UPDATES_PER_RUN=1`.

## Concorrência

Os workflows de Notícias e Artigos usam o mesmo grupo de concorrência, `digitaltech-geracao-conteudo`, para evitar sobreposição entre essas duas rotinas. `cancel-in-progress: false` impede cancelar a execução em andamento. O grupo de concorrência não substitui as cotas transacionais do Neon.

O Radar possui grupo próprio (`digitaltech-radar-tech`). Portanto, a concorrência do Radar com Notícias/Artigos não é serializada por esse mecanismo.

## Eventos e publicação

- Os agendamentos são os gatilhos regulares de produção.
- Os workflows também declaram `workflow_dispatch`, mas uma execução manual não deve ser usada para simular validação operacional ou publicação natural.
- Commits comuns em `main` não devem provocar publicação editorial. Os filtros de mensagem de commit definidos nos workflows precisam ser preservados.
- Não usar `[production-publish]`, `[news-production-publish]`, `[radar-production-publish]` ou equivalentes para contornar a validação natural.

## Provedores de IA

A cadeia é definida por `FALLBACK_ORDER` em cada workflow; não existe uma ordem global única para todos os pipelines.

- Notícias e Artigos: `groq,gemini,ollama,openrouter`.
- Radar: `groq,ollama,gemini,openrouter`.
- Investigação Digital: conferir a variável do workflow correspondente antes de descrever sua ordem.

O Ollama é executado como serviço Docker no runner hospedado quando declarado no workflow. O modelo configurado nos pipelines principais é `qwen2.5:3b`. O Last30Days é uma ferramenta externa fixada por commit, executada em ambiente Python 3.12 separado; o agente principal dos workflows utiliza Python 3.11.

A presença de uma chave ou de um provedor na configuração não comprova disponibilidade, autorização, cota restante ou sucesso de inferência. Hugging Face não deve ser considerado fallback operacional enquanto não houver credencial com permissão válida e teste de acesso.

## Neon: diagnóstico de indisponibilidade

A etapa de validação do Neon verifica conexão, schema, autor padrão e permissões. Se a conexão falhar antes de executar as consultas, o schema e as permissões não foram avaliados.

O erro `Your account or project has exceeded the quota` é uma resposta explícita de limite da conta/projeto Neon. Não deve ser classificado como schema incompatível ou falta de permissão. Nos incidentes registrados:

- Artigos, execução 610: a conexão falhou por quota excedida antes da validação de schema/permissões.
- Investigação Digital, execução 269: a conexão falhou por quota excedida antes da validação de schema.
- Recuperação LinkedIn: houve falha de conexão/reconciliação associada ao mesmo bloqueio de quota.

Quando esse erro ocorrer, não aplicar migrations, não alterar permissões e não repetir chamadas de IA. A execução deve parar antes da geração/persistência. A recuperação depende de a conta/projeto Neon voltar a aceitar conexões dentro da cota.

## Imagens editoriais

A capa é obrigatória. O fluxo consulta bancos de imagens e valida relevância, URL HTTPS, integridade, dimensões, licença e atribuição. Se não houver candidato aprovado, a publicação deve ser bloqueada.

A execução 609 de Artigos demonstra esse comportamento: a pesquisa editorial chegou à geração, mas os provedores consultados não retornaram capa com relevância/licença verificável para a pauta. O pipeline encerrou sem publicar. Esse bloqueio é intencional e não deve ser removido para aumentar a taxa de publicação.

A correção deve melhorar a diversidade e a qualidade das consultas visuais e registrar os motivos de descarte, sem aceitar imagens genéricas, licenças desconhecidas ou imagens artificiais não autorizadas.

## Pesquisa, geração e recuperação

Falhas na descoberta ou extração de fontes podem permitir que o pipeline tente outra pauta elegível, conforme as regras de seleção. Isso não equivale a repetir indiscriminadamente o processo.

Depois que a geração editorial começa, falhas de revisão, imagem, persistência ou publicação devem preservar o estado e a idempotência. Uma falha posterior à geração não deve disparar nova redação sem verificar antes se já existe conteúdo persistido ou publicação de resultado incerto.

## Rastreabilidade

`automatic_publication_runs` registra o ciclo de publicação de conteúdo automático e permite recuperar conteúdos persistidos que ainda não foram publicados. Não é, por si só, um histórico completo do GitHub Actions e atualmente não identifica diretamente o `workflow_run_id`.

A validação operacional deve correlacionar, com evidências independentes:

1. execução do workflow e seus jobs/steps;
2. pauta, geração e aprovação editorial;
3. registro e status no Neon;
4. commit/arquivo publicado no repositório do site;
5. URL pública e conteúdo efetivamente exibido.

Não classificar artigos sem journal como falha automaticamente: primeiro distinguir conteúdo manual, legado e gerado pelo agente. Qualquer alteração de schema para ampliar a rastreabilidade exige revisão própria e autorização explícita; nenhuma migration deve ser aplicada como parte desta correção sem autorização.

## Ambientes Python

- Workflows principais: Python 3.11 para o agente.
- Last30Days: Python 3.12 isolado.
- Dockerfile da aplicação: Python 3.13.

Essa diferença deve ser tratada como ponto de compatibilidade e reprodutibilidade. Não há evidência de que ela tenha causado os incidentes de quota do Neon ou a reprovação de imagem. Antes de alterar a versão do Dockerfile, validar a finalidade do container, dependências e testes na versão-alvo.

## Testes e critérios de aceitação

O projeto possui testes automatizados em `tests/`. A correção deve ampliar os testes pertinentes sem substituir a suíte existente.

Uma execução só pode ser considerada operacionalmente aprovada quando houver evidência separada de:

1. workflow natural concluído;
2. conteúdo gerado e aprovado pelos gates editoriais;
3. persistência confirmada no Neon;
4. publicação confirmada no GitHub;
5. URL pública acessível;
6. conteúdo exibido correspondente ao registro aprovado.

CI verde comprova os testes executados no CI; não comprova, sozinho, disponibilidade do Neon, publicação em produção ou exibição pública.

## Referências de configuração

- `.github/workflows/gerar-noticias.yml`
- `.github/workflows/gerar-artigos.yml`
- `.github/workflows/gerar-radar.yml`
- `services/daily_publication_limits.py`
- `services/automatic_publication.py`
- `services/llm_service.py`
- `radar/images.py`
