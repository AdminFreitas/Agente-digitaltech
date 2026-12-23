# LinkedIn — API e automação

## Formato de publicação adotado

O agente prioriza **posts com imagem nativa licenciada**. Quando o artigo não possui imagem de destaque com licença verificável, publica como **post somente de texto**. Não cria imagem genérica nem reutiliza fotografia de terceiros sem autorização.

Fluxo implementado em `social/linkedin/publisher.py`:

1. Se houver imagem licenciada, baixa e prepara o arquivo.
2. Inicializa o upload pela Images API e recebe um `urn:li:image:{id}`.
3. Cria o post pela Posts API com `content.media.id`.
4. Se não houver imagem, omite o campo `content` e cria um post somente com `commentary`.
5. Em ambos os formatos, inclui título, resumo e URL completa do artigo em `commentary`.
6. Registra a publicação e o identificador externo no Neon.

Payload de referência:

```json
{
  "author": "urn:li:person:XXXX",
  "commentary": "Título\n\nResumo\n\nLeia o artigo completo: https://digitaltech.digital/artigos/slug",
  "visibility": "PUBLIC",
  "distribution": {
    "feedDistribution": "MAIN_FEED",
    "targetEntities": [],
    "thirdPartyDistributionChannels": []
  },
  "content": {
    "media": {
      "id": "urn:li:image:XXXX",
      "altText": "Descrição acessível da imagem"
    }
  },
  "lifecycleState": "PUBLISHED",
  "isReshareDisabledByAuthor": false
}
```


Payload de referência para artigo sem imagem licenciada:

```json
{
  "author": "urn:li:person:XXXX",
  "commentary": "Título\\nResumo\\nLeia o artigo completo: https://digitaltech.digital/artigos/slug",
  "visibility": "PUBLIC",
  "distribution": {
    "feedDistribution": "MAIN_FEED",
    "targetEntities": [],
    "thirdPartyDistributionChannels": []
  },
  "lifecycleState": "PUBLISHED",
  "isReshareDisabledByAuthor": false
}
```

O campo `altText` é opcional. O campo `content` também é opcional para posts somente de texto, conforme o schema oficial do LinkedIn. O payload é montado por `montar_payload_post()`, que pode ser testado sem chamadas externas.

## Versão da API

A configuração padrão do projeto é `LINKEDIN_API_VERSION=202611`, configurável por variável de ambiente.

- A versão `202601` será desativada em 15/01/2027.
- A versão `202611` consta como ativa na tabela oficial de migrações e tem sunset em 16/11/2027.
- Toda chamada versionada envia `LinkedIn-Version` e `X-Restli-Protocol-Version: 2.0.0`.

## Autenticação

Para publicar com token já emitido, são obrigatórios:

- `LINKEDIN_ACCESS_TOKEN`
- `LINKEDIN_PERSON_URN`, no formato `urn:li:person:{id}`

`LINKEDIN_CLIENT_ID`, `LINKEDIN_CLIENT_SECRET` e `LINKEDIN_REDIRECT_URI` pertencem ao fluxo OAuth e não são exigidos em cada publicação quando o access token já existe.

A permissão de escrita para perfil pessoal é `w_member_social`. A permissão de leitura `r_member_social` é restrita e não deve ser presumida.

## Frequência operacional do projeto

- O limite interno do LinkedIn é **2 posts por dia**, alinhado às duas janelas diárias atuais de publicação de artigos do agente.
- As janelas do agente estão separadas por aproximadamente oito horas; o limite é uma decisão operacional do DigitalTech, não uma cota oficial do LinkedIn.
- O repositório de publicações impede duplicidade por artigo/conta e serializa as reservas para respeitar o teto.

## Resposta e falhas

- Sucesso esperado: HTTP 201 e header `x-restli-id`.
- Se houver resposta 2xx sem `x-restli-id`, o publisher sinaliza resultado indeterminado. Não tratar como publicação confirmada; verificar a conta antes de tentar novamente.
- 401/403: verificar token e permissões.
- 429: respeitar limites e aplicar backoff.
- 5xx: tratar como falha externa; reconciliar antes de repetir para evitar duplicidade.

## Dependências

O publisher usa `requests` para HTTP e `Pillow` para conversão de imagens não suportadas diretamente.

## Testes

`tests/test_linkedin_publisher.py` cobre:

- Estrutura de post de imagem nativa (`content.media`).
- Estrutura de post somente de texto, sem o campo `content`.
- Presença do link do artigo nos dois formatos.
- Validação de título, URL e Image URN.
- Resposta da API com `x-restli-id`.
- Resposta 2xx sem identificador externo.
- Validação de configuração com token existente, sem exigir credenciais OAuth.

Os testes não publicam conteúdo real. A publicação real permanece desativada até validar credenciais, Person URN e permissões.

## Fontes oficiais

- Posts API: https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api
- Images API: https://learn.microsoft.com/en-us/linkedin/marketing/integrations/community-management/shares/images-api
- Post API Schema: https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/post-api-schema
- Versioning: https://learn.microsoft.com/en-us/linkedin/marketing/versioning
- Migration status: https://learn.microsoft.com/en-us/linkedin/marketing/integrations/migrations
