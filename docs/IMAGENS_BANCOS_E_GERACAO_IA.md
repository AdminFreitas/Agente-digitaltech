# Imagens do DigitalTech: bancos e geração por IA

## Regra operacional

1. Buscar primeiro nas fontes já existentes e nas 20 fontes adicionais.
2. Verificar URL pública, formato, dimensões, relevância e licença/atribuição.
3. Se nenhum banco fornecer uma imagem válida, gerar uma imagem por IA gratuita.
4. Validar o arquivo gerado, armazená-lo no repositório público do portal e confirmar a URL.
5. Só usar a composição local Pillow como último recurso técnico se os geradores de IA estiverem indisponíveis.

A ausência de resultados em um banco ou a falta de uma chave opcional não encerra a cadeia. A publicação continua exigindo uma imagem armazenada e acessível.

## Fontes preservadas

Openverse, Wikimedia Commons, Pexels, Unsplash e Pixabay permanecem no projeto. As chaves de Unsplash e Pixabay, que já existiam mas não eram chamadas pelo fluxo central de capas, agora são utilizadas. Pexels continua integrado nos fluxos existentes.

## 20 novas fontes integradas

| # | Banco/coleção | Acesso |
|---:|---|---|
| 1 | Flickr (licenças CC BY/CC BY-SA, CC0 e domínio público; exige autorização prévia de uso comercial da API) | FLICKR_API_KEY + variável FLICKR_COMMERCIAL_PERMISSION=true |
| 2 | NASA Images | Público, sem chave |
| 3 | Smithsonian Open Access | SMITHSONIAN_API_KEY |
| 4 | The Metropolitan Museum of Art | Público, sem chave |
| 5 | Art Institute of Chicago | Público, sem chave |
| 6 | Cleveland Museum of Art | Público, sem chave |
| 7 | Wellcome Collection | Público, sem chave |
| 8 | Europeana | EUROPEANA_API_KEY |
| 9 | DigitalNZ | Público; chave opcional |
| 10 | Digital Public Library of America | DPLA_API_KEY |
| 11 | Library of Congress | Público, sem chave |
| 12 | Internet Archive | Público, sem chave |
| 13 | Biodiversity Heritage Library | BHL_API_KEY |
| 14 | Rijksmuseum | Público, sem chave |
| 15 | Nationaal Archief Open Data (coleção CC0 espelhada no Commons) | Público, sem chave |
| 16 | Museum of New Zealand Te Papa | TEPAPA_API_KEY |
| 17 | Science Museum Group | Público, sem chave; somente imagens com licença comercialmente compatível |
| 18 | Victoria and Albert Museum | Público, sem chave |
| 19 | Getty Open Content | Público, sem chave |
| 20 | Museum Data Service | MDS_API_TOKEN |

As credenciais são opcionais e devem ser adicionadas como GitHub Actions Secrets com os nomes acima. Flickr permanece desativado por padrão até haver autorização comercial expressa da plataforma; não basta criar uma chave. Não coloque chaves no código, nos arquivos versionados ou nos logs. Fontes sem credencial continuam funcionando normalmente.

Nem todo registro de cada coleção permite reutilização comercial. O adaptador filtra direitos por item; resultados sem licença aberta identificável, com restrição comercial ou sem atribuição suficiente são descartados. O número de fontes aumenta a chance de encontrar uma imagem, mas não autoriza uso de material protegido.

## Geração gratuita por IA

### Cloudflare Workers AI — FLUX.1 schnell
- Segredos: CLOUDFLARE_ACCOUNT_ID e CLOUDFLARE_API_TOKEN.
- Variável GitHub: CLOUDFLARE_FREE_PLAN_ENABLED=true, somente se a conta estiver no plano Workers Free.
- Modelo: @cf/black-forest-labs/flux-1-schnell.
- O plano gratuito oferece 10.000 neurônios por dia; ao esgotar a cota, novas chamadas falham. Em contas Workers Paid, o uso acima da franquia pode ser cobrado. Por segurança, o agente não chama Cloudflare sem a variável explícita de confirmação do plano Free.

### AI Horde
- Segredo opcional: AI_HORDE_API_KEY.
- Sem chave, o sistema usa a chave anônima pública.
- Serviço comunitário gratuito, operado por voluntários; tempo de fila depende da disponibilidade dos computadores voluntários.

A geração é feita somente depois da busca nos bancos. Se uma IA falhar, a outra é tentada. Se ambas estiverem indisponíveis, a composição local Pillow permanece como último recurso para evitar perder a publicação por uma indisponibilidade externa.

## Fluxos atendidos

- Artigos
- Notícias
- Investigação Digital
- Radar Tech

Artigos, Notícias e Investigação usam o serviço central de capas. Radar mantém a busca semântica específica por produto/tecnologia, valida o resultado e também aciona a geração por IA quando nenhum banco encontra imagem correspondente.
