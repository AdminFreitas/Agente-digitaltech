# O que mudar no GitHub Actions (`gerar-artigos.yml` e `gerar-noticias.yml`)

Se você já aplicou o diff do passo 1 (Instagram), o step
"Publicar nas redes sociais" já existe e **não precisa mexer nele de
novo** — o `publicar_redes_sociais.py` já chama
`publicar_todas_redes_pendentes()`, que agora inclui o Facebook
automaticamente porque atualizamos o `social/social_service.py`.

Só falta uma variável no bloco `env:`. Hoje existe:
```yaml
  FACEBOOK_ACCESS_TOKEN: ${{ secrets.FACEBOOK_ACCESS_TOKEN }}
  FACEBOOK_APP_SECRET: ${{ secrets.FACEBOOK_APP_SECRET }}
```

Adicione logo abaixo:
```yaml
  FACEBOOK_PAGE_ID: ${{ secrets.FACEBOOK_PAGE_ID }}
```

Repita nos dois arquivos (`gerar-artigos.yml` e `gerar-noticias.yml`).

## Se você ainda NÃO aplicou o passo 1

Ainda precisa adicionar o step novo — veja
`DIFF-gerar-artigos.yml.md` do zip do passo 1 (Instagram). Ele já cobre
tanto Instagram quanto Facebook, porque os dois passam pelo mesmo
`publicar_redes_sociais.py`.
