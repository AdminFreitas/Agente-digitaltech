# Operação de Investigação Digital

## Extração de fontes

O fluxo prioriza o extrator HTTP já existente, com validação de URL pública, DNS e redirecionamentos, seguido de Trafilatura para identificar o conteúdo principal.

O **Obscura v0.2.9** é instalado nos workflows de Notícias e Artigos a partir do release oficial e é um fallback opcional, invocado somente quando o extrator principal não consegue obter texto de uma página pública que dependa de JavaScript. É executado localmente, se o binário estiver instalado e disponível no PATH (ou indicado por `OBSCURA_BIN`). O projeto upstream é open source sob Apache-2.0; o fluxo usa o comando normal de extração, sem modo stealth, proxy ou serviço hospedado.

### Limites obrigatórios

- Obscura não substitui a validação de URL do agente.
- O destino continua restrito a HTTP/HTTPS público; IPs privados, loopback, redes internas e portas não permitidas continuam bloqueados.
- Não habilitar `--allow-private-network`, `--stealth` ou proxy.
- Obscura não é um gateway Tor e não habilita acesso a endereços `.onion` ou conteúdo protegido por autenticação.
- Não contornar paywalls, logins, CAPTCHAs ou controles de acesso.
- O fallback só retorna texto extraído; conteúdo integral não é persistido no Neon. O agente registra URL, metadados, hash, trecho mínimo e método de extração.
- Se o binário não estiver instalado, falhar ou exceder o timeout, o extrator retorna a falha controlada existente. Não flexibilizar os quality gates.

### Configuração opcional

- `OBSCURA_BIN`: caminho/nome do executável; padrão `obscura`.
- Timeout de navegação: limitado pelo serviço de extração (10 segundos mais margem de processo).

## Publicação investigativa

A geração e publicação usam o mesmo quality gate, revisão factual, SEO, validação de idioma e validação de capas do pipeline tradicional. A decisão é autônoma: não existe aprovação humana obrigatória. Falhas em fontes, corroboração, conteúdo, imagem ou persistência interrompem a publicação.
