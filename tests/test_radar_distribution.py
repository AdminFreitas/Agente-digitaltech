import unittest
from unittest.mock import Mock

from social.radar_distribution import distribuir_radar
from social.radar_publishers import ResultadoPublicacaoIndeterminado


class FakeResult:
    def __init__(self, rows=None, scalar=None):
        self.rows = rows or []
        self.scalar_value = scalar

    def mappings(self):
        return self

    def all(self):
        return self.rows

    def scalar(self):
        return self.scalar_value


class FakeDB:
    def __init__(self, imagem_url="https://cdn.example.test/radar.png"):
        self.calls = []
        self.next_id = 1
        self.commits = 0
        self.imagem_url = imagem_url

    def execute(self, statement, params=None):
        query = str(statement)
        params = params or {}
        self.calls.append((query, dict(params)))
        if "SELECT ru.id" in query:
            return FakeResult(rows=[{
                "id": 7,
                "topic": "developer tools",
                "title": "Sinal tecnológico",
                "resumo": "Resumo com evidências reais.",
                "descricao": "Análise.",
                "classificacao": "tendencia_identificada",
                "evidencias": [{"tipo": "imagem_item_visual", "produto": "Acme Tool",
                                "url": None, "imagem_url": self.imagem_url}],
                "fontes": ["https://source.example.test"],
                "data_atualizacao": None,
                "indicadores": {},
                "imagem_url": self.imagem_url,
            }])
        if "INSERT INTO radar_social_publications" in query:
            value = self.next_id
            self.next_id += 1
            return FakeResult(scalar=value)
        if "RETURNING id" in query:
            return FakeResult(scalar=None)
        return FakeResult()

    def commit(self):
        self.commits += 1

    def close(self):
        pass


class RadarDistributionTests(unittest.TestCase):
    def test_url_publica_e_external_url_sao_persistidas_sem_erro_de_mapeamento(self):
        db = FakeDB()
        publishers = {
            platform: Mock(return_value={
                "external_id": platform + "-post",
                "external_url": "https://social.example.test/" + platform,
            })
            for platform in ("linkedin", "instagram", "facebook")
        }

        result = distribuir_radar(db=db, publishers=publishers)

        query = next(query for query, _ in db.calls if "SELECT ru.id" in query)
        self.assertIn("verificacao_factual", query)
        self.assertIn("imagem_item_visual", query)

        for platform in publishers:
            self.assertTrue(result[platform][0]["ok"])
            self.assertEqual(
                publishers[platform].call_args.args[0]["url"],
                "https://digitaltech.digital/radar-tech/7",
            )
        success_updates = [
            params for query, params in db.calls
            if "SET status='published'" in query
        ]
        self.assertEqual(len(success_updates), 3)
        self.assertTrue(all(params["external_url"].startswith("https://social.example.test/") for params in success_updates))

    def test_atualizacao_sem_imagem_especifica_nao_entra_na_fila_social(self):
        db = FakeDB(imagem_url="")
        publishers = {
            platform: Mock(return_value={"external_id": "id", "external_url": "https://social.example.test/post"})
            for platform in ("linkedin", "instagram", "facebook")
        }

        result = distribuir_radar(db=db, publishers=publishers)

        for publisher in publishers.values():
            publisher.assert_not_called()
        self.assertEqual(result["linkedin"], [])
        self.assertEqual(result["instagram"], [])
        self.assertEqual(result["facebook"], [])
        self.assertEqual(len(result["ignorados_sem_imagem"]), 1)
        self.assertIn("imagem_especifica_ausente", result["ignorados_sem_imagem"][0]["motivo"])

    def test_resultado_indeterminado_nao_fica_retentavel_automaticamente(self):
        db = FakeDB()
        publishers = {
            "linkedin": Mock(side_effect=ResultadoPublicacaoIndeterminado("resposta perdida")),
            "instagram": Mock(return_value={"external_id": "ig", "external_url": "https://social.example.test/ig"}),
            "facebook": Mock(return_value={"external_id": "fb", "external_url": "https://social.example.test/fb"}),
        }

        result = distribuir_radar(db=db, publishers=publishers)

        self.assertFalse(result["linkedin"][0]["ok"])
        self.assertTrue(any("SET status=:status" in query and params.get("status") == "permanent_error" for query, params in db.calls))

    def test_distribuicao_controlada_publica_apenas_plataforma_e_atualizacao_solicitadas(self):
        db = FakeDB()
        publishers = {
            platform: Mock(return_value={
                "external_id": platform + "-post",
                "external_url": "https://social.example.test/" + platform,
            })
            for platform in ("linkedin", "instagram", "facebook")
        }

        result = distribuir_radar(
            db=db,
            publishers=publishers,
            platforms=("linkedin",),
            radar_update_id=7,
        )

        publishers["linkedin"].assert_called_once()
        publishers["instagram"].assert_not_called()
        publishers["facebook"].assert_not_called()
        self.assertTrue(result["linkedin"][0]["ok"])
        self.assertEqual(result["instagram"], [])
        self.assertEqual(result["facebook"], [])
        select_params = next(params for query, params in db.calls if "SELECT ru.id" in query)
        self.assertEqual(select_params["radar_update_id"], 7)

    def test_canais_meta_sem_credenciais_sao_ignorados_sem_reserva(self):
        db = FakeDB()
        publishers = {
            "linkedin": Mock(return_value={"external_id": "li", "external_url": "https://social.test/li"}),
            "instagram": Mock(),
            "facebook": Mock(),
        }
        from unittest.mock import patch

        with patch("social.radar_distribution._configuracao_plataforma", side_effect=lambda platform: (
            {"ok": True, "erros": []} if platform == "linkedin"
            else {"ok": False, "erros": [platform + "_ACCESS_TOKEN ausente"]}
        )):
            # Publishers injetados são ignorados na validação real; para testar
            # a configuração de produção, removemos a injeção e substituímos
            # os pontos de entrada usados pelo módulo.
            with patch("social.radar_distribution.publicar_linkedin", publishers["linkedin"]), \\
                 patch("social.radar_distribution.publicar_instagram", publishers["instagram"]), \\
                 patch("social.radar_distribution.publicar_facebook", publishers["facebook"]):
                result = distribuir_radar(db=db)

        self.assertTrue(result["linkedin"][0]["ok"])
        self.assertEqual(len(result["ignorados_sem_configuracao"]), 2)
        self.assertEqual({item["plataforma"] for item in result["ignorados_sem_configuracao"]}, {"instagram", "facebook"})
        self.assertEqual(len([1 for query, _ in db.calls if "INSERT INTO radar_social_publications" in query]), 1)
        publishers["instagram"].assert_not_called()
        publishers["facebook"].assert_not_called()

    def test_distribuicao_rejeita_plataforma_desconhecida(self):
        with self.assertRaises(ValueError):
            distribuir_radar(db=FakeDB(), platforms=("rede-inexistente",))


if __name__ == "__main__":
    unittest.main()
