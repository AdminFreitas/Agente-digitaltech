# Descoberta editorial compartilhada

O agente usa o Last30Days como fonte de descoberta, não como prova de volume de buscas do Google.
O export JSON `discovery/1.1` é validado e os links de evidência precisam ser HTTPS públicos.

## Regras por categoria

- **Artigos:** os sinais recentes são contexto para selecionar um ângulo evergreen alinhado à categoria. O gerador continua fazendo pesquisa aprofundada, revisão factual, SEO e publicação.
- **Notícias:** a pauta continua vindo de RSS e passa pelos filtros atuais de recência, deduplicação e verificação. A correspondência com tópicos do Last30Days aplica somente um bônus limitado de prioridade; não substitui fontes nem aprova notícia.
- **Radar Tech:** mantém o coletor de GitHub/RSS e incorpora os sinais Last30Days pelo adaptador próprio, com histórico para não declarar crescimento sem comparação.

## Fallback e limites

Se a coleta Last30Days falhar, estiver vazia ou não produzir evidências válidas, Artigos e Notícias seguem com os coletores atuais. Nenhuma chave de provedor de IA é passada ao processo Last30Days. O agente principal permanece em Python 3.11; a skill roda isolada em Python 3.12 e Node 22.

O GDELT complementa as notícias com cobertura recente em português (janela máxima de 72 horas), sem chave de API. O RSS atual já inclui o Hacker News; o Radar mantém consultas à API pública do GitHub. O Search Console e a API oficial do Google Trends não são ativados implicitamente: dependem de acesso/credenciais próprios. A pontuação editorial é um ranking interno dos sinais recebidos, não uma métrica de pesquisa do Google.
