# Política de segurança do Obscura

O fallback de navegador permanece desativado. Não habilitar por variável de ambiente, binário instalado ou alteração do extrator HTTP.

A ativação só poderá ser considerada depois que houver um serviço de navegação isolado com:
- execução em container/VM descartável, sem credenciais, cookies ou volumes do agente;
- política de egress aplicada fora do navegador, negando loopback, RFC1918, link-local, multicast, IPv4/IPv6 reservados, metadata endpoints e redes internas;
- proxy de saída que resolva DNS, valide todos os A/AAAA e fixe o IP conectado; cada redirecionamento e sub-recurso deve passar pela mesma política;
- bloqueio de UDP/QUIC, WebRTC, DNS direto, proxies e esquemas diferentes de HTTP/HTTPS;
- limite de tempo, CPU, memória, downloads, tamanho de resposta e quantidade de requisições;
- allowlist de portas 80/443, verificação TLS e logs sem conteúdo sensível;
- imagem de execução pinada por digest, dependências verificadas e testes de escape/SSRF/DNS rebinding.

A validação no processo Python não protege uma instância de navegador que faça novas resoluções DNS ou conexões de rede próprias. Até existir enforcement de egress fora do browser, páginas dependentes de JavaScript permanecem sem fallback. Não acessar endereços onion, áreas autenticadas, paywalls, CAPTCHA ou controles de acesso.
