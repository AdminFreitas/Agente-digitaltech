from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import text

from radar.models import RadarSignal, RadarUpdate


class RadarRepository:
    """Persistência do Radar sem alterar as tabelas existentes."""

    def __init__(self, db):
        self.db = db

    def salvar_sinal(self, sinal: RadarSignal) -> None:
        self.db.execute(text("""
            INSERT INTO radar_signals
              (topic, title, summary, source_type, source_name, source_url,
               external_id, observed_at, period_start, period_end, metrics, raw)
            SELECT :topic, :title, :summary, :source_type, :source_name,
                   :source_url, :external_id, :observed_at, :period_start,
                   :period_end, CAST(:metrics AS JSONB), CAST(:raw AS JSONB)
            WHERE NOT EXISTS (
                SELECT 1
                FROM radar_signals existing
                WHERE existing.source_type = :source_type
                  AND (
                    (NULLIF(:external_id, '') IS NOT NULL AND existing.external_id = :external_id)
                    OR
                    (NULLIF(:external_id, '') IS NULL AND existing.source_url = :source_url)
                  )
            )
            ON CONFLICT DO NOTHING
        """), {
            "topic": sinal.topic, "title": sinal.title, "summary": sinal.summary,
            "source_type": sinal.source_type, "source_name": sinal.source_name,
            "source_url": sinal.source_url, "external_id": sinal.external_id or None,
            "observed_at": sinal.observed_at, "period_start": sinal.period_start,
            "period_end": sinal.period_end, "metrics": json.dumps(sinal.metrics),
            "raw": json.dumps(sinal.raw),
        })

    def historico(self, topic: str, limite: int = 30) -> list[dict[str, Any]]:
        rows = self.db.execute(text("""
            SELECT topic, source_type, source_url, external_id, observed_at, metrics
            FROM radar_signals WHERE topic = :topic
            ORDER BY observed_at DESC LIMIT :limite
        """), {"topic": topic, "limite": limite}).mappings().all()
        return [dict(row) for row in rows]

    def possui_atualizacao_recente(self, topic: str, desde: datetime) -> bool:
        return bool(self.db.execute(text("""
            SELECT 1 FROM radar_updates
            WHERE topic = :topic AND created_at >= :desde
            AND status IN ('aprovado', 'rascunho') LIMIT 1
        """), {"topic": topic, "desde": desde}).first())

    def salvar_atualizacao(self, update: RadarUpdate) -> int:
        row = self.db.execute(text("""
            INSERT INTO radar_updates
              (topic, title, resumo, descricao, categoria, classificacao,
               justificativa_editorial, evidencias, fontes, data_atualizacao,
               periodo_analisado, indicadores, limitacoes, verificacao_factual,
               status)
            VALUES (:topic, :title, :resumo, :descricao, :categoria,
                    :classificacao, :justificativa_editorial,
                    CAST(:evidencias AS JSONB), CAST(:fontes AS JSONB),
                    :data_atualizacao, CAST(:periodo_analisado AS JSONB),
                    CAST(:indicadores AS JSONB), CAST(:limitacoes AS JSONB),
                    CAST(:verificacao_factual AS JSONB), :status)
            RETURNING id
        """), {
            "topic": update.topic, "title": update.title, "resumo": update.resumo,
            "descricao": update.descricao, "categoria": update.categoria,
            "classificacao": update.classificacao,
            "justificativa_editorial": update.justificativa_editorial,
            "evidencias": json.dumps(update.evidencias, ensure_ascii=False),
            "fontes": json.dumps(update.fontes, ensure_ascii=False),
            "data_atualizacao": update.data_atualizacao,
            "periodo_analisado": json.dumps(update.periodo_analisado, ensure_ascii=False),
            "indicadores": json.dumps(update.indicadores, ensure_ascii=False),
            "limitacoes": json.dumps(update.limitacoes, ensure_ascii=False),
            "verificacao_factual": json.dumps(update.verificacao_factual, ensure_ascii=False),
            "status": update.status,
        })
        return int(row.scalar_one())

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()
