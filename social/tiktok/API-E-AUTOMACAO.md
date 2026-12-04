# TikTok — API e automação

## Viabilidade de publicação pública e sem intervenção humana: NÃO CONFIRMADA [OFICIAL]

A Content Posting API oferece Direct Post para vídeos e fotos, mas o fluxo oficial exige consultar as informações do criador e obter consentimento explícito antes de enviar o conteúdo. O app também precisa solicitar e receber aprovação do escopo video.publish.

### Condições oficiais

| Situação | Resultado |
|---|---|
| Cliente/app sem auditoria | Conteúdo enviado por Direct Post fica restrito à visualização privada |
| Cliente aprovado em auditoria | Pode remover a restrição de visibilidade, sujeito às regras e à experiência exigidas pelo TikTok |
| Direct Post | Exige consulta de informações do criador e consentimento explícito antes do envio |
| Publicação de foto | Suportada; a imagem deve estar em domínio ou prefixo de URL verificado |

Fontes oficiais:
- https://developers.tiktok.com/docs/en/content-posting-api-reference-direct-post
- https://developers.tiktok.com/docs/en/content-posting-api-get-started
- https://developers.tiktok.com/docs/en/content-sharing-guidelines

## Decisão de arquitetura do DigitalTech

Não ativar publicação pública autônoma do TikTok por rotina agendada enquanto o aplicativo não for auditado e o fluxo de consentimento não estiver implementado e aprovado.

Opções compatíveis com as regras:
1. Deixar TikTok fora da publicação pública automática por enquanto.
2. Gerar vídeo/foto e preparar um envio como rascunho para o criador concluir no aplicativo TikTok.
3. Solicitar auditoria do app e implementar o fluxo oficial de consulta do criador, opções de privacidade e consentimento antes de considerar Direct Post.

A opção 2 exige uma ação do usuário e, portanto, não atende à meta de 100% automático. A opção 3 só pode ser considerada depois da aprovação oficial; não é garantia de aprovação.

## Segurança

- Nunca incluir client_secret, access token ou refresh token no código ou em arquivos versionados.
- Guardar credenciais em GitHub Actions Secrets ou cofre de segredos equivalente.
- Não tentar contornar auditoria, consentimento, modo privado ou restrições de visibilidade.
- Respeitar limites de chamadas; o endpoint Direct Post documenta limite de seis inicializações por minuto por access token.

## Conclusão

TikTok permanece fora da primeira fase de publicação pública totalmente automática. A implementação só avança por integração oficial, auditoria e consentimento previsto pela plataforma.
