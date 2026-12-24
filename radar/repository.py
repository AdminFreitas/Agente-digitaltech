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
            "source_url": sinal.source_url, "external_id": sinal.external_id or "",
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
        """Insere a primeira atualização do tópico e atualiza o mesmo registro nas coletas seguintes.

        O histórico de sinais continua em radar_signals; radar_updates representa
        a versão editorial vigente de cada tópico, evitando páginas duplicadas.
        """
        params = {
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
        }
        atualizado = self.db.execute(text("""
            UPDATE radar_updates
            SET title = :title,
                resumo = :resumo,
                descricao = :descricao,
                categoria = :categoria,
                classificacao = :classificacao,
                justificativa_editorial = :justificativa_editorial,
                evidencias = CAST(:evidencias AS JSONB),
                fontes = CAST(:fontes AS JSONB),
                data_atualizacao = :data_atualizacao,
                periodo_analisado = CAST(:periodo_analisado AS JSONB),
                indicadores = CAST(:indicadores AS JSONB),
                limitacoes = CAST(:limitacoes AS JSONB),
                verificacao_factual = CAST(:verificacao_factual AS JSONB),
                status = :status
            WHERE id = (
                SELECT id FROM radar_updates
                WHERE topic = :topic
                ORDER BY data_atualizacao DESC, id DESC
                LIMIT 1
            )
            RETURNING id
        """), params).first()
        if atualizado:
            return int(atualizado[0])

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
        """), params)
        return int(row.scalar_one())

    def atualizar_rascunho_por_id(
        self, update_id: int, update: RadarUpdate, *, permitir_aprovado: bool = False
    ) -> int:
        """Atualiza o registro; aprovados exigem permissão explícita de reprocessamento."""
        params = {
            "id": update_id,
            "topic": update.topic,
            "title": update.title,
            "resumo": update.resumo,
            "descricao": update.descricao,
            "categoria": update.categoria,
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
            "permitir_aprovado": bool(permitir_aprovado),
        }
        row = self.db.execute(text("""
            UPDATE radar_updates
            SET topic = :topic,
                title = :title,
                resumo = :resumo,
                descricao = :descricao,
                categoria = :categoria,
                classificacao = :classificacao,
                justificativa_editorial = :justificativa_editorial,
                evidencias = CAST(:evidencias AS JSONB),
                fontes = CAST(:fontes AS JSONB),
                data_atualizacao = :data_atualizacao,
                periodo_analisado = CAST(:periodo_analisado AS JSONB),
                indicadores = CAST(:indicadores AS JSONB),
                limitacoes = CAST(:limitacoes AS JSONB),
                verificacao_factual = CAST(:verificacao_factual AS JSONB),
                status = :status,
                published_at = CASE
                    WHEN :status = 'aprovado' THEN COALESCE(published_at, NOW())
                    ELSE NULL
                END
            WHERE id = :id
              AND (
                    status IN ('rascunho', 'erro_verificacao', 'rejeitado')
                    OR (:permitir_aprovado IS TRUE AND status = 'aprovado')
              )
            RETURNING id
        """), params).first()
        if not row:
            raise ValueError(f"rascunho_nao_encontrado_ou_status_alterado:{update_id}")
        return int(row[0])

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()


    def listar_sinais(
        self, *, topic: str | None = None, source_type: str | None = None,
        desde: datetime | None = None, ate: datetime | None = None,
        limite: int = 50, offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        filtros = []
        params: dict[str, Any] = {"limite": limite, "offset": offset}
        if topic:
            filtros.append("topic ILIKE :topic")
            params["topic"] = f"%{topic}%"
        if source_type:
            filtros.append("source_type = :source_type")
            params["source_type"] = source_type
        if desde:
            filtros.append("observed_at >= :desde")
            params["desde"] = desde
        if ate:
            filtros.append("observed_at < :ate")
            params["ate"] = ate
        where = " WHERE " + " AND ".join(filtros) if filtros else ""
        total = self.db.execute(
            text("SELECT COUNT(*) FROM radar_signals" + where), params
        ).scalar_one()
        rows = self.db.execute(text("""
            SELECT id, topic, title, summary, source_type, source_name, source_url,
                   external_id, observed_at, period_start, period_end, metrics, created_at
            FROM radar_signals
        """ + where + " ORDER BY observed_at DESC, id DESC LIMIT :limite OFFSET :offset"),
            params,
        ).mappings().all()
        return [dict(row) for row in rows], int(total)

    def listar_atualizacoes(
        self, *, topic: str | None = None, status: str | None = None,
        classificacao: str | None = None, desde: datetime | None = None,
        ate: datetime | None = None, limite: int = 20, offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        filtros = []
        params: dict[str, Any] = {"limite": limite, "offset": offset}
        if topic:
            filtros.append("topic ILIKE :topic")
            params["topic"] = f"%{topic}%"
        if status:
            filtros.append("status = :status")
            params["status"] = status
        if classificacao:
            filtros.append("classificacao = :classificacao")
            params["classificacao"] = classificacao
        if desde:
            filtros.append("data_atualizacao >= :desde")
            params["desde"] = desde
        if ate:
            filtros.append("data_atualizacao < :ate")
            params["ate"] = ate
        where = " WHERE " + " AND ".join(filtros) if filtros else ""
        total = self.db.execute(
            text("SELECT COUNT(*) FROM radar_updates" + where), params
        ).scalar_one()
        rows = self.db.execute(text("""
            SELECT id, topic, title, resumo, descricao, categoria, classificacao,
                   justificativa_editorial, evidencias, fontes, data_atualizacao,
                   periodo_analisado, indicadores, limitacoes, verificacao_factual,
                   status, created_at
            FROM radar_updates
        """ + where + " ORDER BY data_atualizacao DESC, id DESC LIMIT :limite OFFSET :offset"),
            params,
        ).mappings().all()
        return [dict(row) for row in rows], int(total)

    def buscar_atualizacoes_por_ids(self, ids: list[int]) -> list[dict[str, Any]]:
        """Busca diretamente os registros solicitados, sem limite/paginação por data."""
        ids_validos = list(dict.fromkeys(int(item) for item in ids if int(item) > 0))
        if not ids_validos:
            return []
        nomes = [f"id_{indice}" for indice in range(len(ids_validos))]
        placeholders = ", ".join(f":{nome}" for nome in nomes)
        params = {nome: valor for nome, valor in zip(nomes, ids_validos)}
        rows = self.db.execute(text(f"""
            SELECT id, topic, title, resumo, descricao, categoria, classificacao,
                   justificativa_editorial, evidencias, fontes, data_atualizacao,
                   periodo_analisado, indicadores, limitacoes, verificacao_factual,
                   status, created_at
            FROM radar_updates
            WHERE id IN ({placeholders})
        """), params).mappings().all()
        return [dict(row) for row in rows]

    def listar_publicacoes(
        self, *, radar_update_id: int | None = None, platform: str | None = None,
        status: str | None = None, limite: int = 20, offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        filtros = []
        params: dict[str, Any] = {"limite": limite, "offset": offset}
        if radar_update_id is not None:
            filtros.append("radar_update_id = :radar_update_id")
            params["radar_update_id"] = radar_update_id
        if platform:
            filtros.append("platform = :platform")
            params["platform"] = platform
        if status:
            filtros.append("status = :status")
            params["status"] = status
        where = " WHERE " + " AND ".join(filtros) if filtros else ""
        total = self.db.execute(
            text("SELECT COUNT(*) FROM radar_social_publications" + where), params
        ).scalar_one()
        rows = self.db.execute(text("""
            SELECT id, radar_update_id, platform, status, external_id, external_url,
                   payload, attempts, correlation_id, error_message, created_at,
                   published_at, updated_at
            FROM radar_social_publications
        """ + where + " ORDER BY created_at DESC, id DESC LIMIT :limite OFFSET :offset"),
            params,
        ).mappings().all()
        return [dict(row) for row in rows], int(total)

    def resumo(self) -> dict[str, Any]:
        sinais = self.db.execute(text("""
            SELECT COUNT(*) AS total, COUNT(DISTINCT topic) AS topicos,
                   MAX(observed_at) AS ultima_coleta
            FROM radar_signals
        """)).mappings().one()
        atualizacoes = self.db.execute(text("""
            SELECT COUNT(*) AS total,
                   COUNT(*) FILTER (WHERE status = 'aprovado') AS aprovadas,
                   COUNT(*) FILTER (WHERE status = 'rascunho') AS rascunhos,
                   COUNT(*) FILTER (WHERE status = 'rejeitado') AS rejeitadas,
                   COUNT(*) FILTER (WHERE status = 'erro_verificacao') AS erros_verificacao,
                   MAX(data_atualizacao) AS ultima_atualizacao
            FROM radar_updates
        """)).mappings().one()
        publicacoes = self.db.execute(text("""
            SELECT COUNT(*) AS total,
                   COUNT(*) FILTER (WHERE status = 'published') AS publicadas,
                   COUNT(*) FILTER (WHERE status = 'reserved') AS reservadas,
                   COUNT(*) FILTER (WHERE status = 'temporary_error') AS erros_temporarios,
                   COUNT(*) FILTER (WHERE status = 'permanent_error') AS erros_permanentes
            FROM radar_social_publications
        """)).mappings().one()
        return {
            "sinais": dict(sinais),
            "atualizacoes": dict(atualizacoes),
            "publicacoes": dict(publicacoes),
        }
