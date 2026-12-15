from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class RadarSignal:
    topic: str
    title: str
    summary: str
    source_type: str
    source_name: str
    source_url: str
    observed_at: datetime
    period_start: datetime
    period_end: datetime
    metrics: dict[str, Any] = field(default_factory=dict)
    external_id: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class TrendEvaluation:
    topic: str
    classification: str
    score: float
    dimensions: dict[str, float]
    rationale: str
    history_available: bool
    novel: bool
    limitations: list[str] = field(default_factory=list)
    approved_for_editorial: bool = False


@dataclass
class RadarUpdate:
    topic: str
    title: str
    resumo: str
    descricao: str
    categoria: str
    classificacao: str
    justificativa_editorial: str
    evidencias: list[dict[str, Any]]
    fontes: list[str]
    data_atualizacao: datetime
    periodo_analisado: dict[str, str]
    indicadores: dict[str, Any]
    limitacoes: list[str]
    verificacao_factual: dict[str, Any] = field(default_factory=dict)
    status: str = "rascunho"
