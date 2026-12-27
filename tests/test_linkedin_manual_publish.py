import unittest
from unittest.mock import patch

from social.linkedin import manual_publish


class FakeResponse:
    status_code = 404


class FakeSession:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


class FakeRepository:
    def __init__(self, _db):
        self.reservas = 0

    def buscar_artigo(self, artigo_id):
        return {
            "id": artigo_id,
            "titulo": "Artigo ainda não implantado",
            "slug": "artigo-ainda-nao-implantado",
            "resumo": "Resumo editorial.",
            "conteudo_md": "# Artigo",
            "imagem_url": "https://digitaltech.digital/images/covers/artigo.jpg",
            "imagem_alt": "Capa",
        }

    def reservar_linkedin(self, **_kwargs):
        self.reservas += 1
        return 1


class LinkedInSiteAvailabilityTests(unittest.TestCase):
    def test_linkedin_is_not_reserved_when_public_page_is_not_live(self):
        db = FakeSession()
        repo = FakeRepository(db)
        with (
            patch.object(manual_publish, "SessionLocal", return_value=db),
            patch.object(manual_publish, "SocialPublicationRepository", return_value=repo),
            patch.object(manual_publish, "LINKEDIN_PERSON_URN", "urn:li:person:123"),
            patch.object(manual_publish, "artigo_existe", return_value=True),
            patch.object(manual_publish.httpx, "get", return_value=FakeResponse()),
            patch.object(manual_publish.time, "sleep"),
        ):
            with self.assertRaisesRegex(RuntimeError, "HTTP 200"):
                manual_publish.publicar_artigo_no_linkedin(163)

        self.assertEqual(repo.reservas, 0)
        self.assertTrue(db.closed)


if __name__ == "__main__":
    unittest.main()
