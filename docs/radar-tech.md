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
