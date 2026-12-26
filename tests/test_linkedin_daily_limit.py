import unittest

from social.linkedin.daily_limit import reservar_cota_diaria


class FakeResult:
    def __init__(self, value=0):
        self.value = value

    def scalar_one(self):
        return self.value


class FakeDB:
    def __init__(self, artigos=0, radar=0):
        self.artigos = artigos
        self.radar = radar
        self.calls = []

    def execute(self, statement, params=None):
        query = str(statement)
        self.calls.append((query, params or {}))
        if "FROM social_publicacoes sp" in query:
            return FakeResult(self.artigos)
        if "FROM radar_social_publications" in query:
            return FakeResult(self.radar)
        return FakeResult()


class LinkedInDailyLimitTests(unittest.TestCase):
    def test_permite_primeiro_artigo_com_radar_vazio(self):
        db = FakeDB()
        result = reservar_cota_diaria(db, "artigo")
        self.assertEqual(result["total_hoje"], 0)
        self.assertEqual(result["disponivel"], 2)
        self.assertIn("pg_advisory_xact_lock", db.calls[0][0])
        self.assertEqual(db.calls[1][1]["fuso"], "America/Sao_Paulo")

    def test_bloqueia_segundo_artigo_no_mesmo_dia(self):
        with self.assertRaisesRegex(RuntimeError, "já existe 1 publicação de Artigo"):
            reservar_cota_diaria(FakeDB(artigos=1), "artigo")

    def test_bloqueia_segundo_radar_no_mesmo_dia(self):
        with self.assertRaisesRegex(RuntimeError, "já existe 1 publicação de Radar Tech"):
            reservar_cota_diaria(FakeDB(radar=1), "radar")

    def test_bloqueia_terceira_publicacao_global(self):
        with self.assertRaisesRegex(RuntimeError, "Limite global diário"):
            reservar_cota_diaria(FakeDB(artigos=1, radar=1), "artigo")

    def test_rejeita_categoria_desconhecida(self):
        with self.assertRaises(ValueError):
            reservar_cota_diaria(FakeDB(), "noticia")


if __name__ == "__main__":
    unittest.main()
