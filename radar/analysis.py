from __future__ import annotations

from typing import Any

from radar.models import RadarSignal, TrendEvaluation

CLASSIFICACOES = (
    "sinal_emergente", "tendencia_identificada", "tendencia_em_crescimento",
    "tendencia_consolidada", "hipotese_em_observacao", "evidencia_insuficiente",
)


def normalizar_sinais(sinais: list[RadarSignal]) -> list[RadarSignal]:
    vistos: set[tuple[str, str]] = set()
    resultado = []
    for sinal in sinais:
        chave = (sinal.source_type, sinal.external_id or sinal.source_url)
        if chave not in vistos:
            vistos.add(chave)
            resultado.append(sinal)
    return resultado


def avaliar_tendencia(topic: str, sinais: list[RadarSignal], historico: list[dict[str, Any]], atualizacoes_recentes: bool = False) -> TrendEvaluation:
    sinais = normalizar_sinais(sinais)
    if not sinais:
        return TrendEvaluation(topic, "evidencia_insuficiente", 0.0, {}, "Nenhum sinal válido.", False, False, ["sem sinais"], False)
    limitacoes: list[str] = []
    fontes = {s.source_name for s in sinais if s.source_type != "last30days"}
    # O discovery do Last30Days fornece a lista agregada de plataformas que
    # corroboraram cada tópico. Contamos essas fontes sem atribuir uma URL
    # específica a uma plataforma quando o contrato não faz esse mapeamento.
    for sinal in sinais:
        if sinal.source_type != "last30days":
            continue
        plataformas = sinal.metrics.get("sources", []) if isinstance(sinal.metrics, dict) else []
        if isinstance(plataformas, list):
            fontes.update(
                f"last30days:{plataforma.strip().lower()}"
                for plataforma in plataformas
                if isinstance(plataforma, str) and plataforma.strip()
            )
    qualidade = min(1.0, sum(0.8 if s.source_type == "github" else 0.6 for s in sinais) / len(sinais))
    recencia = min(1.0, len(sinais) / 5.0)
    history_available = bool(historico)
    crescimento = 0.0
    if not history_available:
        limitacoes.append("sem histórico comparável; crescimento não pode ser afirmado")
    else:
        atual = _media_metric(sinais, "stars")
        anterior = _media_metric(historico, "stars")
        if anterior and atual is not None:
            crescimento = max(-1.0, min(1.0, (atual - anterior) / max(anterior, 1)))
        else:
            limitacoes.append("métrica comparável ausente")
    confiabilidade = min(1.0, len(fontes) / 3.0)
    relevancia = 1.0 if any(s.source_type == "github" for s in sinais) else 0.65
    score = round(qualidade * .25 + recencia * .15 + max(crescimento, 0) * .30 + confiabilidade * .15 + relevancia * .15, 3)
    novidade = not atualizacoes_recentes
    if not history_available:
        classificacao = "evidencia_insuficiente"
    elif crescimento >= .25:
        classificacao = "tendencia_em_crescimento"
    elif len(fontes) >= 3 and score >= .65:
        classificacao = "tendencia_consolidada"
    elif score >= .45:
        classificacao = "tendencia_identificada"
    else:
        classificacao = "hipotese_em_observacao"
    if atualizacoes_recentes:
        limitacoes.append("atualização recente já registrada")
    aprovada = history_available and novidade and score >= .55 and classificacao != "hipotese_em_observacao"
    rationale = f"{len(sinais)} sinal(is), {len(fontes)} fonte(s), score={score}, crescimento={crescimento:.3f}."
    return TrendEvaluation(topic, classificacao, score, {"qualidade": qualidade, "recencia": recencia, "crescimento": crescimento, "confiabilidade": confiabilidade, "relevancia": relevancia}, rationale, history_available, novidade, limitacoes, aprovada)


def _media_metric(items: list[Any], key: str) -> float | None:
    values = []
    for item in items:
        metrics = item.metrics if isinstance(item, RadarSignal) else item.get("metrics", {})
        value = metrics.get(key) if isinstance(metrics, dict) else None
        if isinstance(value, (int, float)):
            values.append(float(value))
    return sum(values) / len(values) if values else None
