import unittest
from unittest.mock import patch

from social.linkedin import manual_publish


class FakeDB:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


class FakeRepository:
    def __init__(self, db, artigo):
        self.db = db
        self.artigo = artigo
        self.reserva = None
        self.publicado = None

    def buscar_artigo(self, artigo_id):
        return self.artigo if artigo_id == 42 else None

    def reservar_linkedin(self, **kwargs):
        self.reserva = kwargs
        return 81

    def marcar_publicado(self, *args):
        self.publicado = args


class LinkedInManualPublishTests(unittest.TestCase):
    def test_bloqueia_artigo_sem_imagem_antes_da_reserva(self):
        db = FakeDB()
        artigo = {
            "id": 42,
            "titulo": "Guia de segurança de aplicações",
            "slug": "guia-seguranca-aplicacoes",
            "resumo": "Resumo editorial sobre segurança de aplicações.",
            "conteudo_md": "## Introdução\n\nConteúdo do artigo.",
            "imagem_url": None,
            "imagem_alt": None,
        }
        repo = FakeRepository(db, artigo)
        with (
            patch.object(manual_publish, "SessionLocal", return_value=db),
            patch.object(manual_publish, "SocialPublicationRepository", return_value=repo),
            patch.object(manual_publish, "LINKEDIN_PERSON_URN", "urn:li:person:123"),
            patch.object(manual_publish, "registrar_evento_imagem") as audit,
        ):
            with self.assertRaisesRegex(ValueError, "Artigo sem capa"):
                manual_publish.publicar_artigo_no_linkedin(42)

        audit.assert_called_once()
        self.assertIsNone(repo.reserva)
        self.assertIsNone(repo.publicado)
        self.assertTrue(db.closed)

    def test_publica_artigo_com_imagem_e_utm_post_imagem(self):
        db = FakeDB()
        artigo = {
            "id": 42,
            "titulo": "Guia de segurança de aplicações",
            "slug": "guia-seguranca-aplicacoes",
            "resumo": "Resumo editorial sobre segurança de aplicações.",
            "conteudo_md": "Conteúdo do artigo.",
            "imagem_url": "https://digitaltech.digital/images/covers/guia-seguranca-aplicacoes.jpg",
            "imagem_alt": "Ilustração sobre segurança de aplicações",
        }
        repo = FakeRepository(db, artigo)
        resposta = {
            "post_id": "urn:li:share:123456",
            "texto": "Título e resumo com link",
            "image_urn": "urn:li:image:987",
        }

        with (
            patch.object(manual_publish, "SessionLocal", return_value=db),
            patch.object(manual_publish, "SocialPublicationRepository", return_value=repo),
            patch.object(manual_publish, "LINKEDIN_PERSON_URN", "urn:li:person:123"),
            patch.object(manual_publish, "publicar_post", return_value=resposta) as publicar,
        ):
            resultado = manual_publish.publicar_artigo_no_linkedin(42)

        self.assertTrue(resultado["ok"])
        self.assertEqual(resultado["image_urn"], "urn:li:image:987")
        self.assertEqual(repo.reserva["imagem_url"], artigo["imagem_url"])
        self.assertIn("utm_content=post_imagem", repo.reserva["url_com_utm"])
        self.assertEqual(publicar.call_args.kwargs["imagem_url"], artigo["imagem_url"])
        self.assertEqual(publicar.call_args.kwargs["audit_slug"], artigo["slug"])
        self.assertEqual(publicar.call_args.kwargs["audit_article_id"], artigo["id"])
        self.assertIsNotNone(repo.publicado)
        self.assertTrue(db.closed)

    def test_artigo_sem_slug_continua_bloqueado(self):
        db = FakeDB()
        artigo = {
            "id": 42,
            "titulo": "Guia de segurança de aplicações",
            "slug": "",
            "resumo": "Resumo editorial sobre segurança de aplicações.",
            "conteudo_md": "",
            "imagem_url": None,
            "imagem_alt": None,
        }
        repo = FakeRepository(db, artigo)
        with (
            patch.object(manual_publish, "SessionLocal", return_value=db),
            patch.object(manual_publish, "SocialPublicationRepository", return_value=repo),
            patch.object(manual_publish, "LINKEDIN_PERSON_URN", "urn:li:person:123"),
        ):
            with self.assertRaisesRegex(ValueError, "slug"):
                manual_publish.publicar_artigo_no_linkedin(42)
        self.assertIsNone(repo.reserva)
        self.assertTrue(db.closed)


if __name__ == "__main__":
    unittest.main()
