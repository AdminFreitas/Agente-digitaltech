# Padrão de conteúdo

## 1. Princípio
Entregar valor **antes** do clique: a pessoa aprende algo no post; o link é aprofundamento. `[BOA-PRÁTICA]`

## 2. Estrutura-base de qualquer post (vale para todas as redes)
1. **Gancho** (1ª linha): fato ou pergunta legítima extraída do artigo.
2. **Valor**: 2-4 pontos objetivos do artigo.
3. **Limite honesto**: o que o artigo NÃO cobre ou ressalva importante (quando houver).
4. **CTA** (chamada): convite para ler, sem pressão nem isca.

## 3. Proibido
- Inventar dados; exagerar ("revolucionário", "você nunca viu") sem base no artigo.
- Engagement bait, correntes, pedir curtida/compartilhamento.
- Mesma frase de abertura em posts consecutivos.
- Emojis em excesso (máx. 2 por post) `[BOA-PRÁTICA]`.

## 4. Imagem (criativo)
O agente deve **gerar um criativo próprio** (Pillow) a partir da imagem do artigo + título, em vez de depender da miniatura do link.

| Rede | Formato sugerido | Status |
|---|---|---|
| LinkedIn | 1200x627 (horizontal) ou 1080x1350 (retrato) | `[A-VALIDAR]` testar qual rende mais |
| Facebook | 1200x630 ou 1080x1350 | `[A-VALIDAR]` |
| Instagram | 1080x1350 (4:5) para feed | `[A-VALIDAR]` |
| X | 1600x900 (16:9) | `[A-VALIDAR]` |
| Pinterest | 1000x1500 (2:3) | `[BOA-PRÁTICA]`; 2:3 aparece na documentação de Pins, conferir em help.pinterest.com |
| TikTok | 1080x1920 vídeo | `[A-VALIDAR]` |

Regras do criativo: texto legível em celular (título curto), contraste mínimo, **alt text** descritivo
(já existe `imagem_alt` no banco), sem logotipos/marcas d'água de terceiros. No TikTok, sem logotipo/link
sobreposto `[OFICIAL]` (Content Sharing Guidelines, atualizado 04/08/2026).

## 5. UTM
`?utm_source=<rede>&utm_medium=social&utm_campaign=distribuicao_artigos&utm_content=artigo_<id>_v<versao>`
- Exceção de custo no X: a URL custa mais (ver `x/API-E-AUTOMACAO.md`); UTM não muda o custo, mas encurtadores podem ser vistos como suspeitos, então **não** usar encurtador `[BOA-PRÁTICA]`.

## 6. Versionamento
`versao_conteudo` incrementa quando o texto/criativo muda. Entra na chave de idempotência.

## 7. Idioma e tom
Português do Brasil, linguagem clara. Seguir também a skill de redação do blog (`redacao-artigos-digitaltech`) para tom e tradução de termos técnicos.
