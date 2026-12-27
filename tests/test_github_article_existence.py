import unittest
from unittest.mock import patch

from services import github_service


class FakeResponse:
    def __init__(self, status_code):
        self.status_code = status_code


class FakeClient:
    def __init__(self, response):
        self.response = response

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def get(self, *_args, **_kwargs):
        return self.response


class GitHubArticleExistenceTests(unittest.TestCase):
    def test_not_found_means_article_file_is_absent(self):
        with (
            patch.object(github_service, "DIGITALTECH_GITHUB_TOKEN", "token-test"),
            patch.object(github_service.httpx, "Client", return_value=FakeClient(FakeResponse(404))),
        ):
            self.assertFalse(github_service.artigo_existe("artigo-ausente"))

    def test_server_or_permission_error_is_not_mistaken_for_missing_article(self):
        with (
            patch.object(github_service, "DIGITALTECH_GITHUB_TOKEN", "token-test"),
            patch.object(github_service.httpx, "Client", return_value=FakeClient(FakeResponse(403))),
        ):
            with self.assertRaisesRegex(RuntimeError, "HTTP 403"):
                github_service.artigo_existe("artigo-sem-permissao")

    def test_existing_article_file_is_confirmed(self):
        with (
            patch.object(github_service, "DIGITALTECH_GITHUB_TOKEN", "token-test"),
            patch.object(github_service.httpx, "Client", return_value=FakeClient(FakeResponse(200))),
        ):
            self.assertTrue(github_service.artigo_existe("artigo-existente"))


if __name__ == "__main__":
    unittest.main()
