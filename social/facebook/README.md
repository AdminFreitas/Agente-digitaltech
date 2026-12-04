# Passo 2 de 6 — Facebook

## Onde colocar cada arquivo no seu repositório

```
social/facebook/config.py                → social/facebook/config.py      (SUBSTITUI o vazio)
social/facebook/publisher.py             → social/facebook/publisher.py   (SUBSTITUI o vazio)
repositories/facebook_share_repository.py → repositories/facebook_share_repository.py  (NOVO)
social/social_service.py                  → social/social_service.py      (SUBSTITUI o do passo 1)
sql/002_facebook_shares.sql               → rode direto no banco
```

`publicar_redes_sociais.py` (criado no passo 1) **não muda** — ele já
chama `publicar_todas_redes_pendentes()`, que passa a incluir o
Facebook automaticamente assim que você substitui o `social_service.py`.

## Ordem de execução

1. Leia `INSTRUCOES-META-FACEBOOK.md` e gere o Page Access Token + `FACEBOOK_PAGE_ID`.
2. Rode `sql/002_facebook_shares.sql` no banco Neon.
3. Copie os arquivos `.py` para os caminhos indicados (o `social_service.py`
   **substitui** o do passo 1 — já inclui LinkedIn + Instagram + Facebook).
4. Preencha o `.env` local e teste manualmente.
5. Configure/atualize os secrets no GitHub (`DIFF-github-actions.md`).
6. Commit, push.

## Diferenças importantes em relação ao Instagram

- **Sem fluxo de container** — é uma chamada só (`POST /{page-id}/feed`).
- **Link clicável de verdade** no post (Instagram não permite isso).
- **Sem upload de imagem** — o Facebook lê a prévia (imagem, título,
  descrição) direto das tags Open Graph da URL do artigo.
- Sem limite oficial documentado de posts/dia (diferente do teto de 25
  do Instagram), mas mantive o mesmo teto conservador de 2/dia via
  `MAX_POSTS_FACEBOOK_POR_DIA` — publicar demais é tratado como sinal
  de spam pelo algoritmo do Facebook mesmo sem limite formal de API.

## Próximo passo

**LinkedIn** — que na verdade já está com o código pronto desde antes
de começarmos; só falta rodar a migração da tabela `linkedin_shares`
(que nunca foi criada) e configurar os secrets. Deve ser o passo mais
rápido dos seis.
