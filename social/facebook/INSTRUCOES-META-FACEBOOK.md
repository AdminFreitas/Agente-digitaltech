# Passo a passo: conectar a Página do Facebook

Reaproveita o mesmo App do Meta criado no passo 1 (Instagram) — não
precisa criar um App novo.

## 1. Confirmar as permissões do token

Se você já gerou o token de longa duração do Instagram
(`INSTRUCOES-META.md` do passo 1), ele provavelmente já tem as
permissões de Página. Se não tiver, gere de novo no Graph API
Explorer com estas marcadas:
- `pages_show_list`
- `pages_manage_posts`
- `pages_read_engagement`

E transforme em token de longa duração (60 dias) do mesmo jeito que no
passo 1.

## 2. Pegar o Page Access Token (NÃO é o token de usuário)

O Facebook exige um token específico da Página para publicar como
Página — usar o token de usuário direto no `/feed` dá erro de
permissão. Com o token de usuário de longa duração em mãos:

```
GET https://graph.facebook.com/v21.0/me/accounts?access_token={TOKEN_DE_USUARIO}
```

A resposta traz uma lista com cada Página que você administra,
incluindo:
```json
{
  "id": "1234567890",
  "name": "DigitalTech",
  "access_token": "EAAxxxxxxx..."
}
```
- `id` → vai em `FACEBOOK_PAGE_ID`
- `access_token` (o de dentro do objeto da Página, não o que você usou
  na chamada) → vai em `FACEBOOK_ACCESS_TOKEN`

Esse Page Access Token derivado de um token de usuário de longa
duração também dura ~60 dias, e continua valendo enquanto você
continuar sendo admin da Página e não revogar o acesso do App.

## 3. Configurar os secrets

### No `.env` local
```
FACEBOOK_ACCESS_TOKEN=<page access token do passo 2>
FACEBOOK_PAGE_ID=<id da página do passo 2>
FACEBOOK_APP_SECRET=<mesmo app secret do Instagram>
MAX_POSTS_FACEBOOK_POR_DIA=2
```

### No GitHub (Settings → Secrets and variables → Actions)
- `FACEBOOK_ACCESS_TOKEN` (já existe no seu `gerar-artigos.yml` — só
  atualize o valor do secret para o Page Access Token, se ainda não for)
- `FACEBOOK_PAGE_ID` ← este precisa ser **adicionado**, não existe
  ainda no workflow
- `FACEBOOK_APP_SECRET` (já existe)

## 4. Rodar a migração do banco

```
psql "$DATABASE_URL" -f sql/002_facebook_shares.sql
```

## 5. Testar antes de automatizar

```python
from social.facebook.publisher import testar_configuracao
print(testar_configuracao())
```

Teste real (publica de verdade):
```python
from social.social_service import publicar_facebook_pendentes
print(publicar_facebook_pendentes(limite=1))
```

## Observação sobre a prévia do link

O Facebook busca imagem, título e descrição da prévia automaticamente
lendo as tags Open Graph (`og:image`, `og:title`, `og:description`) da
própria URL do artigo (`digitaltech.digital/artigos/...`). Se a prévia
sair sem imagem ou feia, o ajuste não é aqui no `publisher.py` — é nas
meta tags do template do artigo no site.
