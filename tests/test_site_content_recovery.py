import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from services import site_content_recovery


class FakeArticle:
    id = 163
    status = "publicado"
    slug = "artigo-recuperado"
    titulo = "Artigo recuperado do Neon"
    resumo = "Resumo editorial aprovado."
    conteudo_md = "# Artigo recuperado\n\nConteúdo completo."
    imagem_url = "https://digitaltech.digital/images/covers/artigo-recuperado.jpg"
    imagem_alt = "Capa do artigo"
    imagem_fonte = "Pexels"
    imagem_query = "technology"
    imagem_autor = "Autor"
    imagem_link = "https://www.pexels.com/"
    categoria_id = 2
    data_publicacao = datetime(2026, 12, 26, tzinfo=timezone.utc)
    tempo_leitura = 3
    meta_title = "Artigo recuperado do Neon"
    meta_description = "Descrição do artigo recuperado."


class FakeRepository:
    def __init__(self, _db):
        pass

    def buscar_por_id(self, artigo_id):
        return FakeArticle() if artigo_id == 163 else None

    def buscar_categoria_nome(self, _categoria_id):
        return "Investigação Digital"


class FakeSession:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


class SiteContentRecoveryTests(unittest.TestCase):
    def test_missing_published_article_is_recreated_from_neon_without_db_write(self):
        db = FakeSession()
        with (
            patch.object(site_content_recovery, "SessionLocal", return_value=db),
            patch.object(site_content_recovery, "ArtigoRepository", FakeRepository),
            patch.object(site_content_recovery.github_service, "DIGITALTECH_GITHUB_TOKEN", "github-token"),
            patch.object(site_content_recovery.github_service, "artigo_existe", return_value=False),
            patch("agents.publisher.publicar_no_github", return_value={
                "github_url": "https://github.com/AdminFreitas/DigitalTech/blob/main/content/artigos/artigo-recuperado.md",
                "blog_url": "https://digitaltech.digital/artigos/artigo-recuperado",
            }) as publicar,
        ):
            result = site_content_recovery.garantir_artigo_publicado_no_site(163)

        self.assertEqual(result["status"], "sincronizado")
        self.assertTrue(db.closed)
        artigo, imagem = publicar.call_args.args
        self.assertEqual(artigo["slug"], "artigo-recuperado")
        self.assertEqual(artigo["categoria"], "Investigação Digital")
        self.assertEqual(artigo["data"], "2026-12-26")
        self.assertEqual(imagem["imagem_url"], FakeArticle.imagem_url)

    def test_existing_site_article_is_not_rewritten(self):
        db = FakeSession()
        with (
            patch.object(site_content_recovery, "SessionLocal", return_value=db),
            patch.object(site_content_recovery, "ArtigoRepository", FakeRepository),
            patch.object(site_content_recovery.github_service, "DIGITALTECH_GITHUB_TOKEN", "github-token"),
            patch.object(site_content_recovery.github_service, "artigo_existe", return_value=True),
            patch("agents.publisher.publicar_no_github") as publicar,
        ):
            result = site_content_recovery.garantir_artigo_publicado_no_site(163)

        self.assertEqual(result["status"], "ja_existia")
        publicar.assert_not_called()
        self.assertTrue(db.closed)

    def test_article_without_cover_is_not_synced(self):
        class NoCoverArticle(FakeArticle):
            imagem_url = ""

        class NoCoverRepository(FakeRepository):
            def buscar_por_id(self, _artigo_id):
                return NoCoverArticle()

        db = FakeSession()
        with (
            patch.object(site_content_recovery, "SessionLocal", return_value=db),
            patch.object(site_content_recovery, "ArtigoRepository", NoCoverRepository),
            patch.object(site_content_recovery.github_service, "DIGITALTECH_GITHUB_TOKEN", "github-token"),
        ):
            with self.assertRaisesRegex(ValueError, "sem capa validada"):
                site_content_recovery.garantir_artigo_publicado_no_site(163)

        self.assertTrue(db.closed)


class FakeRows:
    def __init__(self, rows):
        self.rows = rows

    def mappings(self):
        return self

    def all(self):
        return self.rows


class FakeRecoverySession:
    def __init__(self, rows):
        self.rows = rows
        self.closed = False
        self.sql = ""

    def execute(self, statement, params=None):
        self.sql = str(statement)
        self.params = params
        return FakeRows(self.rows)

    def close(self):
        self.closed = True


class RecentSiteReconciliationTests(unittest.TestCase):
    def test_reconciles_published_articles_without_social_credentials(self):
        db = FakeRecoverySession([{"id": 166}, {"id": 165}])
        with (
            patch.object(site_content_recovery, "SessionLocal", return_value=db),
            patch.object(site_content_recovery.github_service, "DIGITALTECH_GITHUB_TOKEN", "github-token"),
            patch.object(
                site_content_recovery,
                "garantir_artigo_publicado_no_site",
                side_effect=[
                    {"artigo_id": 166, "status": "sincronizado"},
                    {"artigo_id": 165, "status": "ja_existia"},
                ],
            ) as garantir,
        ):
            result = site_content_recovery.sincronizar_artigos_publicados_recentes(
                limite=20, dias=14
            )

        self.assertEqual([item["status"] for item in result], ["sincronizado", "ja_existia"])
        self.assertEqual([call.args[0] for call in garantir.call_args_list], [166, 165])
        self.assertIn("status = 'publicado'", db.sql)
        self.assertEqual(db.params, {"dias": 14, "limite": 20})
        self.assertTrue(db.closed)

    def test_one_invalid_article_does_not_stop_other_recoveries(self):
        db = FakeRecoverySession([{"id": 166}, {"id": 165}])
        with (
            patch.object(site_content_recovery, "SessionLocal", return_value=db),
            patch.object(site_content_recovery.github_service, "DIGITALTECH_GITHUB_TOKEN", "github-token"),
            patch.object(
                site_content_recovery,
                "garantir_artigo_publicado_no_site",
                side_effect=[ValueError("capa ausente"), {"artigo_id": 165, "status": "sincronizado"}],
            ),
        ):
            result = site_content_recovery.sincronizar_artigos_publicados_recentes()

        self.assertEqual(result[0]["status"], "falha")
        self.assertEqual(result[1]["status"], "sincronizado")
        self.assertTrue(db.closed)


if __name__ == "__main__":
    unittest.main()
