"""Homologação controlada de persistência do Radar e consulta consumida pelo site.

Executa somente quando RADAR_HOMOLOGACAO=1 e DATABASE_URL aponta para security-hardening-dev.
Todos os sinais e atualizações criados pelo teste são removidos no finally.
Não chama LLM, APIs sociais ou publicadores.
"""
from __future__ import annotations

import os
import unittest
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import text

from config.database import SessionLocal
from radar.models import RadarSignal, RadarUpdate
from radar.repository import RadarRepository


@unittest.skipUnless(
    os.getenv("DATABASE_URL") and os.getenv("RADAR_HOMOLOGACAO") == "1",
    "Requer DATABASE_URL de security-hardening-dev e RADAR_HOMOLOGACAO=1",
)
class RadarNeonIntegrationTests(unittest.TestCase):
    def test_sinal_persiste_e_atualizacao_aprovada_e_lida_pela_consulta_do_site(self):
        if SessionLocal is None:
            self.fail("SessionLocal não foi configurada para o Neon de desenvolvimento")

        identificador = uuid4().hex
        topic = f"homologacao-radar-{identificador}"
        external_id = f"homologacao-radar-sinal-{identificador}"
        agora = datetime.now(timezone.utc)
        update_id = None

        evidencia = {
            "url": "https://example.org/homologacao-radar",
            "titulo": "Fonte de homologação do Radar",
            "fonte": "Fonte de teste",
            "tipo": "fonte_secundaria",
            "fonte_extraida": True,
            "conteudo_fonte": "Evidência técnica sintética utilizada exclusivamente para validar a persistência e a leitura SQL no Neon de desenvolvimento.",
            "source_role": "independent",
        }
        imagem = {
            "tipo": "imagem_item_visual",
            "produto": "Imagem sintética de homologação",
            "imagem_url": "https://example.org/homologacao-radar.png",
            "imagem_alt": "Imagem sintética usada para validar a consulta do Radar Tech",
        }

        try:
            with SessionLocal() as db:
                repo = RadarRepository(db)
                sinal = RadarSignal(
                    topic=topic,
                    title="Sinal sintético de homologação",
                    summary="Sinal temporário para testar coleta e histórico.",
                    source_type="rss",
                    source_name="Fonte de homologação",
                    source_url=evidencia["url"],
                    external_id=external_id,
                    observed_at=agora,
                    period_start=agora - timedelta(hours=1),
                    period_end=agora,
                    metrics={"homologacao": True},
                    raw={"temporary": True, "test_id": identificador},
                )
                repo.salvar_sinal(sinal)
                repo.commit()

                historico = repo.historico(topic)
                self.assertEqual(len(historico), 1)
                self.assertEqual(historico[0]["source_url"], evidencia["url"])

                update = RadarUpdate(
                    topic=topic,
                    title="Atualização temporária do Radar Tech",
                    resumo="Resumo sintético para validar a consulta pública do Radar.",
                    descricao="Registro exclusivamente temporário, sem publicação externa.",
                    categoria="Homologação",
                    classificacao="tendencia_identificada",
                    justificativa_editorial="Fixture de integração, não é conteúdo editorial.",
                    evidencias=[evidencia, imagem],
                    fontes=[evidencia["url"]],
                    data_atualizacao=agora,
                    periodo_analisado={
                        "inicio": (agora - timedelta(hours=1)).isoformat(),
                        "fim": agora.isoformat(),
                    },
                    indicadores={"homologacao": True},
                    limitacoes=["registro_sintetico_de_teste"],
                    verificacao_factual={"estado": "ok", "aprovada": True},
                    status="aprovado",
                )
                update_id = repo.salvar_atualizacao(update)
                repo.commit()

                # Consulta equivalente à listagem em DigitalTech/src/lib/radar.ts.
                rows = db.execute(text("""
                    SELECT
                        r.id::text AS id,
                        r.title,
                        r.resumo,
                        r.categoria,
                        r.classificacao,
                        r.data_atualizacao,
                        COALESCE((
                            SELECT e->>'imagem_url'
                            FROM jsonb_array_elements(COALESCE(r.evidencias, '[]'::jsonb)) AS visual(e)
                            WHERE e->>'tipo' = 'imagem_item_visual'
                              AND NULLIF(e->>'imagem_url', '') IS NOT NULL
                            ORDER BY e->>'produto'
                            LIMIT 1
                        ), '') AS imagem_url,
                        COALESCE((
                            SELECT e->>'imagem_alt'
                            FROM jsonb_array_elements(COALESCE(r.evidencias, '[]'::jsonb)) AS visual(e)
                            WHERE e->>'tipo' = 'imagem_item_visual'
                              AND NULLIF(e->>'imagem_url', '') IS NOT NULL
                            ORDER BY e->>'produto'
                            LIMIT 1
                        ), r.title) AS imagem_alt
                    FROM radar_updates r
                    WHERE r.status = 'aprovado' AND r.topic = :topic
                    ORDER BY r.data_atualizacao DESC, r.id DESC
                    LIMIT 1
                """), {"topic": topic}).mappings().all()

                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["id"], str(update_id))
                self.assertEqual(rows[0]["title"], update.title)
                self.assertEqual(rows[0]["imagem_url"], imagem["imagem_url"])
                self.assertEqual(rows[0]["imagem_alt"], imagem["imagem_alt"])

                publicacoes = db.execute(
                    text("SELECT COUNT(*) FROM radar_social_publications WHERE radar_update_id = :id"),
                    {"id": update_id},
                ).scalar_one()
                self.assertEqual(publicacoes, 0, "O teste não pode disparar publicação social.")
        finally:
            with SessionLocal() as db:
                if update_id is not None:
                    db.execute(
                        text("DELETE FROM radar_social_publications WHERE radar_update_id = :id"),
                        {"id": update_id},
                    )
                    db.execute(
                        text("DELETE FROM radar_updates WHERE id = :id AND topic = :topic"),
                        {"id": update_id, "topic": topic},
                    )
                db.execute(
                    text("DELETE FROM radar_signals WHERE topic = :topic AND external_id = :external_id"),
                    {"topic": topic, "external_id": external_id},
                )
                db.commit()


if __name__ == "__main__":
    unittest.main()
