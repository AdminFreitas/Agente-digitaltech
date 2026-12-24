import unittest
from unittest.mock import patch

import requests

from radar import images


class FakeResponse:
    def __init__(self, status=200, payload=None):
        self.status_code = status
        self._payload = payload or {"results": []}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}", response=self)

    def json(self):
        return self._payload


class RadarImageFallbackPolicyTests(unittest.TestCase):
    def test_openverse_401_does_not_prevent_commons_fallback(self):
        def fake_get(url, **kwargs):
            if "api.openverse.org" in url:
                return FakeResponse(401, {"detail": "unauthorized"})
            if "commons.wikimedia.org" in url:
                return FakeResponse(200, {"query": {"pages": {
                    "1": {
                        "title": "File:Raspberry Pi 5 board.jpg",
                        "imageinfo": [{
                            "mime": "image/jpeg", "width": 1200, "height": 800,
                            "thumburl": "https://upload.wikimedia.org/raspberry-pi-5.jpg",
                            "descriptionurl": "https://commons.wikimedia.org/wiki/File:Raspberry_Pi_5_board.jpg",
                            "extmetadata": {
                                "ImageDescription": {"value": "Raspberry Pi 5 board"},
                                "LicenseShortName": {"value": "CC BY-SA 4.0"},
                                "LicenseUrl": {"value": "https://creativecommons.org/licenses/by-sa/4.0/"},
                                "Artist": {"value": "Photographer"},
                            },
                        }],
                    }
                }}})
            raise AssertionError(url)

        with patch.object(images, "OPENVERSE_CLIENT_ID", ""), patch.object(
            images, "OPENVERSE_CLIENT_SECRET", ""
        ), patch.dict("os.environ", {"PEXELS_API_KEY": ""}):
            result = images.buscar_imagem_item(
                "Raspberry Pi 5", "Raspberry Pi 5 single board computer",
                http_get=fake_get,
            )
        self.assertEqual(result["imagem_fonte"], "Wikimedia Commons")
        self.assertEqual(result["imagem_licenca"], "by-sa")

    def test_image_url_validator_rejects_html_response(self):
        class Probe:
            status_code = 200
            headers = {"Content-Type": "text/html; charset=utf-8"}
            def close(self):
                pass

        with patch("services.source_extractor._validar_url_publica"), patch.object(
            images.requests, "head", return_value=Probe()
        ):
            self.assertFalse(images._validar_url_imagem("https://images.example.test/photo.jpg"))

    def test_image_url_validator_accepts_accessible_raster_image(self):
        class Probe:
            status_code = 200
            headers = {"Content-Type": "image/jpeg"}
            def close(self):
                pass

        with patch("services.source_extractor._validar_url_publica"), patch.object(
            images.requests, "head", return_value=Probe()
        ):
            self.assertTrue(images._validar_url_imagem("https://images.example.test/photo.jpg"))

    def test_image_url_validator_rejects_redirect_to_private_http_target(self):
        class Redirect:
            status_code = 302
            headers = {"Location": "http://127.0.0.1/private"}
            def close(self):
                pass

        with patch("services.source_extractor._validar_url_publica"), patch.object(
            images.requests, "head", return_value=Redirect()
        ):
            self.assertFalse(images._validar_url_imagem("https://images.example.test/photo.jpg"))

    def test_missing_image_is_researched_with_alternate_visual_query(self):
        consultas = []

        def fake_get(url, **kwargs):
            termo = kwargs["params"]["q"]
            consultas.append(termo)
            class Response:
                def raise_for_status(self):
                    pass
                def json(self):
                    if "fotografia tecnologia" in termo:
                        return {"results": [{
                            "url": "https://img.example/phone-alpha.jpg",
                            "title": "Phone Alpha",
                            "alt": "Phone Alpha device",
                            "license": "by",
                            "width": 1200,
                            "height": 800,
                        }]}
                    if "api.openverse.org" in url:
                        return {"results": []}
                    return {"query": {"pages": {}}}
            return Response()

        result = images.buscar_imagens_radar(
            [{"nome": "Phone Alpha", "consulta": "Phone Alpha product photo"}],
            http_get=fake_get,
        )
        self.assertEqual(len(result), 1)
        self.assertTrue(any("fotografia tecnologia" in consulta for consulta in consultas))


if __name__ == "__main__":
    unittest.main()
