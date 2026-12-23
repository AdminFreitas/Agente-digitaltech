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
    def test_publica_artigo_sem_imagem_como_post_de_texto(self):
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
        resposta = {
            "post_id": "urn:li:share:123456",
            "texto": "Título e resumo com link",
            "image_urn": None,
        }

        with patch.object(manual_publish, "SessionLocal", return_value=db), \
             patch.object(manual_publish, "SocialPublicationRepository", return_value=repo), \
             patch.object(manual_publish, "LINKEDIN_PERSON_URN", "urn:li:person:123"), \
             patch.object(manual_publish, "publicar_post", return_value=resposta) as publicar:
            resultado = manual_publish.publicar_artigo_no_linkedin(42)

        self.assertTrue(resultado["ok"])
        self.assertEqual(resultado["post_id"], resposta["post_id"])
        self.assertIsNone(resultado["image_urn"])
        self.assertIsNone(repo.reserva["imagem_url"])
        self.assertEqual(repo.reserva["artigo_id"], 42)
        self.assertIn("utm_content=post_texto", repo.reserva["url_com_utm"])
        self.assertIsNotNone(repo.publicado)
        self.assertIsNone(publicar.call_args.kwargs["imagem_url"])
        self.assertEqual(publicar.call_args.kwargs["titulo"], artigo["titulo"])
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
        with patch.object(manual_publish, "SessionLocal", return_value=db), \
             patch.object(manual_publish, "SocialPublicationRepository", return_value=repo), \
             patch.object(manual_publish, "LINKEDIN_PERSON_URN", "urn:li:person:123"):
            with self.assertRaisesRegex(ValueError, "slug"):
                manual_publish.publicar_artigo_no_linkedin(42)
        self.assertIsNone(repo.reserva)
        self.assertTrue(db.closed)


if __name__ == "__main__":
    unittest.main()
