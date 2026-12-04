# TikTok — Diretrizes e políticas

Leitura em 2026-12-04. Fonte principal: developers.tiktok.com/docs/en/content-sharing-guidelines (atualizada 04/08/2026).

## Regras `[OFICIAL]`
- Não adicionar marca, logotipo, marca d'água, **link** ou texto promocional sobre/dentro do conteúdo enviado ao TikTok; pode levar a conteúdo apagado ou conta desativada.
- Direct Post API em app **não auditado**: só `SELF_ONLY` (visualização privada), máx. 5 usuários por 24 h, contas devem estar privadas ao postar.
- Mesmo auditado, há limite de posts por criador em 24 h (tipicamente em torno de 15, valor variável, compartilhado entre apps).
- Uso pretendido: **ajudar criadores autênticos a postar conteúdo original**. **Não aceitável**: app que copia conteúdo de outras plataformas; **ferramenta para subir conteúdo nas contas que você ou sua equipe gerencia**; app limitado a teste/uso interno.
- Exigências de UX: mostrar o nickname da conta, **usuário escolhe manualmente a privacidade (sem valor padrão)**, escolhe comentários/duet/stitch (nenhum marcado por padrão), declaração de consentimento de música antes de publicar, divulgação de conteúdo comercial, prévia do conteúdo, consentimento explícito antes do envio.

## Consequência direta para o projeto (leitura honesta)
O fluxo "agente autônomo publica sem ninguém decidir nada, em conta própria" **conflita** com estas diretrizes:
1. É uma ferramenta para conta própria (listado como não aceitável).
2. A UX oficial exige decisões do usuário na hora de postar (privacidade sem padrão, consentimentos).
Isso é a leitura do texto oficial; a decisão final de uma auditoria é do TikTok. Tentar contornar seria violar política.

## O agente NÃO PODE
Publicar no TikTok por automação não oficial, embutir logotipo/link/marca d'água no vídeo, reaproveitar conteúdo de terceiros.
