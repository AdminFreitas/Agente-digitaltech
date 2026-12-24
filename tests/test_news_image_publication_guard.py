import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from repositories.noticia_repository import NoticiaRepository


class NoticiaImagePublicationGuardTests(unittest.TestCase):
    def _repository(self, row):
        db = SimpleNamespace(
            execute=Mock(return_value=SimpleNamespace(fetchone=Mock(return_value=row)))
        )
        return NoticiaRepository(db), db

    def test_rejects_publication_without_persisted_image(self):
        repository, _ = self._repository(None)
        with self.assertRaisesRegex(ValueError, "noticia_nao_encontrada"):
            repository.validar_imagem_para_publicacao(10)

    def test_rejects_non_https_image_url(self):
        repository, _ = self._repository((
            "http://digitaltech.digital/images/covers/teste.jpg",
            "Capa editorial",
            "DigitalTech",
            True,
        ))
        with self.assertRaisesRegex(ValueError, "URL HTTPS pública obrigatória"):
            repository.validar_imagem_para_publicacao(10)

    def test_rejects_image_not_linked_as_principal_in_site_table(self):
        repository, _ = self._repository((
            "https://digitaltech.digital/images/covers/teste.jpg",
            "Capa editorial",
            "DigitalTech",
            False,
        ))
        with self.assertRaisesRegex(ValueError, "noticia_imagem_nao_vinculada"):
            repository.validar_imagem_para_publicacao(10)

    def test_accepts_https_cover_with_alt_source_and_matching_principal_record(self):
        repository, _ = self._repository((
            "https://digitaltech.digital/images/covers/teste.jpg",
            "Capa editorial sobre tecnologia",
            "DigitalTech — arte editorial original",
            True,
        ))
        self.assertIsNone(repository.validar_imagem_para_publicacao(10))


if __name__ == "__main__":
    unittest.main()
