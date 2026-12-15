# Distribuição social do Radar Tech

O workflow `gerar-radar.yml` executa o Radar e, depois, o script
`scripts/rodar_distribuicao_radar.py`. A distribuição consulta apenas registros
`radar_updates` com `status = 'aprovado'`, verificação factual em estado `ok`,
aprovação factual verdadeira e evidências persistidas.

Cada combinação de atualização e plataforma possui uma linha em
`radar_social_publications` (migração em `database/migrations/002_radar_social.sql`). Publicações confirmadas não são repetidas. Falhas
temporárias podem ser tentadas novamente até três vezes; respostas ambíguas
devem permanecer registradas para conferência, sem retry automático cego.

## Canais

- LinkedIn: `LINKEDIN_ACCESS_TOKEN`, `LINKEDIN_PERSON_URN` e `LINKEDIN_API_VERSION`.
  O valor `LINKEDIN_PERSON_URN` identifica uma pessoa; não deve ser usado para
  representar uma Página institucional. Para organização, é necessária uma
  identidade e permissão compatíveis com a API do LinkedIn.
- Facebook: `FACEBOOK_ACCESS_TOKEN`, `FACEBOOK_PAGE_ID` e
  `META_GRAPH_API_VERSION`. O token deve ser um Page Access Token com as
  permissões aprovadas pela Meta.
- Instagram: `INSTAGRAM_ACCESS_TOKEN`, `INSTAGRAM_BUSINESS_ACCOUNT_ID` e
  `META_GRAPH_API_VERSION`. A publicação usa imagem pública, criação do
  container, confirmação de `FINISHED` e `media_publish`.

Os valores devem ser configurados em GitHub Secrets ou no mecanismo seguro de
ambiente. Tokens não são gravados no banco nem exibidos em logs. O código não
implementa renovação automática de tokens; renovação, aprovação do app e
permissões continuam dependendo da configuração oficial de cada plataforma.

## Execução manual

```text
python scripts/rodar_distribuicao_radar.py
```

A execução manual mantém as mesmas barreiras de aprovação e não publica
atualizações reprovadas ou sem evidências. Os testes usam mocks e não acessam
as redes.

## API administrativa

As rotas administrativas da aplicação principal exigem `X-API-Key` quando
`REQUIRE_API_KEY=true`. As chaves permitidas vêm de `ALLOWED_API_KEYS`,
separadas por vírgula. Sem chaves configuradas, operações administrativas
respondem com erro de configuração (`503`) em vez de serem liberadas.
