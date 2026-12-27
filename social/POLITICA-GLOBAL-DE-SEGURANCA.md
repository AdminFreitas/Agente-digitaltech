# Política global de segurança e anti-bloqueio

Vale para TODAS as redes. Se uma regra de rede específica for mais restritiva, a mais restritiva vence.

## 1. Regras obrigatórias `[PROJETO]`
1. Publicar somente **artigos** do DigitalTech com `status = 'publicado'`. Notícias nunca.
2. Usar o texto real do artigo como única fonte de fatos. Proibido inventar números, citações, datas ou conclusões.
3. Um texto **diferente** por rede. Proibido publicar cópias idênticas ou quase idênticas.
4. Usar **apenas APIs oficiais** com autorização OAuth. Proibido automatizar o navegador, simular cliques ou usar scraping.
5. Proibido: comprar curtidas/seguidores, comentar em massa, seguir/deixar de seguir em massa, DMs em massa, pods de engajamento.
6. Proibido engagement bait ("comente SIM", "curta para ver", "marque 3 amigos"). O LinkedIn declarou combate a isso. `[OFICIAL]` (news.linkedin.com, 12/03/2026)
7. Proibido hashtags irrelevantes ou em excesso (máx. definido por rede nos arquivos específicos).
8. Respeitar limites de taxa e cotas de cada API; ao receber HTTP 429, aplicar *backoff* [recuo progressivo] e não insistir.
9. **Nunca reenviar** uma publicação se houver dúvida se a primeira concluiu (ver reconciliação).
10. Não publicar se: artigo indisponível no Neon ou sem arquivo Markdown no GitHub, texto abaixo do mínimo ou URL do artigo respondendo diferente de HTTP 200. A exigência de imagem é por rede: LinkedIn aceita texto puro; Facebook aceita link; Instagram exige imagem pública válida.
11. Segredos só em variáveis de ambiente/GitHub Secrets. Nunca em log, commit, mensagem de erro ou MD.
12. Conteúdo gerado por IA deve respeitar rótulos exigidos pela rede quando existirem (ver arquivo de cada rede).

## 2. Frequência inicial `[PROJETO]` (conservadora, ajustável por métricas)
| Rede | Máx. posts/dia | Intervalo mínimo entre posts |
|---|---|---|
| LinkedIn | 2 | Conforme as duas janelas agendadas e a cota global |
| Facebook | 2 | 6 h |
| Instagram | 1 | 20 h |
| X | 3 | 3 h |
| Pinterest | 3 Pins/dia (variações do mesmo artigo permitidas só se visualmente diferentes) | 4 h |
| TikTok | 0 (desativado até decisão, ver `tiktok/`) | - |

Esses números são **teto interno do projeto**, não limites oficiais. Limites oficiais (quando existem)
estão em cada `API-E-AUTOMACAO.md`.

## 3. Kill switch e circuit breaker `[PROJETO]`
- `SOCIAL_KILL_SWITCH=true` (ou linha em `social_config`) → o agente não publica nada.
- Circuit breaker por rede: 3 erros consecutivos de autenticação/permissão/política → rede pausada
  (`social_redes.ativa = false`) e alerta enviado. Reativação é ação deliberada, não automática.
- Sinais que pausam a rede na hora: HTTP 401/403, mensagem de conta restrita, aviso de violação,
  queda súbita de alcance acompanhada de aviso da plataforma.

## 4. Anti-duplicação (idempotência)
Chave única: `(artigo_id, rede, conta_destino, versao_conteudo)`.
Fluxo seguro:
1. Inserir linha com estado `reservado` (a restrição UNIQUE impede segunda reserva).
2. Passar a `enviando` e gravar `chave_idempotencia` + horário.
3. Chamar a API.
4. Gravar `publicado` + `post_id_externo`, ou `erro`.
5. Se o processo morrer em `enviando`: o job de **reconciliação** consulta a API da rede
   (lista de posts recentes da conta) e procura pelo texto/URL. Achou → `publicado`. Não achou **e**
   passaram-se mais de X min → `falha_reenfileirada`. Em dúvida real → `requer_conferencia`
   (fica parado e alerta; **não** republica).

## 5. Proteção de credenciais
- Menor privilégio: cada job recebe só os segredos das redes que usa.
- Tokens têm validade; guardar data de expiração e alertar com antecedência (renovação).
- Nunca logar `Authorization`, tokens ou corpo de resposta de OAuth.

## 6. Direitos de imagem
- Usar a imagem do artigo somente se a licença permitir o uso/adaptação feito (recorte, texto sobreposto).
- Guardar `imagem_fonte`, `imagem_autor`, `imagem_link` (já existem na tabela `artigos`) e creditar quando a licença exigir.
- Imagem gerada por IA (Pollinations): verificar termos e rótulos exigidos pela rede. `[A-VALIDAR]`
