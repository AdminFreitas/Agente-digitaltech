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

## Entrega pública das capas

O serviço grava a capa em `public/images/covers/{slug}.{ext}` no repositório público do site. A URL canônica `https://www.digitaltech.digital/images/covers/...` é preferida quando já está disponível. Como o commit de um arquivo pela API do GitHub pode não iniciar imediatamente um novo deploy da Vercel, o serviço também monta e valida a URL pública correspondente em `raw.githubusercontent.com`. A URL usada no artigo é sempre aquela que respondeu HTTP 200, com `Content-Type: image/*` e corpo não vazio. Se as duas origens falharem, a persistência e a publicação continuam bloqueadas. O fallback não ignora validação de imagem, licença ou política editorial.

A execução #51898239547 concluiu pesquisa, corroboração e verificação factual, mas falhou após o upload da capa porque a URL da Vercel permaneceu em HTTP 404 por 30 minutos. O arquivo foi encontrado no repositório do site. Um deploy de produção da Vercel para o commit do arquivo confirmou HTTP 200 para a capa em `www.digitaltech.digital`; o artigo, porém, não existia no Neon porque a etapa de persistência ainda não havia sido alcançada. A correção passa a validar uma segunda origem pública antes de bloquear o fluxo.

## Relevância temática das fontes

A descoberta não pode aprovar fontes apenas por confiabilidade e diversidade de domínios. A consulta prioriza termos técnicos e siglas presentes no tema (por exemplo, metadados, DNS, cabeçalhos e HTTP), deixando termos genéricos como investigador, digital, nuvem e ferramentas fora da primeira consulta. Para pautas de DNS/HTTP, são incluídas referências primárias como RFC 1035, documentação DNS da Cloudflare e a referência de cabeçalhos HTTP da MDN. Para pautas de IoT, a busca também prioriza IoT, dispositivos e vulnerabilidades e inclui referências primárias da OWASP e do NIST. Para redes de anonimato, a consulta prioriza OSINT, servidores expostos e anonimato; inclui suporte e métricas oficiais do Tor Project, classificado como fonte primária. Para mercados escuros, prioriza OSINT, mercados, dark web e takedown, consulta veículos especializados e executa uma busca oficial direcionada a Europol, DOJ e Interpol. Para pautas de redes de anonimato, a busca prioriza OSINT, servidores expostos e anonimato e inclui documentação e métricas oficiais do Tor Project como fontes primárias. Após a extração, cada página recebe uma pontuação determinística por conceitos específicos presentes no tema. Só seguem para o briefing fontes que correspondam a até dois conceitos específicos do tema (um conceito quando a pauta tiver apenas um termo específico); o conjunto precisa conter ao menos duas fontes relevantes, independentes e com níveis primário e secundário. Se esse mínimo não for atingido, a pesquisa termina como insuficiente antes da geração do artigo. O revisor factual permanece como controle posterior e não tem seus critérios relaxados.

A execução #51911546275 mostrou a necessidade desse gate: a busca retornou cinco fontes, mas o revisor identificou que as afirmações sobre proxies, Nmap e aspectos legais não eram sustentadas pelo material selecionado. O pipeline bloqueou a publicação, como deveria.

## Metadados SEO

O título SEO deve ter entre 30 e 65 caracteres. O agente solicita a mesma faixa ao modelo e, se a resposta vier vazia ou fora do intervalo, usa um fallback determinístico derivado do título editorial: trunca por palavra quando necessário e acrescenta a categoria quando o título for curto. O fallback não cria fatos nem relaxa a validação dos demais campos SEO. A publicação continua bloqueada se slug, descrição, palavras-chave, tags, Open Graph, alt ou intenção de busca não passarem na validação.

A execução #51911318752 confirmou a capa em produção, mas foi interrompida porque o modelo devolveu título SEO fora da faixa em duas tentativas. A correção alinha o prompt à validação e normaliza deterministicamente o título a partir do título editorial, preservando o bloqueio para qualquer outro metadado inválido.

## Persistência e publicação

O pipeline reutiliza pesquisa, revisão factual, quality gate, SEO, validação de idioma e validação de capa. A decisão editorial é autônoma: não existe aprovação humana obrigatória. Falhas em fontes, corroboração, conteúdo, imagem ou persistência interrompem o fluxo.

A persistência investigativa usa upsert por slug e grava a investigação como `rascunho`. A publicação só ocorre quando o fluxo é executado com a opção explícita de publicação e todas as validações são aprovadas. O workflow de homologação do Neon de desenvolvimento está arquivado em `workflow-archive/`; não é executado pelo workflow de produção e não deve ser tratado como evidência de homologação ativa.

O workflow `gerar-investigacao-digital.yml` executa a rotina agendada e permite disparo manual com subcategoria e tema opcionais. A execução usa somente OpenRouter com modelos identificados como gratuitos; não recebe chaves de outros provedores. Antes de chamar IA, valida o endpoint, as cinco subcategorias, as quatro colunas necessárias, as tabelas auxiliares e os privilégios do usuário do banco. Se o schema ou as permissões estiverem incompletos, interrompe sem gerar nem publicar.

A execução #65 confirmou o pré-voo de produção, mas falhou na corroboração. A primeira execução pós-merge (#51897272541) repetiu o bloqueio por falta de fonte secundária. A segunda (#51897676869) conseguiu 16 extrações, selecionou 5 fontes (4 primárias e 1 secundária) e passou pela corroboração, mas a verificação factual rejeitou uma URL que não correspondia literalmente à allowlist de evidências. O pipeline interrompeu antes de persistir ou publicar.

A correção do revisor normaliza somente variações seguras de URLs já presentes nas evidências (www, barra final, ordem de parâmetros e parâmetros de rastreamento), devolve a URL original permitida e mantém o bloqueio para host, caminho ou URL não evidenciados. A retentativa lista explicitamente as URLs permitidas. Esta alteração não modifica critérios de suporte factual, migrations, tabelas, permissões ou credenciais do Neon.
