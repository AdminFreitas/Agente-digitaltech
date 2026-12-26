# Política e fluxo de imagens — DigitalTech

## Regra operacional

1. Pesquisar primeiro nos bancos de imagens.
2. Consultar os provedores adicionais do Openverse e os bancos já configurados.
3. Validar correspondência temática, URL HTTPS, resposta HTTP, formato raster, dimensões e licença.
4. Se nenhum resultado adequado passar pela validação, tentar geração por IA gratuita.
5. Se os provedores de IA estiverem indisponíveis, produzir arte editorial local de emergência.
6. Armazenar a imagem no repositório do site e confirmar a URL pública antes de persistir/publicar.
7. Registrar origem, autor, link de crédito, licença ou indicação de geração por IA.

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

## Geração por IA gratuita

- **AI Horde:** primeira opção, rede distribuída de workers voluntários, sem chave paga. A fila depende da disponibilidade dos workers.
- **Pollinations:** segunda opção, somente quando POLLINATIONS_API_KEY estiver configurada e o catálogo anunciar um modelo de imagem integralmente gratuito. O código rejeita modelos com preço diferente de zero e modelos com cobrança adicional de segurança.
- **Arte local de emergência:** composição original com Pillow, usada apenas se os geradores externos falharem. Não é apresentada como imagem fotográfica nem como imagem gerada por IA.

Para ativar o segundo gerador, cadastrar o segredo POLLINATIONS_API_KEY no ambiente do GitHub Actions e no Render quando o serviço também for executado por lá. A chave deve permanecer fora do repositório.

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
