# Política e fluxo de imagens — DigitalTech

## Regra operacional

1. Pesquisar primeiro nos bancos de imagens.
2. Consultar os provedores adicionais do Openverse e os bancos já configurados.
3. Validar correspondência temática, URL HTTPS, resposta HTTP, formato raster, dimensões e licença.
4. Descartar candidatos sem correspondência temática, licença comercial compatível, atribuição ou arquivo acessível.
5. Se nenhum banco retornar imagem aprovada, interromper o fluxo e bloquear a publicação; não gerar imagem por IA nem arte local.
6. Armazenar imagens licenciadas no repositório do site e confirmar a URL pública antes de persistir/publicar.
7. Registrar origem, autor, link de crédito e licença.

A imagem fornecida pelo proprietário no painel manual é preservada sem substituição ou processamento pela cadeia automática. Ela não é enviada à revisão editorial de imagens.

## Bancos já existentes preservados

- Openverse
- Wikimedia Commons
- Pexels
- Pixabay
- Unsplash (mantido no código; respeitar as regras de hotlink da API antes de ativar o envio local)

## Vinte fontes adicionais pesquisadas pelo catálogo Openverse

Os identificadores são resolvidos dinamicamente pelo endpoint oficial de estatísticas do Openverse; o código não presume slugs fixos.

1. Animal Diversity Web
2. Biodiversity Heritage Library
3. Brooklyn Museum
4. Cleveland Museum of Art
5. Digitalt Museum
6. Europeana
7. Smithsonian National Portrait Gallery
8. Smithsonian National Postal Museum
9. Smithsonian National Zoo
10. Smithsonian American Art Museum
11. Smithsonian Gardens
12. Smithsonian Libraries
13. SpaceX
14. StockSnap
15. SVG Silh
16. Thingiverse
17. Wellcome Collection
18. WOCinTech Chat
19. World Register of Marine Species
20. WP Photo Directory

Nem todo acervo terá imagem pertinente para cada pauta. A classificação semântica impede que uma imagem de outro assunto seja aceita apenas para preencher a capa. SVG e arquivos não raster são descartados pelo validador atual.

## Política sem fallback artificial

A cadeia editorial automática não usa AI Horde, Pollinations, modelos de geração de imagem nem arte local emergencial. Esses módulos podem continuar no repositório para outros usos autorizados, mas não podem fornecer capas de artigos, notícias, Investigação Digital ou Radar Tech.

Quando não houver imagem adequada em banco, a execução deve falhar de forma explícita. É preferível adiar uma publicação a publicar conteúdo sem imagem ou com ilustração artificial genérica.

O Unsplash permanece fora do fluxo de re-hospedagem: sua API exige hotlink das URLs retornadas e atribuição ao fotógrafo e à plataforma. Só poderá ser ativado em um fluxo que preserve essas condições e registre o evento de download quando aplicável.

## Direitos e qualidade

- Não aceitar licença desconhecida.
- Não aceitar licenças não comerciais para conteúdo do site monetizado.
- Aceitar apenas CC0, PDM e CC BY no fluxo atual.
- Rejeitar CC BY-SA e CC BY-ND até existir processo explícito para cumprir share-alike ou restrições de adaptação.
- Preservar atribuição e link da licença quando exigidos.
- Não tratar a origem do domínio como prova suficiente de licença.
- Não transformar ausência de resultado em aprovação automática.
- Não publicar URL de imagem sem confirmar que o arquivo está acessível.

## Fluxos cobertos

- Artigos
- Notícias
- Investigação Digital
- Radar Tech
- Publicação manual exige que o proprietário envie um arquivo ou informe uma URL de imagem.
- Publicação manual preserva a imagem informada e não aciona busca, geração ou validação editorial automática.
