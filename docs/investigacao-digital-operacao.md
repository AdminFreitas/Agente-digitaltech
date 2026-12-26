# Operação de Investigação Digital

## Extração de fontes

O fluxo prioriza o extrator HTTP existente, com validação de URL pública, resolução DNS fixada no socket e validação individual de cada redirecionamento. O conteúdo principal é identificado com Trafilatura.

### Obscura: desativado por segurança

O fallback Obscura permanece **desativado no código e não é instalado pelos workflows**. A validação DNS do extrator HTTP não protege um navegador externo que resolva o DNS novamente ou siga redirecionamentos por conta própria. Uma variável de ambiente não pode reativar o fallback.

Para reavaliar o Obscura será necessário um componente de navegação isolado, com controle de saída de rede em todas as requisições, validação de cada destino/redirecionamento e proteção contra DNS rebinding. Até existir essa arquitetura, páginas que dependam exclusivamente de JavaScript podem não ser extraídas. A falha é preferível a contornar os controles de segurança.

### Limites obrigatórios

- Não habilitar `--allow-private-network`, `--stealth` ou proxy.
- Não permitir loopback, IPs privados, redes internas ou portas não permitidas.
- Obscura não é um gateway Tor e não habilita acesso a endereços `.onion` ou conteúdo protegido por autenticação.
- Não contornar paywalls, logins, CAPTCHAs ou controles de acesso.
- O agente registra URL, metadados, hash, trecho mínimo e método de extração; não persiste cópias integrais das páginas.
- Falha de extração não reduz os critérios editoriais nem a exigência de corroboração.

## Independência e seleção das fontes

A descoberta consulta primeiro o Google News RSS e depois feeds oficiais e veículos secundários. Para evitar que muitos resultados de agregadores ocupem toda a coleta, o Google News contribui com no máximo seis candidatos e cada feed adicional com até três; os feeds institucionais/oficiais são consultados antes dos veículos jornalísticos.

A busca começa com uma consulta temática precisa; se não houver resultados suficientes, tenta uma consulta OR e uma consulta complementar OR direcionada a veículos técnicos independentes e comunidades especializadas reconhecidas em OSINT/OPSEC, com prioridade sobre resultados genéricos. O extrator avalia um conjunto ampliado de candidatos (até 24 páginas, conforme o limite configurado), sem persistir páginas completas. A seleção agrupa por domínio registrável e mantém a melhor evidência classificada daquele domínio, priorizando uma fonte primária e uma secundária reconhecida. Páginas de marketplaces e conteúdo comercial de usuário são classificadas como baixa confiabilidade e não satisfazem a corroboração. A lista especializada inclui publicações como Bellingcat, OSINT Curious, IntelTechniques e Privacy Guides.

A corroboração exige ao menos uma fonte primária e uma fonte secundária reconhecida em domínios registráveis distintos. A validação também rejeita pares com hash de conteúdo idêntico ou título normalizado idêntico, reduzindo o risco de contar republicações como confirmação independente. O hash é persistido apenas como metadado; o conteúdo integral não é armazenado. A classificação de domínio continua sendo um sinal de triagem, não prova automática de veracidade ou independência editorial. Se a coleta não encontrar essa combinação, a publicação permanece bloqueada.

O workflow mantém um job de validação sem credenciais para pull requests e pushes relevantes. Ele compila os módulos e executa verificações determinísticas de fontes primárias/secundárias, domínios compartilhados, conteúdo duplicado, títulos idênticos e marketplaces. Após um push validado em `main`, o job de produção executa a rotina normal; agendamentos e disparos manuais permanecem disponíveis.

## Persistência e publicação

O pipeline reutiliza pesquisa, revisão factual, quality gate, SEO, validação de idioma e validação de capa. A decisão editorial é autônoma: não existe aprovação humana obrigatória. Falhas em fontes, corroboração, conteúdo, imagem ou persistência interrompem o fluxo.

A persistência investigativa usa upsert por slug e grava a investigação como `rascunho`. A publicação só ocorre quando o fluxo é executado com a opção explícita de publicação e todas as validações são aprovadas. O workflow de homologação do Neon de desenvolvimento está arquivado em `workflow-archive/`; não é executado pelo workflow de produção e não deve ser tratado como evidência de homologação ativa.

O workflow `gerar-investigacao-digital.yml` executa a rotina agendada e permite disparo manual com subcategoria e tema opcionais. A execução usa somente OpenRouter com modelos identificados como gratuitos; não recebe chaves de outros provedores. Antes de chamar IA, valida o endpoint, as cinco subcategorias, as quatro colunas necessárias, as tabelas auxiliares e os privilégios do usuário do banco. Se o schema ou as permissões estiverem incompletos, interrompe sem gerar nem publicar.

A execução #65 confirmou o pré-voo de produção, mas falhou na corroboração. A primeira execução pós-merge (#51897272541) repetiu o bloqueio por falta de fonte secundária. A segunda (#51897676869) conseguiu 16 extrações, selecionou 5 fontes (4 primárias e 1 secundária) e passou pela corroboração, mas a verificação factual rejeitou uma URL que não correspondia literalmente à allowlist de evidências. O pipeline interrompeu antes de persistir ou publicar.

A correção do revisor normaliza somente variações seguras de URLs já presentes nas evidências (www, barra final, ordem de parâmetros e parâmetros de rastreamento), devolve a URL original permitida e mantém o bloqueio para host, caminho ou URL não evidenciados. A retentativa lista explicitamente as URLs permitidas. Esta alteração não modifica critérios de suporte factual, migrations, tabelas, permissões ou credenciais do Neon.
