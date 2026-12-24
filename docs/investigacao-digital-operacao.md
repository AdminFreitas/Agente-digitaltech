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

## Independência das fontes

A corroboração conta domínios registráveis por meio da Public Suffix List empacotada em `tldextract`, sem download de lista durante a execução. Subdomínios do mesmo domínio registrável contam como uma única origem. A aprovação continua exigindo ao menos uma fonte primária e uma fonte secundária reconhecida em domínios registráveis distintos. A classificação de domínio é um sinal de triagem, não prova automática de veracidade ou independência editorial.

## Persistência e publicação

O pipeline reutiliza pesquisa, revisão factual, quality gate, SEO, validação de idioma e validação de capa. A decisão editorial é autônoma: não existe aprovação humana obrigatória. Falhas em fontes, corroboração, conteúdo, imagem ou persistência interrompem o fluxo.

A persistência investigativa usa upsert por slug e grava a investigação como `rascunho`. A publicação é explicitamente desativada no fluxo de homologação. O workflow `homologar-investigacao-neon-dev.yml` executa o pipeline com serviços externos simulados e repositório SQL real no Neon de desenvolvimento; exige o segredo `NEON_DEV_DATABASE_URL`. O teste verifica os campos persistidos e remove somente o registro temporário criado pelo próprio teste.

A homologação de persistência não equivale a homologar geração editorial com um provedor real. Antes de ativar geração automática real, ainda será necessário definir um provedor comprovadamente gratuito, confirmar seus limites e integrar o agendamento sem apontar para o banco de produção.
