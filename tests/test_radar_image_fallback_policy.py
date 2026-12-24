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
    def setUp(self):
        images._OPENVERSE_COOLDOWN_UNTIL = 0.0
        images._OPENVERSE_COOLDOWN_REASON = ""
        images._OPENVERSE_TOKEN = None
        images._OPENVERSE_TOKEN_EXPIRES_AT = 0.0
        images._OPENVERSE_OAUTH_COOLDOWN_UNTIL = 0.0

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
                            "title": "Phone Alpha smartphone",
                            "alt": "Phone Alpha smartphone device",
                            "license": "by", "foreign_landing_url": "https://source.example/image",
                            "license_url": "https://creativecommons.org/licenses/by/4.0/",
                            "width": 1200,
                            "height": 800,
                        }]}
                    if "api.openverse.org" in url:
                        return {"results": []}
                    return {"query": {"pages": {}}}
            return Response()

        result = images.buscar_imagens_radar(
            [{"nome": "Phone Alpha", "consulta": "Phone Alpha smartphone product photo"}],
            http_get=fake_get,
        )
        self.assertEqual(len(result), 1)
        self.assertTrue(any("fotografia tecnologia" in consulta for consulta in consultas))

    def test_openverse_falls_back_to_anonymous_after_invalid_oauth_token(self):
        class TokenResponse:
            def __init__(self, token):
                self.token = token
            def raise_for_status(self):
                pass
            def json(self):
                return {"access_token": self.token, "expires_in": 36000}

        tokens = [TokenResponse("token-1"), TokenResponse("token-2")]
        headers_seen = []

        def fake_get(url, **kwargs):
            headers_seen.append(kwargs["headers"].get("Authorization"))
            if len(headers_seen) == 1:
                return FakeResponse(401, {"detail": "invalid token"})
            return FakeResponse(200, {"results": [{
                "url": "https://images.example/phone-alpha.jpg",
                "title": "Phone Alpha smartphone device",
                "alt": "Phone Alpha smartphone device",
                "license": "by", "foreign_landing_url": "https://source.example/image",
                "width": 1200,
                "height": 800,
                "creator": "Photographer",
                "foreign_landing_url": "https://source.example/photo",
                "license_url": "https://creativecommons.org/licenses/by/4.0/",
            }]})

        with patch.object(images, "OPENVERSE_CLIENT_ID", "client-id"), patch.object(
            images, "OPENVERSE_CLIENT_SECRET", "client-secret"
        ), patch.object(images, "_OPENVERSE_TOKEN", None), patch.object(
            images, "_OPENVERSE_TOKEN_EXPIRES_AT", 0.0
        ), patch.object(images.requests, "post", side_effect=tokens):
            result = images.buscar_imagem_item(
                "Phone Alpha", "Phone Alpha smartphone product image", http_get=fake_get,
                validar_url=False,
            )

        self.assertEqual(headers_seen, ["Bearer token-1", None])
        self.assertEqual(result["imagem_fonte"], "Openverse")


    def test_bearer_401_disables_oauth_for_subsequent_queries(self):
        images._OPENVERSE_TOKEN = "expired-token"
        images._OPENVERSE_TOKEN_EXPIRES_AT = images.time.time() + 3600
        chamadas = []

        def fake_get(url, **kwargs):
            headers = kwargs.get("headers", {})
            chamadas.append(headers)
            if headers.get("Authorization"):
                return FakeResponse(401, {"detail": "invalid token"})
            return FakeResponse(200, {"results": []})

        with patch.object(images, "OPENVERSE_CLIENT_ID", "client"), patch.object(
            images, "OPENVERSE_CLIENT_SECRET", "secret"
        ):
            primeiro = images._consultar_openverse("tema técnico", fake_get)
            segundo = images._consultar_openverse("outro tema técnico", fake_get)

        self.assertEqual(primeiro["results"], [])
        self.assertEqual(segundo["results"], [])
        self.assertEqual(sum(bool(h.get("Authorization")) for h in chamadas), 1)
        self.assertGreater(images._OPENVERSE_OAUTH_COOLDOWN_UNTIL, 0)


    def test_openverse_retry_after_parses_units(self):
        self.assertEqual(images._segundos_retry_http("2.5s", 1), 3)
        self.assertEqual(images._segundos_retry_http("1m", 1), 60)
        self.assertEqual(images._segundos_retry_http("500ms", 1), 1)


    def test_openverse_message_only_401_is_classified_and_cooled_down(self):
        images._OPENVERSE_COOLDOWN_UNTIL = 0.0
        images._OPENVERSE_COOLDOWN_REASON = ""
        with patch.object(images, "_openverse_headers", return_value={"Accept": "application/json"}):
            with self.assertRaisesRegex(RuntimeError, "401 Unauthorized"):
                images._consultar_openverse(
                    "tema técnico",
                    lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("401 Unauthorized")),
                )
        self.assertEqual(images._OPENVERSE_COOLDOWN_REASON, "http_401_anônimo")
        self.assertGreater(images._OPENVERSE_COOLDOWN_UNTIL, 0)


if __name__ == "__main__":
    unittest.main()
