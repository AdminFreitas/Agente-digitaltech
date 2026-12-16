import unittest
from unittest.mock import patch

import requests

from radar.images import RadarImageError, buscar_imagem_item, buscar_imagens_radar


class FakeResponse:
    def __init__(self, payload=None, status_code=200, json_error=None, headers=None):
        self.payload = payload if payload is not None else {"results": []}
        self.status_code = status_code
        self.json_error = json_error
        self.headers = headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError("HTTP error", response=self)

    def json(self):
        if self.json_error:
            raise self.json_error
        return self.payload


class RadarImagesTests(unittest.TestCase):
    def test_accepts_only_image_metadata_matching_the_exact_product(self):
        def fake_get(url, **kwargs):
            return FakeResponse({"results": [
                {"url": "https://img.example/generic.jpg", "title": "Modern smartphone", "license": "by"},
                {"url": "https://img.example/phone.jpg", "title": "Samsung Galaxy S26 Ultra front view",
                 "alt": "Samsung Galaxy S26 Ultra smartphone", "license": "by", "creator": "Photographer",
                 "license_url": "https://creativecommons.org/licenses/by/4.0/"},
            ]})

        result = buscar_imagem_item("Samsung Galaxy S26 Ultra", "Samsung Galaxy S26 Ultra product photo", fake_get)
        self.assertEqual(result["produto"], "Samsung Galaxy S26 Ultra")
        self.assertEqual(result["imagem_url"], "https://img.example/phone.jpg")

    def test_rejects_generic_image_when_exact_model_is_not_identified(self):
        def fake_get(url, **kwargs):
            return FakeResponse({"results": [{
                "url": "https://img.example/generic.jpg", "title": "Modern smartphone"
            }]})

        with self.assertRaises(RadarImageError):
            buscar_imagem_item("Samsung Galaxy S26 Ultra", "smartphone", fake_get)

    def test_requires_one_image_for_each_distinct_visual_item(self):
        calls = []

        def fake_get(url, **kwargs):
            query = kwargs["params"]["q"]
            calls.append(query)
            name = query.split(" product photo")[0]
            return FakeResponse({"results": [{
                "url": "https://img.example/" + str(len(calls)) + ".jpg",
                "title": name, "alt": name, "license": "by",
            }]})

        items = [
            {"nome": "Phone Alpha", "consulta": "Phone Alpha product photo"},
            {"nome": "Phone Beta", "consulta": "Phone Beta product photo"},
            {"nome": "Phone Gamma", "consulta": "Phone Gamma product photo"},
            {"nome": "Phone Delta", "consulta": "Phone Delta product photo"},
        ]
        images = buscar_imagens_radar(items, http_get=fake_get)
        self.assertEqual(len(images), 4)
        self.assertEqual(len(calls), 4)

    def test_rejects_noncommercial_license(self):
        def fake_get(url, **kwargs):
            return FakeResponse({"results": [{
                "url": "https://img.example/noncommercial.jpg",
                "title": "Samsung Galaxy S26 Ultra",
                "license": "by-nc",
            }]})

        with self.assertRaises(RadarImageError):
            buscar_imagem_item("Samsung Galaxy S26 Ultra", "Samsung Galaxy S26 Ultra", fake_get)

    def test_rejects_duplicate_visual_items(self):
        items = [{"nome": "Phone Alpha"}, {"nome": "Phone Alpha"}]
        with self.assertRaises(RadarImageError):
            buscar_imagens_radar(items, http_get=lambda *args, **kwargs: None)

    def test_accepts_brand_omission_when_exact_model_identifier_is_present(self):
        def fake_get(url, **kwargs):
            return FakeResponse({"results": [{
                "url": "https://img.example/galaxy.jpg",
                "title": "Galaxy S26 Ultra front view",
                "license": "by",
            }]})

        result = buscar_imagem_item(
            "Samsung Galaxy S26 Ultra",
            "Samsung Galaxy S26 Ultra official product photo",
            fake_get,
        )
        self.assertEqual(result["produto"], "Samsung Galaxy S26 Ultra")

    def test_rejects_a_different_numeric_model_identifier(self):
        def fake_get(url, **kwargs):
            return FakeResponse({"results": [{
                "url": "https://img.example/wrong-model.jpg",
                "title": "Galaxy S25 Ultra",
                "license": "by",
            }]})

        with self.assertRaises(RadarImageError):
            buscar_imagem_item("Samsung Galaxy S26 Ultra", "Galaxy S26 Ultra", fake_get)

    def test_normalizes_accents_and_keeps_single_digit_model_identifiers(self):
        def fake_get(url, **kwargs):
            return FakeResponse({"results": [{
                "url": "https://img.example/robot.jpg",
                "title": "Robo Atlas 2",
                "license": "by",
            }]})

        result = buscar_imagem_item("Robô Atlas 2", "Robô Atlas 2 imagem", fake_get)
        self.assertEqual(result["produto"], "Robô Atlas 2")

    def test_retries_search_with_product_name_when_custom_query_has_no_match(self):
        queries = []

        def fake_get(url, **kwargs):
            query = kwargs["params"]["q"]
            queries.append(query)
            if "official photo" in query:
                return FakeResponse({"results": [{
                    "url": "https://img.example/generic.jpg",
                    "title": "Technology product",
                    "license": "by",
                }]})
            return FakeResponse({"results": [{
                "url": "https://img.example/device.jpg",
                "title": "Device X100",
                "license": "by",
            }]})

        result = buscar_imagem_item("Device X100", "Device X100 official photo", fake_get)
        self.assertEqual(result["imagem_url"], "https://img.example/device.jpg")
        self.assertEqual(len(queries), 2)

    def test_retries_temporary_http_503_and_recovers(self):
        calls = []

        def fake_get(url, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                return FakeResponse(status_code=503)
            return FakeResponse({"results": [{
                "url": "https://img.example/device.jpg",
                "title": "Device X100",
                "license": "by",
            }]})

        with patch("radar.images.time.sleep"):
            result = buscar_imagem_item("Device X100", "Device X100", fake_get)

        self.assertEqual(result["imagem_url"], "https://img.example/device.jpg")
        self.assertEqual(len(calls), 2)

    def test_retries_timeout_and_recovers(self):
        calls = []

        def fake_get(url, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                raise requests.Timeout("private detail should not be logged")
            return FakeResponse({"results": [{
                "url": "https://img.example/device.jpg",
                "title": "Device X100",
                "license": "by",
            }]})

        with patch("radar.images.time.sleep"):
            result = buscar_imagem_item("Device X100", "Device X100", fake_get)

        self.assertEqual(result["imagem_url"], "https://img.example/device.jpg")
        self.assertEqual(len(calls), 2)

    def test_retries_invalid_json_and_recovers(self):
        calls = []

        def fake_get(url, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                return FakeResponse(json_error=ValueError("invalid json"))
            return FakeResponse({"results": [{
                "url": "https://img.example/device.jpg",
                "title": "Device X100",
                "license": "by",
            }]})

        with patch("radar.images.time.sleep"):
            result = buscar_imagem_item("Device X100", "Device X100", fake_get)

        self.assertEqual(result["imagem_url"], "https://img.example/device.jpg")
        self.assertEqual(len(calls), 2)


    def test_retries_http_429_and_respects_retry_after_seconds(self):
        calls = []

        def fake_get(url, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                return FakeResponse(status_code=429, headers={"Retry-After": "7"})
            return FakeResponse({"results": [{
                "url": "https://img.example/device.jpg",
                "title": "Device X100",
                "license": "by",
            }]})

        with patch("radar.images.time.sleep") as sleep:
            result = buscar_imagem_item("Device X100", "Device X100", fake_get)

        self.assertEqual(result["imagem_url"], "https://img.example/device.jpg")
        self.assertEqual(len(calls), 2)
        sleep.assert_called_once_with(7.0)

    def test_caps_retry_after_wait_at_thirty_seconds(self):
        def fake_get(url, **kwargs):
            return FakeResponse(status_code=429, headers={"Retry-After": "3600"})

        with patch("radar.images.time.sleep") as sleep:
            with self.assertRaises(RadarImageError):
                buscar_imagem_item("Device X100", "Device X100", fake_get)

        self.assertEqual(sleep.call_count, 1)
        sleep.assert_called_once_with(30)

    def test_invalid_retry_after_uses_exponential_backoff(self):
        def fake_get(url, **kwargs):
            return FakeResponse(status_code=429, headers={"Retry-After": "not-a-date"})

        with patch("radar.images.time.sleep") as sleep:
            with self.assertRaises(RadarImageError):
                buscar_imagem_item("Device X100", "Device X100", fake_get)

        sleep.assert_called_once_with(0.5)

    def test_retries_connection_error_and_recovers(self):
        calls = []

        def fake_get(url, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                raise requests.ConnectionError("connection unavailable")
            return FakeResponse({"results": [{
                "url": "https://img.example/device.jpg",
                "title": "Device X100",
                "license": "by",
            }]})

        with patch("radar.images.time.sleep"):
            result = buscar_imagem_item("Device X100", "Device X100", fake_get)

        self.assertEqual(result["imagem_url"], "https://img.example/device.jpg")
        self.assertEqual(len(calls), 2)

    def test_retries_valid_json_with_unexpected_structure(self):
        calls = []

        def fake_get(url, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                return FakeResponse({"unexpected": []})
            return FakeResponse({"results": [{
                "url": "https://img.example/device.jpg",
                "title": "Device X100",
                "license": "by",
            }]})

        with patch("radar.images.time.sleep"):
            result = buscar_imagem_item("Device X100", "Device X100", fake_get)

        self.assertEqual(result["imagem_url"], "https://img.example/device.jpg")
        self.assertEqual(len(calls), 2)

    def test_permanent_http_error_does_not_retry_or_run_fallback_query(self):
        calls = []

        def fake_get(url, **kwargs):
            calls.append(kwargs["params"]["q"])
            return FakeResponse(status_code=403)

        with patch("radar.images.time.sleep") as sleep:
            with self.assertRaisesRegex(RadarImageError, "servico_de_imagens_indisponivel"):
                buscar_imagem_item("Device X100", "Device X100 custom query", fake_get)

        self.assertEqual(calls, ["Device X100 custom query"])
        sleep.assert_not_called()

    def test_persistent_http_failure_is_sanitized_and_bounded(self):
        calls = []

        def fake_get(url, **kwargs):
            calls.append(1)
            return FakeResponse(status_code=503)

        with patch("radar.images.time.sleep"), self.assertLogs("radar.images", level="WARNING") as captured:
            with self.assertRaisesRegex(RadarImageError, "servico_de_imagens_indisponivel"):
                buscar_imagem_item("Device X100", "Device X100", fake_get)

        self.assertEqual(len(calls), 2)  # duas tentativas; consulta duplicada é eliminada
        logs = " ".join(captured.output)
        self.assertIn("HTTPError", logs)
        self.assertNotIn("Device X100", logs)
        self.assertNotIn("private detail", logs)

    def test_no_compatible_image_is_not_misclassified_as_service_outage(self):
        def fake_get(url, **kwargs):
            return FakeResponse({"results": [{
                "url": "https://img.example/generic.jpg",
                "title": "Generic technology illustration",
                "license": "by",
            }]})

        with self.assertRaisesRegex(RadarImageError, "imagem_especifica_nao_encontrada"):
            buscar_imagem_item("Device X100", "Device X100", fake_get)


if __name__ == "__main__":
    unittest.main()
