# Imagens específicas no Radar Tech

Esta regra pertence exclusivamente ao Radar Tech. O pipeline de artigos e o serviço de imagens dos artigos/notícias não são alterados por esta implementação.

## Regra editorial

- Um assunto ou produto: uma imagem representativa e correspondente.
- Dois produtos distintos: duas imagens, uma para cada produto.
- Quatro modelos de celular: quatro imagens, uma para cada modelo.
- Comparativos: uma imagem individual para cada produto comparado.

O gerador declara os itens visuais no JSON editorial, com nome e consulta específica. Cada nome precisa constar literalmente no corpo. Itens repetidos, ausentes do corpo ou sem identificação são rejeitados.

## Busca e validação

- A busca usa a API pública gratuita do Openverse, sem chave e sem serviço pago.
- O agente tenta primeiro a consulta editorial e, se não encontrar correspondência válida, repete a busca pelo nome do produto/assunto.
- A correspondência normaliza maiúsculas, pontuação e acentos. São aceitas pequenas variações nos metadados, desde que pelo menos 75% dos termos distintivos do nome estejam presentes (com mínimo de dois termos quando houver mais de um).
- Identificadores numéricos de modelo são obrigatórios e precisam corresponder exatamente. Uma imagem de outro modelo não é aceita.
- Só são aceitas URLs HTTPS públicas, sem credenciais e sem portas não padrão.
- Só são aceitas as licenças CC0, PDM, CC BY, CC BY-SA e CC BY-ND. Autoria, página de origem, licença e URL da licença são armazenadas para atribuição.
- A atualização precisa ter uma imagem validada para cada item visual declarado para ficar visualmente pronta.
- Não é permitido substituir imagens específicas por uma foto genérica da categoria. Não há geração automática como fallback.

## Aprovação editorial e prontidão visual

A aprovação factual/editorial e a prontidão visual são estados separados:

- status = aprovado registra que a atualização passou pela revisão factual/editorial.
- verificacao_factual.estado_visual = pronto indica que todos os itens visuais possuem imagem específica validada.
- verificacao_factual.estado_visual = pendente_imagem indica que o conteúdo pode ser preservado no Neon, mas não deve aparecer no site nem entrar na distribuição social.

Quando a busca falha ou retorna um conjunto incompleto, o registro permanece armazenado com a aprovação factual e o estado visual pendente. Isso preserva o trabalho editorial sem apresentar uma publicação visual incompleta. A fila social exige estado visual pronto e evidência de imagem específica.

Registros antigos sem o campo estado_visual só são considerados visualmente prontos quando já possuem ao menos uma evidência imagem_item_visual com imagem_url.

## Apresentação no site

A listagem do Radar Tech consulta apenas atualizações visualmente prontas e utiliza a primeira imagem específica como capa do cartão. A página individual apresenta todas as imagens específicas, com texto alternativo, autoria, origem e licença. A imagem de capa também é usada nos metadados Open Graph e Twitter Cards.

Se uma imagem ficar indisponível no navegador, ela é ocultada sem quebrar o restante do cartão ou da análise.

## Distribuição social

A fila exige aprovação factual, estado visual pronto, imagem específica e fontes. LinkedIn e Facebook compartilham a URL da página individual, que fornece a prévia Open Graph. Instagram recebe a imagem pública específica. A idempotência e o isolamento de falhas por plataforma permanecem sob responsabilidade do módulo de distribuição.

## Isolamento

Nenhum arquivo do fluxo de artigos/notícias é alterado para implementar esta regra.

## Encaminhamento editorial de gadgets

A categoria Hardware foi removida da seleção aleatória de pautas evergreen em rodar_agente.py. Lançamentos, listas e comparativos de gadgets/modelos de dispositivos passam a ser tratados como pauta do Radar Tech, que tem coleta e publicação próprias. Isso não altera o serviço de imagens nem as regras editoriais dos artigos existentes.
