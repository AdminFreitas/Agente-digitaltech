# Auditoria editorial histórica — DigitalTech

**Data da consulta:** 18/12/2026  
**Ambiente:** Neon DigitalTech / branch production  
**Método:** consultas SQL somente de leitura. Nenhum registro foi alterado.

## Escopo observado

| Tipo | Publicados/aprovados |
|---|---:|
| Artigos | 146 |
| Notícias | 356 |
| Radar Tech aprovados | 5 |
| Radar Tech com erro de verificação | 4 |

## Artigos

| Indicador | Resultado |
|---|---:|
| Média de palavras | 599 |
| Abaixo de 350 palavras | 37 |
| Menos de 2 seções H2 | 5 |
| Sem qualquer URL externa no corpo | 117 |
| Com seção explícita "Fontes consultadas" | 0 de 146 |
| Com imagem | 139 |
| Imagens sem texto alternativo | 138 |
| Imagens sem origem registrada | 138 |
| Imagens sem autor ou atribuição | 1 |
| Imagens sem link de crédito | 1 |
| Imagens com licença registrada | 0 de 139 |

Foram encontrados dois artigos publicados com o mesmo título: **“Autenticação Multifator em Clusters Kubernetes”**, IDs 75 e 124.

Uma imagem de capa foi reutilizada entre os artigos 8 e 9.

## Notícias

| Indicador | Resultado |
|---|---:|
| Média de palavras | 141 |
| Abaixo de 80 palavras | 39 |
| Sem URL da fonte original registrada | 1 |
| Com imagem | 349 |
| Imagens sem autor/atribuição identificável | 348 |
| Imagens com licença registrada | 0 de 349 |
| Com seção explícita "Fontes consultadas" | 0 de 356 |

Foram encontrados dois registros publicados com o mesmo título: **“Airbound capta US$ 37 milhões para drones de entrega”**, IDs 72 e 73.

As 349 imagens estão distribuídas em 297 URLs distintas: **52 ocorrências de reutilização**, em 43 grupos de URLs repetidas. Nenhuma das 349 imagens possui licença registrada no banco. Muitas são og:image de páginas jornalísticas, sem identificação do fotógrafo ou licença de republicação.

## Radar Tech

Há 9 registros no histórico:

- 5 com status aprovado.
- 4 com status erro_verificacao.

Os registros do Radar mantêm evidências e fontes em JSONB. Os quatro registros com erro de verificação não devem ser tratados como conteúdo aprovado.

## Interpretação

Os dados históricos mostram três problemas principais:

1. **Artigos sem rastreabilidade pública:** nenhum dos 146 artigos possui a seção padronizada "Fontes consultadas". Em 117, não há sequer uma URL externa no corpo.
2. **Imagens sem atribuição completa:** a maior parte das capas dos artigos não tem alt nem origem registrados; as imagens de notícias frequentemente usam og:image sem autor/licença identificável.
3. **Conteúdo curto e duplicado:** 37 artigos estão abaixo do limite editorial de 350 palavras; 39 notícias têm menos de 80 palavras; foram identificados dois pares de títulos duplicados.

Esses números não provam, isoladamente, uma violação de política do AdSense. Eles identificam pontos que precisam de revisão editorial, de direitos de imagem e de rastreabilidade antes de uma avaliação de conformidade.

## Correções implementadas no agente

- Bloqueio editorial determinístico para artigos, notícias e Radar antes da persistência/publicação.
- Deduplicação semântica de pauta de artigo antes da chamada de geração.
- Pesquisa de fontes relacionadas para notícias e registro das fontes extraídas no próprio Markdown.
- Registro de fontes consultadas em artigos e notícias novos, sem criar URLs.
- Imagens novas somente quando houver correspondência específica, licença e atribuição verificáveis.
- Notícias não reutilizam mais og:image de terceiros sem licença verificável; podem ser publicadas sem imagem.
- Verificação de repetição de capa antes de salvar artigos.
- Radar pode publicar uma atualização aprovada sem imagem; a distribuição social é bloqueada e registrada quando faltar imagem específica.
- Radar atualiza o registro vigente do tópico quando surgem novas evidências, preservando o histórico em radar_signals.
- Primeira coleta do Radar pode aprovar somente um sinal emergente, com múltiplas evidências independentes; não afirma crescimento sem histórico.

## Limite desta auditoria

Este relatório é uma fotografia de leitura do banco em 18/12/2026. Nenhum conteúdo histórico foi editado, removido, republicado ou arquivado. A correção retroativa deve ser feita por lote revisado, preservando IDs, slugs e histórico; não deve ser executada automaticamente pelo pipeline diário.

O workflow "Auditoria histórica de conteúdo DigitalTech" e o script scripts/auditar_conteudo_publicado.py permitem repetir a auditoria em modo somente leitura e gerar um relatório JSON.
