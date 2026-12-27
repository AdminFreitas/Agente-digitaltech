import unittest
from unittest.mock import patch

from social import radar_publishers


class FakeResponse:
    status_code = 201
    headers = {"x-restli-id": "urn:li:share:radar123"}

    def json(self):
        return {}


class FakeRequests:
    def __init__(self):
        self.calls = []

    def post(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return FakeResponse()


class RadarLinkedInTextPostTests(unittest.TestCase):
    def test_radar_without_image_is_published_as_text_only(self):
        client = FakeRequests()
        update = {
            "title": "Atualização do Radar Tech",
            "resumo": "Evidências independentes confirmam a atualização.",
            "classificacao": "emergente",
            "topic": "tecnologia",
            "url": "https://digitaltech.digital/radar-tech/11",
        }

        with (
            patch("social.linkedin.config.LINKEDIN_ACCESS_TOKEN", "token-test"),
            patch("social.linkedin.config.LINKEDIN_PERSON_URN", "urn:li:person:123"),
            patch("social.linkedin.config.LINKEDIN_API_BASE_URL", "https://api.linkedin.com"),
            patch("social.linkedin.publisher._headers", return_value={"Authorization": "Bearer token-test"}),
            patch("social.linkedin.publisher._fazer_upload_imagem") as upload,
        ):
            result = radar_publishers.publicar_linkedin(update, requests_module=client)

        upload.assert_not_called()
        payload = client.calls[0][1]["json"]
        self.assertNotIn("content", payload)
        self.assertEqual(result["external_id"], "urn:li:share:radar123")
        self.assertIsNone(result["image_urn"])


if __name__ == "__main__":
    unittest.main()
