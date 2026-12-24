from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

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
    fontes = set()
    dominios_independentes = set()
    # Fontes diretas são contadas por domínio. Vários repositórios do mesmo
    # provedor não são confirmações independentes.
    for sinal in sinais:
        if sinal.source_type == "last30days":
            plataformas = sinal.metrics.get("sources", []) if isinstance(sinal.metrics, dict) else []
            if isinstance(plataformas, list):
                plataformas_validas = {
                    f"last30days:{plataforma.strip().lower()}"
                    for plataforma in plataformas
                    if isinstance(plataforma, str) and plataforma.strip()
                }
                fontes.update(plataformas_validas)
                dominios_independentes.update(plataformas_validas)
            continue
        host = (urlparse(sinal.source_url).hostname or "").lower()
        if host.startswith("www."):
            host = host[4:]
        if host:
            dominios_independentes.add(host)
    fontes.update(dominios_independentes)

    # radar_signals mantém uma ocorrência por entidade para deduplicação,
    # não uma série de snapshots. Portanto, o histórico atual não comprova
    # crescimento temporal; não comparar médias de projetos diferentes.
    crescimento = 0.0
    comparacoes = 0
    limitacoes.append(
        "sem histórico comparável de snapshots temporais; crescimento não calculado"
    )
    if historico:
        limitacoes.append(
            "o histórico atual contém registros deduplicados, não observações periódicas"
        )
    if len(dominios_independentes) < 2:
        limitacoes.append(
            "menos de duas fontes independentes; vários sinais do mesmo domínio não confirmam tendência"
        )
    if atualizacoes_recentes:
        limitacoes.append("atualização recente já registrada sem novas evidências")

    qualidade = min(1.0, sum(0.8 if s.source_type == "github" else 0.6 for s in sinais) / len(sinais))
    recencia = min(1.0, len(sinais) / 5.0)
    confiabilidade = min(1.0, len(fontes) / 3.0)
    relevancia = 1.0 if any(s.source_type == "github" for s in sinais) else 0.65
    score = round(qualidade * .25 + recencia * .15 + confiabilidade * .15 + relevancia * .15, 3)
    novidade = not atualizacoes_recentes

    # Sem snapshots reais, o nível máximo permitido é sinal emergente.
    if len(sinais) >= 2 and len(dominios_independentes) >= 2 and score >= .40:
        classificacao = "sinal_emergente"
    else:
        classificacao = "evidencia_insuficiente"

    aprovada = novidade and classificacao == "sinal_emergente"
    rationale = (
        f"{len(sinais)} sinal(is), {len(fontes)} fonte(s), "
        f"{len(dominios_independentes)} domínio(s) independente(s), "
        "crescimento não calculado sem snapshots temporais, "
        f"score={score}."
    )
    dimensions = {
        "qualidade": qualidade,
        "recencia": recencia,
        "crescimento": crescimento,
        "confiabilidade": confiabilidade,
        "relevancia": relevancia,
        "comparacoes_historicas": float(comparacoes),
        "dominios_independentes": float(len(dominios_independentes)),
    }
    return TrendEvaluation(topic, classificacao, score, dimensions, rationale, False, novidade, limitacoes, aprovada)


def _media_metric(items: list[Any], key: str) -> float | None:
    values = []
    for item in items:
        metrics = item.metrics if isinstance(item, RadarSignal) else item.get("metrics", {})
        value = metrics.get(key) if isinstance(metrics, dict) else None
        if isinstance(value, (int, float)):
            values.append(float(value))
    return sum(values) / len(values) if values else None
