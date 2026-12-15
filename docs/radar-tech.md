# Radar Tech

O Radar Tech é um pipeline independente de sinais tecnológicos. Ele coleta
dados públicos do GitHub e itens RSS, normaliza os sinais, compara métricas
com snapshots anteriores, avalia tendência e só gera atualização quando há
histórico comparável, novidade e evidência suficiente.

## Classificações

As regras determinísticas produzem `sinal_emergente`, `tendencia_identificada`,
`tendencia_em_crescimento`, `tendencia_consolidada`,
`hipotese_em_observacao` ou `evidencia_insuficiente`. Crescimento só é
calculado quando existe histórico persistido para a mesma métrica.

## Persistência e frequência

`database/migrations/001_radar_tech.sql` cria `radar_signals` e
`radar_updates`. A frequência padrão é de duas execuções diárias, configurada
por `RADAR_UPDATES_PER_DAY` e pelo workflow `.github/workflows/gerar-radar.yml`.

O primeiro ciclo normalmente apenas cria snapshots; sem histórico comparável,
nenhuma atualização editorial é aprovada.

## Segurança e limitações

As páginas das fontes passam pelo `services/source_extractor.py`, que valida
HTTP(S), DNS, redirecionamentos, tamanho e timeout. GitHub é usado pela API
pública sem token. RSS e GitHub têm limites de disponibilidade e não provam
adoção por si só. Falha técnica de extração ou verificação não aprova conteúdo.

Execução local: `python scripts/rodar_radar.py`.

## Distribuição social

Atualizações com `status = 'aprovado'` entram na fila exclusiva criada por
`database/migrations/002_radar_social.sql`. O comando
`python scripts/rodar_distribuicao_radar.py` processa cada plataforma de forma
independente e não repete uma combinação já registrada de atualização e rede.

As adaptações são específicas: LinkedIn recebe texto profissional, Facebook
recebe publicação de link na Página e Instagram recebe legenda curta com
hashtags e imagem pública, usando o fluxo oficial de container e
`media_publish`. Falhas ficam registradas por plataforma e não autorizam uma
publicação sem verificação factual aprovada.

O serviço também exige `estado = 'ok'`, `aprovada = true` e evidências não
vazias no resultado factual persistido. Falhas temporárias podem ser tentadas
novamente até três vezes; publicações confirmadas não entram novamente na fila.

O workflow fornece os tokens por GitHub Secrets. São necessários
`LINKEDIN_ACCESS_TOKEN` e `LINKEDIN_PERSON_URN`; para Meta,
`FACEBOOK_ACCESS_TOKEN` + `FACEBOOK_PAGE_ID` e
`INSTAGRAM_ACCESS_TOKEN` + `INSTAGRAM_BUSINESS_ACCOUNT_ID`. Os testes não
fazem chamadas externas. A ativação dos canais depende de permissões válidas
nas contas, incluindo `pages_manage_posts` para a Página e permissão de
publicação da conta profissional do Instagram.
