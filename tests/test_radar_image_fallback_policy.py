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


if __name__ == "__main__":
    unittest.main()
