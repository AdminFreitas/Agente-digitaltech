# Auditoria do repositório (AdminFreitas/Agente-digitaltech)

Commit analisado: `a7c4feb` (2026-12-03, "fix: prioritize free OpenRouter before exhausted Gemini quota").
Método: leitura do código clonado (`git clone --depth 1`). Nada foi executado nem testado contra APIs reais.

## O que existe

| Item | Estado |
|---|---|
| `social/linkedin/publisher.py` | Implementado (9,4 KB): baixa imagem, faz upload na Images API, publica `article` |
| `social/linkedin/config.py` | Implementado: token, Person URN, versão da API, limite diário (padrão 2) |
| `social/social_service.py` | Implementado: busca pendentes, reserva linha, publica, marca estado |
| `repositories/linkedin_share_repository.py` | Implementado (SQLAlchemy `text()`) |
| `social/facebook`, `instagram`, `x`, `whatsapp`, `email` | **Arquivos vazios (0 bytes)** |

## Problemas encontrados

| # | Problema | Gravidade | Evidência | Correção |
|---|---|---|---|---|
| 1 | **Nenhum workflow/script chama `publicar_artigos_pendentes`**. Hoje o agente não posta em rede alguma. | Alta | `grep` sem chamadas fora do próprio arquivo | Criar job/entrypoint (fase 2) |
| 2 | Post do LinkedIn usa `content.article` → cartão de link com miniatura pequena (**o problema original**) | Alta | `publisher.py`, bloco `"article"` | Usar `content.media` com imagem (ver `linkedin/API-E-AUTOMACAO.md`) |
| 3 | `LINKEDIN_API_VERSION = "202601"` será **desativada em 15/01/2027** `[OFICIAL]` | Alta (prazo) | Aviso na doc da Posts API | Migrar para versão mais nova; testar |
| 4 | Não há SQL de criação de `linkedin_shares` no repositório | Média | `find *.sql` vazio | Versionar migração (`sql/001...`) |
| 5 | `buscar_pendentes` usa `LEFT JOIN ... IS NULL`: artigo com status `erro` ou `pendente` **nunca é reprocessado** | Alta | `linkedin_share_repository.py` | Máquina de estados com retry e `proxima_tentativa_em` |
| 6 | Queda entre `marcar_pendente` e a chamada da API, ou entre a API e `marcar_publicado`, deixa estado ambíguo (risco de post duplicado ou perdido) | Alta | `social_service.py` | Chave de idempotência + reconciliação (ver `FLUXO-DE-DISTRIBUICAO.md`) |
| 7 | Só captura `RuntimeError`/`ValueError`; qualquer outra exceção aborta o lote sem marcar erro | Média | `except (RuntimeError, ValueError)` | Capturar `Exception` por artigo, registrar e seguir |
| 8 | Imagens vêm de Openverse/Unsplash/Pexels/Pixabay/Pollinations (gerada). Licenças e atribuição variam | Média | `imagem_service.py` | Validar licença antes de recortar/reusar (`[A-VALIDAR]`, ver `PADRAO-DE-CONTEUDO.md`) |
| 9 | O workflow `gerar-artigos.yml` injeta segredos de Facebook/Instagram/X/WhatsApp, mas nada os usa | Baixa | `.yml` vs arquivos vazios | Injetar só o necessário (menor privilégio) |
| 10 | Texto do post é só título + resumo + "Leia o artigo completo." (sem link no texto, sem adaptação) | Média | `publicar_post` | Gerar texto nativo (ver `PADRAO-DE-CONTEUDO.md`) |

## O que preservar
O padrão em camadas (service → repository → publisher) é bom e deve ser mantido. Cada rede vira um
`publisher` com a mesma interface (ver `FLUXO-DE-DISTRIBUICAO.md`).
