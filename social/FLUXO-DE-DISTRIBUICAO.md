# Fluxo de distribuição

```
Artigo publicado (artigos.status='publicado')
   ↓
[1] Seleção        → artigos sem distribuição para a rede (por rede, não global)
[2] Extração       → fatos, 3-5 pontos-chave, categoria (só do texto do artigo)
[3] Geração        → texto por rede + imagem licenciada quando o formato exigir ou houver criativo aprovado
[4] Quality gates  → validações automáticas (abaixo)
[5] Reserva        → INSERT social_publicacoes (estado=reservado)
[6] Publicação     → publisher da rede (API oficial)
[7] Registro       → post_id_externo, URL final, estado
[8] Métricas       → coleta D+1, D+3, D+7 e aprendizado
```

## Interface comum dos publishers `[PROJETO]`
Cada rede implementa a mesma assinatura, para o `social_service` não conhecer detalhes de rede:

```python
class Publisher(Protocol):
    rede: str
    def validar_conteudo(self, c: ConteudoSocial) -> list[str]: ...   # lista de erros
    def publicar(self, c: ConteudoSocial) -> ResultadoPublicacao: ...  # post_id, url, raw
    def buscar_recentes(self, desde: datetime) -> list[PostExterno]: ...  # reconciliação
    def coletar_metricas(self, post_id: str) -> dict: ...
```

## Máquina de estados
`reservado → enviando → publicado`
`enviando → erro_temporario → (retry com backoff) → enviando`
`enviando → erro_permanente` (conteúdo/política: não repete)
`enviando → requer_conferencia` (ambíguo: não repete, alerta)
`* → cancelado` (kill switch)

## Quality gates automáticos (substituem a aprovação humana) `[PROJETO]`
O post só segue se **todos** passarem; senão fica `bloqueado_gate` com o motivo registrado.

| Gate | Verificação |
|---|---|
| G1 Fonte | Artigo existe no Neon, arquivo `content/artigos/{slug}.md` existe no GitHub e URL responde HTTP 200 |
| G2 Imagem | Condicional por rede: LinkedIn aceita texto puro; Facebook aceita link; Instagram exige imagem pública válida, formato/dimensões e licença compatíveis |
| G3 Fidelidade | Todo número, nome e afirmação do texto gerado aparece no artigo (checagem por regex para números/nomes + checagem por LLM local, ex.: Ollama/Qwen, "este texto contém algo que não está no artigo? responda SIM/NÃO + trecho") |
| G4 Tamanho | Respeita limites da rede |
| G5 Originalidade | Similaridade (ex.: Jaccard de shingles) com os últimos N posts da mesma conta abaixo de limiar |
| G6 Proibições | Sem engagement bait, sem hashtags fora do limite, sem links encurtados suspeitos, sem palavras da lista de bloqueio |
| G7 Frequência | Respeita teto diário e intervalo mínimo da rede |
| G8 Saúde da rede | Circuit breaker fechado, token válido por pelo menos 48 h |

Limitação honesta: LLM pequeno local pode errar no G3. Por isso o G3 combina regra determinística
(números/entidades) + LLM, e na dúvida **bloqueia** (falso positivo é preferível a publicar erro).

## Retry
- Erros 5xx/429/timeout: *exponential backoff* [recuo exponencial] (1 min, 5, 30, 2 h), máx. 4 tentativas.
- 4xx de conteúdo: não repete. 401/403: circuit breaker.
- Antes de qualquer retry de um `enviando` antigo: reconciliar.

## Agendamento
Jobs separados por rede (cron do GitHub Actions ou n8n). Horários iniciais são `[HIPÓTESE]`
(ver `METRICAS-E-ANALISE.md`); a janela de publicação é um parâmetro, não um valor fixo no código.
