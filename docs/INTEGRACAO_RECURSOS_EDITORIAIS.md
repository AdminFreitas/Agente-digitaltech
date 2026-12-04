# Integração de pesquisa e inteligência editorial

## Objetivo

Complementar o agente atual sem substituir sua arquitetura de pesquisa, redação, revisão, SEO, publicação no site ou publicação social.

## Diagnóstico do código existente

O repositório já possui:
- Coleta RSS em agents/pesquisador.py.
- Deduplicação por GUID/URL e similaridade textual.
- Qualificação de fonte, recência, veracidade e tema sensível.
- Pontuação editorial e consolidação de fontes em agents/editor_chefe.py.
- Geração de notícias em agents/editor.py.
- Revisão editorial em agents/revisor.py.
- SEO/GEO em agents/seo.py.
- Publicação e persistência em pipeline/gerar_noticias.py.

Portanto, não foi copiado outro agregador completo nem outro publicador social.

## Componentes incorporados

### Trafilatura
- Projeto: https://github.com/adbar/trafilatura
- Licença: Apache-2.0.
- Dependência fixada em requirements.txt.
- Uso: extrair texto principal e metadados da URL original após o candidato passar pelas verificações de duplicidade.
- Não grava texto extraído no Neon.
- Se a extração falhar, o pipeline continua usando o resumo RSS.
- O download tem limites de tamanho, timeout, redirecionamentos controlados e bloqueio de endereços locais/privados. O socket conecta diretamente ao IP público validado, mantendo o hostname original para o cabeçalho Host e a validação TLS; isso evita uma segunda resolução DNS no momento da conexão.

### Agent Skills editoriais

Foram criadas Skills próprias do DigitalTech em .agents/skills/:
- editorial-research: pesquisa, fontes e datas.
- editorial-fact-review: revisão factual com evidências.
- editorial-seo: checklist SEO/GEO.
- editorial-content-strategy: seleção e diferenciação de pautas.

As Skills orientam clientes/agentes que leem o formato SKILL.md. Elas não são automaticamente executadas pelo runtime Python. A execução real da extração e da revisão é feita pelos módulos Python integrados ao pipeline.

As ideias foram adaptadas dos projetos:
- https://github.com/coreyhaines31/marketingskills (MIT): estratégias de conteúdo e SEO.
- https://github.com/bradtraversy/editorial-workflow (MIT): funções especializadas de revisão factual, técnica e SEO.

Não foi importado o coordenador editorial completo nem suas aprovações manuais, pois o DigitalTech já tem pipeline próprio e busca automação.

### MCP local

Foi adicionado mcp_server.py usando o SDK oficial Python do MCP (mcp==2.3.0).

Ferramentas disponibilizadas:
- listar_noticias_recentes: consulta os candidatos RSS já qualificados.
- extrair_conteudo_publico: extrai conteúdo de uma URL pública com as mesmas proteções do pipeline.
- gerar_briefing_editorial: usa o pesquisador atual para montar um briefing.

O servidor usa somente STDIO e é somente leitura. Não oferece ferramentas para publicar, alterar o banco, acessar secrets ou operar redes sociais.

## Projetos avaliados e não copiados

### News Agent
https://github.com/huawolf/news-agent

Agregador de sinais de investimento com RSS, deduplicação BM25, pontuação LLM, API e MCP. Não foi copiado porque o agente DigitalTech já possui coleta RSS, deduplicação, classificação, pontuação e distribuição por pipeline. A dependência Python 3.12+ do projeto também exige compatibilidade própria, enquanto o pipeline atual é validado em Python 3.11.

### AI Research Arm
https://github.com/guzus/ai-research-arm

Usado como referência arquitetural para pesquisa com fontes, síntese, validação e histórico versionado. Não foi importado porque é uma aplicação completa e autônoma, com dashboard e workflows próprios, não uma biblioteca de integração.

### HENU SOCIAL
https://github.com/henu-os/HENU-SOCIAL

Não integrado. O projeto declara muitas integrações sociais e MCP, mas possui histórico público muito pequeno na avaliação. Também adicionaria uma aplicação Laravel/PHP e licença AGPL-3.0. Os publicadores próprios do DigitalTech foram preservados.

### Crawl4AI
https://github.com/unclecode/crawl4ai

Não integrado nesta etapa. O crawler oferece capacidades úteis, inclusive navegação de páginas dinâmicas, mas a extração de matérias públicas do fluxo RSS pode ser atendida inicialmente pelo Trafilatura, com menor peso operacional. Crawl4AI poderá ser reavaliado se forem necessárias páginas renderizadas por JavaScript.

### WordPress MCP Adapter
https://github.com/WordPress/mcp-adapter

Não utilizado porque o DigitalTech usa API e arquitetura próprias, não WordPress.

### MCP reference servers
https://github.com/modelcontextprotocol/servers

Usados como referência do protocolo. Os mantenedores descrevem esses servidores como exemplos de referência, não soluções automaticamente prontas para produção.

## Fluxo após a integração

1. RSS coleta candidatos.
2. Pesquisador e EditorChefe qualificam, pontuam e deduplicam.
3. Pipeline verifica se a URL já foi processada.
4. Trafilatura tenta extrair texto e metadados da matéria original.
5. Editor recebe o texto de origem como dado não confiável e redige sem copiar.
6. Revisor compara o conteúdo com o contexto de origem quando a extração foi possível.
7. SEO/GEO continua usando o agente existente.
8. O fluxo de persistência e publicação existente permanece responsável pela saída.
9. Falha de extração não bloqueia o pipeline: o resumo RSS continua como fallback.

## Configuração do MCP

Instale as dependências do projeto e execute:

    python mcp_server.py

O servidor usa STDIO. Configure o cliente MCP local com o comando python e o argumento mcp_server.py, usando o diretório do projeto como cwd.

Não configure esse servidor para exposição pública via HTTP. As ferramentas são destinadas a um cliente local confiável.

## Validação HTTP real e integração do pipeline

O workflow `.github/workflows/testes.yml` executa também o teste opt-in
`tests/test_source_extractor_live.py`. Na execução de 4 de dezembro de 2026:

- A coleta HTTP real da matéria pública da TechCrunch foi concluída.
- O extrator identificou e entregou o conteúdo ao redator e ao revisor.
- O teste percorreu a orquestração de geração de notícia e a chamada de persistência.
- Banco/repositório, LLM, extração de imagem e publicação foram substituídos por dublês.
- Nenhum dado foi gravado no Neon e nenhuma notícia foi publicada.

Esse teste valida a integração real da coleta externa com o pipeline, mas
não substitui um deploy Preview/staging com credenciais e serviços reais.
O teste utiliza dublês para impedir efeitos colaterais e custos externos.

## Limites desta integração

- Nenhuma migração ou alteração do Neon.
- Nenhuma mudança nos publicadores sociais.
- Nenhuma publicação automática adicional.
- Nenhum token ou segredo novo.
- O MCP não expõe escrita no banco nem publicação.
- O extrator não armazena o conteúdo integral das páginas.
