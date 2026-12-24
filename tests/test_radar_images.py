import unittest
from unittest.mock import patch

import radar.images as images

from radar.images import (
    RadarImageError, _consultar_openverse, _corresponde_ao_item, _tokens,
    buscar_imagem_item, buscar_imagens_radar,
)


class RadarImagesTests(unittest.TestCase):
    def setUp(self):
        images._OPENVERSE_COOLDOWN_UNTIL = 0.0
        images._OPENVERSE_COOLDOWN_REASON = ""

    def test_accepts_only_image_metadata_matching_the_exact_product(self):
        def fake_get(url, **kwargs):
            class Response:
                def raise_for_status(self):
                    pass
                def json(self):
                    return {"results": [
                        {"url": "https://img.example/generic.jpg", "title": "Modern smartphone", "license": "by"},
                        {"url": "https://img.example/phone.jpg", "title": "Samsung Galaxy S26 Ultra front view",
                         "alt": "Samsung Galaxy S26 Ultra smartphone", "license": "by", "width": 1200, "height": 800, "creator": "Photographer", "license_url": "https://creativecommons.org/licenses/by/4.0/"},
                    ]}
            return Response()

        result = buscar_imagem_item("Samsung Galaxy S26 Ultra", "Samsung Galaxy S26 Ultra smartphone product photo", fake_get)
        self.assertEqual(result["produto"], "Samsung Galaxy S26 Ultra")
        self.assertEqual(result["nome"], "Samsung Galaxy S26 Ultra")
        self.assertEqual(result["consulta"], "Samsung Galaxy S26 Ultra smartphone product photo")
        self.assertEqual(result["imagem_url"], "https://img.example/phone.jpg")
        self.assertEqual(result["imagem_largura"], "1200")
        self.assertEqual(result["imagem_altura"], "800")

    def test_rejects_generic_image_when_exact_model_is_not_identified(self):
        def fake_get(url, **kwargs):
            class Response:
                def raise_for_status(self):
                    pass
                def json(self):
                    return {"results": [{"url": "https://img.example/generic.jpg", "title": "Modern smartphone"}]}
            return Response()

        with self.assertRaises(RadarImageError):
            buscar_imagem_item("Samsung Galaxy S26 Ultra", "smartphone", fake_get)

    def test_requires_one_image_for_each_distinct_visual_item(self):
        calls = []
        def fake_get(url, **kwargs):
            query = kwargs["params"]["q"]
            calls.append(query)
            name = query.split(" product photo")[0]
            class Response:
                def raise_for_status(self):
                    pass
                def json(self):
                    return {"results": [{
                        "url": "https://img.example/" + str(len(calls)) + ".jpg",
                        "title": name,
                        "alt": name, "license": "by", "width": 1200, "height": 800,
                    }]}
            return Response()

        items = [
            {"nome": "Phone Alpha", "consulta": "Phone Alpha smartphone product photo"},
            {"nome": "Phone Beta", "consulta": "Phone Beta smartphone product photo"},
            {"nome": "Phone Gamma", "consulta": "Phone Gamma smartphone product photo"},
            {"nome": "Phone Delta", "consulta": "Phone Delta smartphone product photo"},
        ]
        images = buscar_imagens_radar(items, http_get=fake_get)
        self.assertEqual(len(images), 4)
        self.assertEqual(len(calls), 4)

    def test_rejects_noncommercial_license(self):
        def fake_get(url, **kwargs):
            class Response:
                def raise_for_status(self):
                    pass
                def json(self):
                    return {"results": [{
                        "url": "https://img.example/noncommercial.jpg",
                        "title": "Samsung Galaxy S26 Ultra",
                        "license": "by-nc",
                    }]}
            return Response()

        with self.assertRaises(RadarImageError):
            buscar_imagem_item("Samsung Galaxy S26 Ultra", "Samsung Galaxy S26 Ultra", fake_get)

    def test_rejects_duplicate_visual_items(self):
        items = [{"nome": "Phone Alpha"}, {"nome": "Phone Alpha"}]
        with self.assertRaises(RadarImageError):
            buscar_imagens_radar(items, http_get=lambda *args, **kwargs: None)

    def test_accepts_brand_omission_when_exact_model_identifier_is_present(self):
        def fake_get(url, **kwargs):
            class Response:
                def raise_for_status(self):
                    pass
                def json(self):
                    return {"results": [{
                        "url": "https://img.example/galaxy.jpg",
                        "title": "Galaxy S26 Ultra front view",
                        "alt": "Galaxy S26 Ultra smartphone",
                        "license": "by", "width": 1200, "height": 800,
                    }]}
            return Response()

        result = buscar_imagem_item(
            "Samsung Galaxy S26 Ultra",
            "Samsung Galaxy S26 Ultra smartphone official product photo",
            fake_get,
        )
        self.assertEqual(result["produto"], "Samsung Galaxy S26 Ultra")

    def test_rejects_a_different_numeric_model_identifier(self):
        def fake_get(url, **kwargs):
            class Response:
                def raise_for_status(self):
                    pass
                def json(self):
                    return {"results": [{
                        "url": "https://img.example/wrong-model.jpg",
                        "title": "Galaxy S25 Ultra",
                        "license": "by", "width": 1200, "height": 800,
                    }]}
            return Response()

        with self.assertRaises(RadarImageError):
            buscar_imagem_item("Samsung Galaxy S26 Ultra", "Galaxy S26 Ultra", fake_get)

    def test_normalizes_accents_and_keeps_single_digit_model_identifiers(self):
        def fake_get(url, **kwargs):
            class Response:
                def raise_for_status(self):
                    pass
                def json(self):
                    return {"results": [{
                        "url": "https://img.example/robot.jpg",
                        "title": "Robo Atlas 2",
                        "license": "by", "width": 1200, "height": 800,
                    }]}
            return Response()

        result = buscar_imagem_item("Robô Atlas 2", "Robô Atlas 2 imagem", fake_get)
        self.assertEqual(result["produto"], "Robô Atlas 2")

    def test_retries_search_with_product_name_when_custom_query_has_no_match(self):
        queries = []

        def fake_get(url, **kwargs):
            query = kwargs["params"]["q"]
            queries.append(query)

            class Response:
                def raise_for_status(self):
                    pass
                def json(self):
                    if "official photo" in query:
                        return {"results": [{
                            "url": "https://img.example/generic.jpg",
                            "title": "Technology product",
                            "license": "by", "width": 1200, "height": 800,
                        }]}
                    return {"results": [{
                        "url": "https://img.example/device.jpg",
                        "title": "Device X100",
                        "license": "by", "width": 1200, "height": 800,
                    }]}
            return Response()

        result = buscar_imagem_item(
            "Device X100",
            "Device X100 official photo",
            fake_get,
        )
        self.assertEqual(result["imagem_url"], "https://img.example/device.jpg")
        self.assertEqual(len(queries), 2)

    def test_falls_back_to_wikimedia_commons_when_openverse_returns_401(self):
        chamadas = []

        def fake_get(url, **kwargs):
            chamadas.append((url, kwargs))

            class Response:
                def raise_for_status(self):
                    if "api.openverse.org" in url:
                        raise RuntimeError("401 Unauthorized")

                def json(self):
                    return {
                        "query": {
                            "pages": {
                                "123": {
                                    "title": "File:Raspberry Pi 5 single board computer.jpg",
                                    "imageinfo": [{
                                        "thumburl": "https://thumb.wikimedia.org/example.jpg",
                                        "mime": "image/jpeg",
                                        "width": 1200,
                                        "height": 800,
                                        "descriptionurl": "https://commons.wikimedia.org/wiki/File:Raspberry_Pi5.jpg",
                                        "extmetadata": {
                                            "ImageDescription": {"value": "Raspberry Pi 5 single board computer development kit"},
                                            "LicenseShortName": {"value": "CC BY-SA 4.0"},
                                            "LicenseUrl": {"value": "https://creativecommons.org/licenses/by-sa/4.0/"},
                                            "Artist": {"value": "<a>Contributor</a>"},
                                        },
                                    }],
                                }
                            }
                        }
                    }
            return Response()

        result = buscar_imagem_item("Raspberry Pi 5", "Raspberry Pi 5 single board computer", fake_get, validar_url=False)
        self.assertEqual(result["imagem_fonte"], "Wikimedia Commons")
        parametros_commons = next(
            kwargs["params"] for url, kwargs in chamadas if "commons.wikimedia.org" in url
        )
        self.assertIn("size", parametros_commons["iiprop"])
        self.assertIn("mime", parametros_commons["iiprop"])
        self.assertEqual(result["imagem_licenca"], "by-sa")
        self.assertEqual(result["imagem_url"], "https://thumb.wikimedia.org/example.jpg")
        self.assertIn("commons.wikimedia.org/wiki/File", result["imagem_credito_url"])
        consulta_commons = [
            kwargs for url, kwargs in chamadas if "commons.wikimedia.org" in url
        ][0]["params"]["gsrsearch"]
        self.assertNotIn("filetype:bitmap", consulta_commons)

    def test_image_search_uses_identifiable_user_agent_and_commons_maxlag(self):
        chamadas = []

        def fake_get(url, **kwargs):
            chamadas.append((url, kwargs))

            class Response:
                def raise_for_status(self):
                    return None

                def json(self):
                    if "api.openverse.org" in url:
                        return {"results": []}
                    return {"query": {"pages": {}}}

            return Response()

        with self.assertRaises(RadarImageError):
            buscar_imagem_item("Project Alpha", "Project Alpha logo", fake_get)

        self.assertEqual(len(chamadas), 7)
        for _, kwargs in chamadas:
            self.assertIn(
                "digitaltech.digital/contato",
                kwargs["headers"]["User-Agent"],
            )
        chamadas_commons = [
            kwargs for url, kwargs in chamadas if "commons.wikimedia.org" in url
        ]
        self.assertTrue(chamadas_commons)
        self.assertTrue(all(kwargs["params"]["maxlag"] == 5 for kwargs in chamadas_commons))

    def test_wikimedia_fallback_rejects_noncommercial_license(self):
        def fake_get(url, **kwargs):
            class Response:
                def raise_for_status(self):
                    if "api.openverse.org" in url:
                        raise RuntimeError("401 Unauthorized")

                def json(self):
                    return {
                        "query": {
                            "pages": {
                                "123": {
                                    "title": "File:Raspberry Pi5 8GB.jpg",
                                    "imageinfo": [{
                                        "url": "https://commons.wikimedia.org/example.jpg",
                                        "extmetadata": {
                                            "ImageDescription": {"value": "Raspberry Pi5 8GB"},
                                            "LicenseShortName": {"value": "CC BY-NC-SA 4.0"},
                                        },
                                    }],
                                }
                            }
                        }
                    }
            return Response()

        with self.assertRaises(RadarImageError):
            buscar_imagem_item("Raspberry Pi 5", "Raspberry Pi 5", fake_get)

    def test_rejects_physical_stylus_photo_for_graphic_design_software(self):
        tokens = _tokens("Stylus")
        descricao_foto = _tokens(
            "Close-up of a Samsung smartphone and stylus highlighting rear cameras"
        )
        corresponde, _ = _corresponde_ao_item(
            tokens, descricao_foto,
            "Stylus graphic design software interface screenshot",
        )
        self.assertFalse(corresponde)

    def test_accepts_screenshot_matching_software_visual_context(self):
        tokens = _tokens("Stylus")
        descricao = _tokens("Stylus graphic design software interface screenshot")
        corresponde, _ = _corresponde_ao_item(
            tokens, descricao,
            "Stylus graphic design software interface screenshot",
        )
        self.assertTrue(corresponde)

    def test_rejects_physical_stylus_photo_for_software_logo_query(self):
        tokens = _tokens("Stylus")
        descricao_foto = _tokens("Samsung smartphone and stylus close-up")
        corresponde, _ = _corresponde_ao_item(
            tokens, descricao_foto, "Stylus software logo"
        )
        self.assertFalse(corresponde)

    def test_openverse_401_enters_cooldown_and_skips_repeated_requests(self):
        class UnauthorizedResponse:
            status_code = 401
            headers = {}
            def raise_for_status(self):
                error = images.requests.HTTPError("401 Unauthorized")
                error.response = self
                raise error
            def json(self):
                return {}

        chamadas = []
        def fake_get(url, **kwargs):
            chamadas.append(url)
            return UnauthorizedResponse()

        with patch.object(images, "OPENVERSE_CLIENT_ID", ""), patch.object(
            images, "OPENVERSE_CLIENT_SECRET", ""
        ), patch.object(images, "_OPENVERSE_COOLDOWN_UNTIL", 0.0), patch.object(
            images, "_OPENVERSE_COOLDOWN_REASON", ""
        ), patch.object(images.time, "monotonic", side_effect=[100, 100, 101]):
            with self.assertRaisesRegex(images.requests.HTTPError, "401"):
                _consultar_openverse("Stylus software logo", fake_get)
            self.assertEqual(images._OPENVERSE_COOLDOWN_UNTIL, 3700)
            with self.assertRaisesRegex(RuntimeError, "openverse_em_cooldown"):
                _consultar_openverse("GlowGuide AI app interface", fake_get)

        self.assertEqual(len(chamadas), 1)

    def test_commons_logo_direct_lookup_finds_svg_thumbnail(self):
        chamadas = []

        class Response:
            def __init__(self, payload):
                self.payload = payload
            def raise_for_status(self):
                return None
            def json(self):
                return self.payload

        def fake_get(url, **kwargs):
            params = kwargs.get("params", {})
            chamadas.append((url, kwargs))
            if "openverse" in url:
                return Response({"results": []})
            if params.get("titles") == "File:NestJS.svg":
                return Response({"query": {"pages": {"123": {
                    "title": "File:NestJS.svg",
                    "imageinfo": [{
                        "mime": "image/svg+xml",
                        "width": 1280,
                        "height": 1236,
                        "thumburl": "https://upload.wikimedia.org/wikipedia/commons/thumb/n/NestJS.svg/1200px-NestJS.svg.png",
                        "descriptionurl": "https://commons.wikimedia.org/wiki/File:NestJS.svg",
                        "extmetadata": {
                            "LicenseShortName": {"value": "Public domain"},
                            "LicenseUrl": {"value": "https://creativecommons.org/publicdomain/mark/1.0/"},
                            "Artist": {"value": "NestJS"},
                            "ImageDescription": {"value": "English: NestJS logo"},
                        },
                    }],
                }}}})
            return Response({"query": {"pages": {}}})

        resultado = buscar_imagem_item(
            "NestJS", "NestJS framework logo", fake_get, validar_url=False
        )
        self.assertEqual(resultado["imagem_fonte"], "Wikimedia Commons")
        self.assertEqual(resultado["imagem_licenca"], "pdm")
        self.assertTrue(any(
            kwargs.get("params", {}).get("titles") == "File:NestJS.svg"
            for _, kwargs in chamadas
        ))

    def test_rejects_stylus_product_photo_without_hardware_context(self):
        corresponde, _ = _corresponde_ao_item(
            _tokens("Stylus"),
            _tokens("Samsung smartphone and stylus close-up"),
            "Stylus product photo",
        )
        self.assertFalse(corresponde)


if __name__ == "__main__":
    unittest.main()
