Imagens específicas no Radar Tech

Esta regra pertence exclusivamente ao Radar Tech. O pipeline de artigos e o serviço de imagens dos artigos/notícias não são alterados por esta implementação.

Regra editorial:
- Um assunto ou produto: uma imagem representativa e correspondente.
- Dois produtos distintos: duas imagens, uma para cada produto.
- Quatro modelos de celular: quatro imagens, uma para cada modelo.
- Comparativos: uma imagem individual para cada produto comparado.

O gerador declara os itens visuais no JSON editorial, com nome e consulta específica. Cada nome precisa constar literalmente no corpo. Itens repetidos, ausentes do corpo ou sem identificação são rejeitados.

Busca e validação:
- A busca usa a API pública gratuita do Openverse, sem chave e sem serviço pago.
- A consulta é específica para cada item, e os metadados da imagem precisam conter os termos distintivos do nome do produto.
- Só são aceitas URLs HTTPS sem credenciais e sem portas não padrão.
- A busca precisa retornar uma imagem validável para cada item visual.
- Se qualquer item não tiver imagem correspondente, a atualização não é salva como aprovada e não entra na fila de distribuição.
- Não é permitido substituir imagens específicas por uma foto genérica da categoria. Não há geração automática como fallback.

Apresentação:
As imagens são persistidas junto às evidências do registro radar_updates. O site DigitalTech exibe a primeira imagem como capa nos cartões e todas as imagens específicas na página individual do Radar Tech.

Isolamento:
Nenhum arquivo do fluxo de artigos foi alterado para implementar esta regra.

## Encaminhamento editorial de gadgets

A categoria Hardware foi removida da seleção aleatória de pautas evergreen em rodar_agente.py. Lançamentos, listas e comparativos de gadgets/modelos de dispositivos passam a ser tratados como pauta do Radar Tech, que tem coleta e publicação próprias. Isso não altera o serviço de imagens nem as regras editoriais dos artigos existentes.
