# Política de armazenamento do Agente DigitalTech

## Regras do repositório

- Não versionar inventários completos de diretórios, dumps locais, bancos SQLite, ambientes virtuais, caches ou logs.
- Não manter cópias de segurança de código dentro do repositório: o histórico Git preserva as versões anteriores.
- Manter arquivos-fonte, migrations, testes e documentação operacional concisa.
- Não incluir segredos, arquivos .env ou credenciais em inventários ou relatórios.

## Conteúdo editorial e Neon

- O Markdown é a fonte canônica do conteúdo editorial.
- HTML deve ser renderizado na camada de apresentação e não duplicado no banco.
- URLs e metadados de imagens devem ser armazenados; bytes de imagens não devem ser codificados em Base64 nas linhas editoriais.
- A remoção de colunas redundantes e a limpeza dos registros existentes exigem migration revisada e autorização antes de qualquer aplicação.
- Nenhuma limpeza de dados deve ocorrer em produção sem autorização explícita e plano de recuperação.

## Histórico Git

Excluir arquivos do diretório atual reduz o conteúdo da versão de trabalho, mas não remove os blobs das versões anteriores. Não reescrever o histórico nem forçar push como rotina de limpeza.
