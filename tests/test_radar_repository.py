import unittest
from datetime import datetime, timezone

from radar.models import RadarSignal
from radar.repository import RadarRepository


class FakeDB:
    def __init__(self):
        self.statement = ""

    def execute(self, statement, params):
        self.statement = str(statement)
        self.params = params


class RadarRepositoryTests(unittest.TestCase):
    def test_atualizar_rascunho_altera_somente_o_id_solicitado(self):
        class Result:
            def first(self):
                return (42,)

        class UpdateDB:
            def __init__(self):
                self.statement = ""
                self.params = {}

            def execute(self, statement, params):
                self.statement = str(statement)
                self.params = params
                return Result()

        db = UpdateDB()
        repo = RadarRepository(db)
        now = datetime.now(timezone.utc)
        from radar.models import RadarUpdate
        update = RadarUpdate(
            topic="generative ai",
            title="Rascunho reprocessado",
            resumo="Resumo factual com evidências independentes.",
            descricao="Conteúdo ainda não publicado.",
            categoria="Radar Tech",
            classificacao="sinal_emergente",
            justificativa_editorial="Reprocessamento controlado.",
            evidencias=[],
            fontes=[],
            data_atualizacao=now,
            periodo_analisado={},
            indicadores={},
            limitacoes=[],
            verificacao_factual={"estado": "ok", "aprovada": True},
            status="rascunho",
        )

        result = repo.atualizar_rascunho_por_id(42, update)

        self.assertEqual(result, 42)
        self.assertEqual(db.params["id"], 42)
        self.assertIn("status IN ('rascunho', 'erro_verificacao', 'rejeitado')", db.statement)
        self.assertIn("status = :status", db.statement)
        self.assertIn("published_at = CASE", db.statement)
        self.assertIn("ELSE NULL", db.statement)
        self.assertEqual(db.params["status"], "rascunho")
        self.assertFalse(db.params["permitir_aprovado"])

    def test_busca_registros_por_ids_exatos_sem_paginacao(self):
        class Result:
            def mappings(self):
                return self

            def all(self):
                return [{"id": 2, "status": "rascunho"}, {"id": 8, "status": "erro_verificacao"}]

        class QueryDB:
            def execute(self, statement, params):
                self.statement = str(statement)
                self.params = params
                return Result()

        db = QueryDB()
        registros = RadarRepository(db).buscar_atualizacoes_por_ids([2, 4, 5, 6, 8])

        self.assertEqual([item["id"] for item in registros], [2, 8])
        self.assertIn("WHERE id IN (:id_0, :id_1, :id_2, :id_3, :id_4)", db.statement)
        self.assertEqual(db.params, {"id_0": 2, "id_1": 4, "id_2": 5, "id_3": 6, "id_4": 8})

    def test_salvar_sinal_e_idempotente_por_id_externo_ou_url(self):
        db = FakeDB()
        repo = RadarRepository(db)
        now = datetime.now(timezone.utc)
        signal = RadarSignal(
            topic="developer tools",
            title="Repo",
            summary="Resumo",
            source_type="github",
            source_name="GitHub",
            source_url="https://github.com/example/repo",
            external_id="repo-1",
            observed_at=now,
            period_start=now,
            period_end=now,
            metrics={"stars": 10},
            raw={},
        )

        repo.salvar_sinal(signal)

        self.assertIn("NOT EXISTS", db.statement)
        self.assertIn("ON CONFLICT DO NOTHING", db.statement)
        self.assertEqual(db.params["external_id"], "repo-1")

    def test_external_id_vazio_permanece_string_vazia_para_respeitar_not_null(self):
        db = FakeDB()
        repo = RadarRepository(db)
        now = datetime.now(timezone.utc)
        signal = RadarSignal(
            topic="rss topic",
            title="RSS item",
            summary="Resumo",
            source_type="rss",
            source_name="RSS",
            source_url="https://feed.example.test/item/1",
            external_id="",
            observed_at=now,
            period_start=now,
            period_end=now,
            metrics={},
            raw={},
        )

        repo.salvar_sinal(signal)

        self.assertEqual(db.params["external_id"], "")

    def test_atualizar_aprovado_exige_permissao_explicita_de_reprocessamento(self):
        class Result:
            def first(self):
                return (4,)

        class UpdateDB:
            def __init__(self):
                self.statement = ""
                self.params = {}

            def execute(self, statement, params):
                self.statement = str(statement)
                self.params = params
                return Result()

        from radar.models import RadarUpdate

        db = UpdateDB()
        repo = RadarRepository(db)
        update = RadarUpdate(
            topic="generative ai",
            title="Atualização revalidada",
            resumo="Resumo com evidências.",
            descricao="Conteúdo revalidado.",
            categoria="Radar Tech",
            classificacao="sinal_emergente",
            justificativa_editorial="Reprocessamento explícito.",
            evidencias=[],
            fontes=[],
            data_atualizacao=datetime.now(timezone.utc),
            periodo_analisado={},
            indicadores={},
            limitacoes=[],
            verificacao_factual={"estado": "ok", "aprovada": True},
            status="aprovado",
        )

        self.assertEqual(
            repo.atualizar_rascunho_por_id(4, update, permitir_aprovado=True), 4
        )
        self.assertTrue(db.params["permitir_aprovado"])
        self.assertIn("OR (:permitir_aprovado IS TRUE AND status = 'aprovado')", db.statement)
        self.assertIn("WHEN :status = 'aprovado' THEN COALESCE(published_at, NOW())", db.statement)


if __name__ == "__main__":
    unittest.main()
