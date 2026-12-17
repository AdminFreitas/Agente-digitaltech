# Configuração dos módulos de comunicação do CRM

## E-mail profissional (Zoho)

O remetente do módulo é fixo: `digitaltech.digital@zohomail.com`.

Configure no serviço principal do Render:
- `ZOHO_SMTP_USER=digitaltech.digital@zohomail.com`
- `ZOHO_SMTP_PASSWORD=<senha de aplicativo Zoho>`
- `ZOHO_SMTP_HOST=smtp.zoho.com` (pode variar conforme o data center da conta)
- `ZOHO_SMTP_PORT=587`

Use senha de aplicativo, não a senha normal da conta. A tela informa se o SMTP está configurado; o backend não expõe a senha ao navegador. A campanha envia uma mensagem individual por destinatário, registra sucesso/falha e permite interromper a fila. A lista importada deve conter contatos que autorizaram o recebimento. O CRM só oferece os assinantes cadastrados com `ativo`, `confirmado` e `receber_email` habilitados.

Formatos de lista aceitos pela interface: CSV e TXT, com um e-mail por linha ou coluna. Limite atual: 500 destinatários por campanha.

## WhatsApp comum (WhatsApp Web)

O serviço Node independente fica em `whatsapp-service/`. Ele usa Baileys para vincular uma sessão do WhatsApp Web pelo QR Code. Não é a API oficial do WhatsApp Business e pode ser afetado por mudanças no protocolo, desconexões e restrições impostas pelo WhatsApp.

Crie um serviço Web Node no Render:
- Repositório: `AdminFreitas/Agente-digitaltech`
- Branch: `main` após a integração do PR
- Root Directory: `whatsapp-service`
- Build Command: `npm install`
- Start Command: `npm start`
- Health Check Path: `/health`
- Região: Virginia (mesma região do serviço principal)

Variáveis obrigatórias no serviço WhatsApp:
- `DATABASE_URL`: mesma URL de conexão do PostgreSQL Neon usada pelo CRM
- `WHATSAPP_SERVICE_TOKEN`: segredo aleatório forte, compartilhado somente com o serviço principal
- `WHATSAPP_AUTH_ENCRYPTION_KEY`: chave Base64 gerada com 32 bytes aleatórios; usada para criptografia AES-256-GCM das credenciais da sessão no Neon. Não perca essa chave: sem ela a sessão armazenada não poderá ser recuperada. Gere uma chave localmente com `python -c "import secrets,base64; print(base64.b64encode(secrets.token_bytes(32)).decode())"` e cadastre o resultado somente no ambiente do serviço Node.

Variáveis obrigatórias no serviço principal:
- `WHATSAPP_SERVICE_URL`: URL pública do serviço Node (sem barra final)
- `WHATSAPP_SERVICE_TOKEN`: exatamente o mesmo segredo do serviço Node

O estado de autenticação do WhatsApp é persistido na tabela `crm_whatsapp_auth_state` do Neon, criptografado com AES-256-GCM, não em disco local. O serviço também grava mensagens e campanhas no banco.

A conta vinculada deve ser usada apenas para contatos que autorizaram receber mensagens. A interface exige confirmação de consentimento, limita campanhas a 300 números e permite interromper campanhas. O serviço aplica intervalo entre mensagens, mas isso não elimina o risco de bloqueio por automação não oficial.

## Banco de dados

Antes de usar os módulos, aplique uma única vez a migration `database/migrations/006_crm_messaging.sql` no banco de produção. Ela cria tabelas novas de campanhas e sessão; não altera nem apaga tabelas existentes.

## Limitações operacionais

O plano gratuito do Render pode suspender serviços após períodos sem tráfego. Isso pode interromper a conexão em tempo real do WhatsApp; a sessão salva no Neon permite tentar reconectar após o serviço voltar, mas não mantém disponibilidade contínua. Para operação permanente, será necessário um serviço sempre ativo.
