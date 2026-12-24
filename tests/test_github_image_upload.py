import base64
import unittest
from unittest.mock import patch

from services import github_service


class FakeResponse:
    def __init__(self, status_code, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text

    def json(self):
        return self._payload


class FakeClient:
    def __init__(self, *args, **kwargs):
        self.put_args = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def get(self, url, headers=None):
        return FakeResponse(404)

    def put(self, url, headers=None, json=None):
        self.put_args = {"url": url, "json": json}
        return FakeResponse(201)


class GithubImageUploadTests(unittest.TestCase):
    def test_uploads_binary_cover_to_public_site_path(self):
        client = FakeClient()
        with patch.object(github_service, "_headers", return_value={"Authorization": "Bearer test"}), \
             patch.object(github_service.httpx, "Client", return_value=client):
            url = github_service.publicar_imagem_capa("guia-python", b"jpeg-binary", "jpg")

        self.assertEqual(url, "https://digitaltech.digital/images/covers/guia-python.jpg")
        self.assertIn("/contents/public/images/covers/guia-python.jpg", client.put_args["url"])
        self.assertEqual(client.put_args["json"]["content"], base64.b64encode(b"jpeg-binary").decode("ascii"))
        self.assertEqual(client.put_args["json"]["branch"], github_service.GITHUB_BRANCH)

    def test_rejects_invalid_slug_before_github_request(self):
        with patch.object(github_service.httpx, "Client") as client:
            with self.assertRaisesRegex(ValueError, "Slug inválido"):
                github_service.publicar_imagem_capa("../outro-arquivo", b"bytes", "jpg")
        client.assert_not_called()


if __name__ == "__main__":
    unittest.main()
