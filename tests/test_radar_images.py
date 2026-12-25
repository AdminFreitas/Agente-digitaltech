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
        images._OPENVERSE_OAUTH_COOLDOWN_UNTIL = 0.0
        images._OPENVERSE_TOKEN = None
        images._OPENVERSE_TOKEN_EXPIRES_AT = 0.0

    def test_accepts_only_image_metadata_matching_the_exact_product(self):
        def fake_get(url, **kwargs):
            class Response:
                def raise_for_status(self):
                    pass
                def json(self):
                    return {"results": [
                        {"url": "https://img.example/generic.jpg", "title": "Modern smartphone", "license": "by", "foreign_landing_url": "https://source.example/image", "license_url": "https://creativecommons.org/licenses/by/4.0/"},
                        {"url": "https://img.example/phone.jpg", "title": "Samsung Galaxy S26 Ultra front view",
                         "alt": "Samsung Galaxy S26 Ultra smartphone", "license": "by", "foreign_landing_url": "https://source.example/image", "width": 1200, "height": 800, "creator": "Photographer", "license_url": "https://creativecommons.org/licenses/by/4.0/"},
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
                        "alt": name, "license": "by", "foreign_landing_url": "https://source.example/image", "license_url": "https://creativecommons.org/licenses/by/4.0/", "width": 1200, "height": 800,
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
                        "title": "Galaxy S26 Ultra smartphone front view",
                        "license": "by", "foreign_landing_url": "https://source.example/image", "license_url": "https://creativecommons.org/licenses/by/4.0/", "width": 1200, "height": 800,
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
                        "license": "by", "foreign_landing_url": "https://source.example/image", "license_url": "https://creativecommons.org/licenses/by/4.0/", "width": 1200, "height": 800,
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
                        "license": "by", "foreign_landing_url": "https://source.example/image", "license_url": "https://creativecommons.org/licenses/by/4.0/", "width": 1200, "height": 800,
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
                            "license": "by", "foreign_landing_url": "https://source.example/image", "license_url": "https://creativecommons.org/licenses/by/4.0/", "width": 1200, "height": 800,
                        }]}
                    return {"results": [{
                        "url": "https://img.example/device.jpg",
                        "title": "Device X100 smartphone",
                        "alt": "Device X100 smartphone",
                        "license": "by", "foreign_landing_url": "https://source.example/image", "license_url": "https://creativecommons.org/licenses/by/4.0/", "width": 1200, "height": 800,
                    }]}
            return Response()

        result = buscar_imagem_item(
            "Device X100",
            "Device X100 smartphone official photo",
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

        self.assertGreaterEqual(len(chamadas), 10)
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
        ), patch.object(images.time, "monotonic", return_value=100):
            with self.assertRaisesRegex(images.requests.HTTPError, "401"):
                _consultar_openverse("Stylus software logo", fake_get)
            self.assertEqual(images._OPENVERSE_COOLDOWN_UNTIL, 3700)
            with self.assertRaisesRegex(RuntimeError, "openverse_em_cooldown"):
                _consultar_openverse("GlowGuide AI app interface", fake_get)

        self.assertEqual(len(chamadas), 1)


    def test_bearer_401_falls_back_to_anonymous_openverse_request(self):
        from radar.images import _consultar_openverse

        class Response:
            def __init__(self, status_code, payload=None):
                self.status_code = status_code
                self.headers = {}
                self.payload = payload or {"results": []}
            def raise_for_status(self):
                if self.status_code >= 400:
                    error = images.requests.HTTPError(f"HTTP {self.status_code}")
                    error.response = self
                    raise error
            def json(self):
                return self.payload

        chamadas = []
        def fake_get(url, **kwargs):
            chamadas.append(kwargs)
            return Response(401) if len(chamadas) == 1 else Response(200, {"results": []})

        with patch("radar.images._openverse_headers", side_effect=[
            {"Accept": "application/json", "Authorization": "Bearer invalid"},
            {"Accept": "application/json"},
        ]), patch("radar.images._OPENVERSE_COOLDOWN_UNTIL", 0.0), patch("radar.images.time.sleep"):
            resultado = _consultar_openverse("tema visual", fake_get)

        self.assertEqual(resultado, {"results": []})
        self.assertEqual(len(chamadas), 2)
        self.assertIn("Authorization", chamadas[0]["headers"])
        self.assertNotIn("Authorization", chamadas[1]["headers"])
        self.assertEqual(chamadas[0]["params"]["page_size"], 20)

    def test_expands_image_queries_using_the_content_visual_context(self):
        chamadas = []
        with patch("radar.images._consultar_openverse", side_effect=lambda termo, http_get, diagnosticos=None: (
            chamadas.append(termo) or {"results": []}
        )), patch("radar.images._buscar_imagem_commons", return_value=None), patch(
            "radar.images._buscar_imagem_pexels", return_value=None
        ):
            with self.assertRaises(RadarImageError):
                buscar_imagem_item(
                    "Stylus",
                    "Stylus graphic design software interface screenshot",
                    validar_url=False,
                )

        self.assertIn("Stylus graphic design software interface screenshot", chamadas)
        self.assertIn("Stylus logo", chamadas)
        self.assertIn("Stylus documentation screenshot", chamadas)
        self.assertIn("Stylus software interface", chamadas)

    def test_gpu_side_channel_context_requires_specific_technical_overlap(self):
        nome = _tokens("GPUScope")
        contexto = "GPUScope GPU side-channel attack demonstration"
        relevante, _ = _corresponde_ao_item(
            nome,
            _tokens("GPU side-channel attack visualization"),
            contexto,
        )
        generica, _ = _corresponde_ao_item(
            nome,
            _tokens("GPU graphics card close-up"),
            contexto,
        )
        self.assertTrue(relevante)
        self.assertFalse(generica)

        consultas = []
        with patch("radar.images._consultar_openverse", side_effect=lambda termo, http_get, diagnosticos=None: (
            consultas.append(termo) or {"results": []}
        )), patch("radar.images._buscar_imagem_commons", return_value=None), patch(
            "radar.images._buscar_imagem_pexels", return_value=None
        ):
            with self.assertRaises(RadarImageError):
                buscar_imagem_item(
                    "GPUScope",
                    "GPUScope GPU side-channel attack exploit",
                    validar_url=False,
                )
        self.assertIn("GPU side-channel attack visualization", consultas)

    def test_framework_and_tool_queries_include_logo_and_documentation_variants(self):
        chamadas = []
        with patch("radar.images._consultar_openverse", side_effect=lambda termo, http_get, diagnosticos=None: (
            chamadas.append(termo) or {"results": []}
        )), patch("radar.images._buscar_imagem_commons", return_value=None), patch(
            "radar.images._buscar_imagem_pexels", return_value=None
        ):
            with self.assertRaises(RadarImageError):
                buscar_imagem_item(
                    "Stylus",
                    "Stylus CSS framework and preprocessor logo",
                    validar_url=False,
                )

        self.assertIn("Stylus logo", chamadas)
        self.assertIn("Stylus documentation screenshot", chamadas)
        self.assertIn("Stylus software interface", chamadas)

    def test_invalid_openverse_oauth_credentials_are_cooled_down(self):
        class Response:
            status_code = 401
            text = '{"error":"invalid_client"}'
            headers = {}
            def raise_for_status(self):
                error = RuntimeError("HTTP 401 invalid_client")
                error.response = self
                raise error

        with patch.object(images, "OPENVERSE_CLIENT_ID", "invalid-client"), patch.object(
            images, "OPENVERSE_CLIENT_SECRET", "invalid-secret"
        ), patch("radar.images.requests.post", return_value=Response()) as post, patch.object(
            images.time, "monotonic", return_value=100
        ):
            primeira = images._openverse_headers()
            segunda = images._openverse_headers()

        self.assertNotIn("Authorization", primeira)
        self.assertNotIn("Authorization", segunda)
        self.assertEqual(post.call_count, 1)
        self.assertEqual(images._OPENVERSE_OAUTH_COOLDOWN_UNTIL, 3700.0)


    def test_rejected_openverse_candidate_keeps_license_reason_in_diagnostics(self):
        candidato = {
            "url": "https://example.com/nestjs.jpg",
            "title": "NestJS logo",
            "alt": "NestJS framework logo",
            "license": "by-nc",
            "license_url": "https://creativecommons.org/licenses/by-nc/4.0/",
            "width": 1200,
            "height": 800,
        }
        with patch.object(images, "_consultar_openverse", return_value={"results": [candidato]}), patch.object(
            images, "_buscar_imagem_commons", return_value=None
        ), patch.object(images, "_buscar_imagem_pexels", return_value=None):
            with self.assertRaises(images.RadarImageError) as contexto:
                images.buscar_imagem_item(
                    "NestJS", "NestJS framework logo", validar_url=False
                )

        self.assertTrue(contexto.exception.diagnosticos)
        self.assertTrue(any(
            item.get("fonte") == "Openverse"
            and item.get("motivo") == "licenca_ausente_nao_permitida_ou_url_nao_verificavel"
            and item.get("licenca") == "by-nc"
            for item in contexto.exception.diagnosticos
        ))

    def test_original_source_license_rejection_is_attached_to_accepted_fallback(self):
        evidencias = [{
            "source_role": "primary",
            "source_name": "Projeto oficial",
            "url": "https://github.com/example/project",
            "imagem_url": "https://github.com/example/project/social.png",
            "imagem_licenca": None,
            "imagem_licenca_url": None,
            "imagem_alt": "Projeto oficial",
            "imagem_largura": 1200,
            "imagem_altura": 800,
        }]
        imagem_fallback = {
            "imagem_url": "https://images.example.org/project.png",
            "imagem_fonte": "Openverse",
            "imagem_licenca": "by",
            "imagem_licenca_url": "https://creativecommons.org/licenses/by/4.0/",
            "imagem_validacao_motivo": "correspondencia_semantica",
        }
        with patch.object(images, "_buscar_imagem_original_da_fonte", return_value=None), patch.object(
            images, "buscar_imagem_item", return_value=imagem_fallback
        ):
            resultado = images.buscar_imagens_radar(
                [{"nome": "Projeto", "consulta": "Projeto software interface screenshot"}],
                validar_url=False,
                evidencias_fontes=evidencias,
            )

        diagnosticos = resultado[0]["imagem_diagnosticos_alternativas"]
        self.assertTrue(any(
            item.get("fonte") == "Projeto oficial"
            and item.get("motivo") == "licenca_ausente_ou_nao_verificavel"
            for item in diagnosticos
        ))


    def test_openverse_oauth_token_uses_client_credentials_grant(self):
        class TokenResponse:
            def raise_for_status(self):
                pass

            def json(self):
                return {"access_token": "test-access-token", "expires_in": 3600}

        with patch.object(images, "_OPENVERSE_TOKEN", None), patch.object(
            images, "_OPENVERSE_TOKEN_EXPIRES_AT", 0
        ), patch.object(images, "_OPENVERSE_OAUTH_COOLDOWN_UNTIL", 0), patch.object(
            images, "OPENVERSE_CLIENT_ID", "test-client-id"
        ), patch.object(
            images, "OPENVERSE_CLIENT_SECRET", "test-client-secret"
        ), patch.object(images.requests, "post", return_value=TokenResponse()) as post:
            headers = images._openverse_headers()

        self.assertEqual(headers["Authorization"], "Bearer test-access-token")
        self.assertEqual(
            post.call_args.kwargs["data"],
            {
                "grant_type": "client_credentials",
                "client_id": "test-client-id",
                "client_secret": "test-client-secret",
            },
        )


    def test_openverse_oauth_401_is_recorded_before_anonymous_fallback(self):
        class TokenErrorResponse:
            status_code = 401
            text = "invalid_client"
            headers = {}

            def raise_for_status(self):
                error = images.requests.HTTPError("401 Unauthorized")
                error.response = self
                raise error

        diagnosticos = []
        with patch.object(images, "_OPENVERSE_TOKEN", None), patch.object(
            images, "_OPENVERSE_TOKEN_EXPIRES_AT", 0
        ), patch.object(images, "_OPENVERSE_OAUTH_COOLDOWN_UNTIL", 0), patch.object(
            images, "OPENVERSE_CLIENT_ID", "test-client-id"
        ), patch.object(
            images, "OPENVERSE_CLIENT_SECRET", "test-client-secret"
        ), patch.object(
            images.requests, "post", return_value=TokenErrorResponse()
        ):
            headers = images._openverse_headers(diagnosticos=diagnosticos)

        self.assertNotIn("Authorization", headers)
        self.assertTrue(any(
            item.get("fonte") == "Openverse OAuth"
            and item.get("status_http") == "401"
            and item.get("motivo") == "token_oauth_rejeitado_ou_indisponivel"
            for item in diagnosticos
        ))


    def test_pexels_empty_search_records_rejection_reason(self):
        diagnosticos = []
        with patch.dict("os.environ", {"PEXELS_API_KEY": "test-pexels-key"}), patch.object(
            images.requests, "get", return_value=FakeResponse(200, {"photos": []})
        ):
            resultado = images._buscar_imagem_pexels(
                "ESP32", ["ESP32 development board front view"],
                validar_url=False, consulta_contexto="ESP32 development board",
                diagnosticos=diagnosticos,
            )

        self.assertIsNone(resultado)
        self.assertTrue(any(
            item.get("fonte") == "Pexels"
            and item.get("resultado") == "sem_resultados"
            and item.get("motivo") == "nenhuma_foto_compativel"
            for item in diagnosticos
        ))

    def test_pexels_acceptance_requires_specific_photo_page_and_license(self):
        diagnosticos = []
        foto = {
            "url": "https://www.pexels.com/photo/esp32-development-board-123/",
            "photographer": "Photographer",
            "alt": "ESP32 development board on a desk",
            "width": 1200,
            "height": 800,
            "src": {
                "large2x": "https://images.pexels.com/photos/123/esp32-board.jpeg",
            },
        }
        with patch.dict("os.environ", {"PEXELS_API_KEY": "test-pexels-key"}), patch.object(
            images.requests, "get", return_value=FakeResponse(200, {"photos": [foto]})
        ):
            resultado = images._buscar_imagem_pexels(
                "ESP32", ["ESP32 development board front view"],
                validar_url=False, consulta_contexto="ESP32 development board",
                diagnosticos=diagnosticos,
            )

        self.assertIsNotNone(resultado)
        self.assertEqual(resultado["imagem_fonte"], "Pexels")
        self.assertEqual(resultado["imagem_credito_url"], foto["url"])
        self.assertEqual(resultado["imagem_licenca_url"], "https://www.pexels.com/license/")
        self.assertIn("origem_verificada", resultado["imagem_validacao_motivo"])


if __name__ == "__main__":
    unittest.main()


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
                        "mime": "image/svg+xml", "width": 1280, "height": 1236,
                        "thumburl": "https://upload.wikimedia.org/nestjs-logo.png",
                        "descriptionurl": "https://commons.wikimedia.org/wiki/File:NestJS.svg",
                        "extmetadata": {
                            "LicenseShortName": {"value": "Public domain"},
                            "LicenseUrl": {"value": "https://creativecommons.org/publicdomain/mark/1.0/"},
                            "Artist": {"value": "NestJS"},
                            "ImageDescription": {"value": "NestJS framework logo"},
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

    def test_prioritizes_original_primary_source_image_with_verified_license(self):
        evidencia = {
            "url": "https://docs.nestjs.com/providers",
            "source_role": "primary",
            "fonte_extraida": True,
            "imagem_url": "https://docs.nestjs.com/assets/nestjs.png",
            "imagem_original_url": "https://docs.nestjs.com/assets/nestjs.png",
            "imagem_alt": "NestJS framework logo",
            "imagem_link": "https://docs.nestjs.com/providers",
            "imagem_licenca": "by",
            "imagem_licenca_url": "https://creativecommons.org/licenses/by/4.0/",
            "imagem_largura": "1200",
            "imagem_altura": "800",
            "imagem_autor": "NestJS",
        }

        def unexpected_get(*args, **kwargs):
            raise AssertionError("A busca externa não deveria ser chamada antes da fonte original licenciada")

        resultado = buscar_imagens_radar(
            [{"nome": "NestJS", "consulta": "NestJS framework logo"}],
            http_get=unexpected_get,
            evidencias_fontes=[evidencia],
        )
        self.assertEqual(resultado[0]["imagem_fonte"], "Fonte original: docs.nestjs.com")
        self.assertEqual(resultado[0]["imagem_licenca"], "by")
        self.assertEqual(resultado[0]["imagem_validacao_status"], "aprovada")

    def test_does_not_use_original_source_image_without_explicit_license_url(self):
        evidencia = {
            "url": "https://docs.nestjs.com/providers",
            "source_role": "primary",
            "fonte_extraida": True,
            "imagem_url": "https://docs.nestjs.com/assets/nestjs.png",
            "imagem_alt": "NestJS framework logo",
            "imagem_link": "https://docs.nestjs.com/providers",
            "imagem_licenca": "by",
            "imagem_licenca_url": None,
            "imagem_largura": "1200",
            "imagem_altura": "800",
        }
        with patch("radar.images._consultar_openverse", return_value={"results": []}), patch(
            "radar.images._buscar_imagem_commons", return_value=None
        ), patch("radar.images._buscar_imagem_pexels", return_value=None):
            with self.assertRaises(RadarImageError):
                buscar_imagens_radar(
                    [{"nome": "NestJS", "consulta": "NestJS framework logo"}],
                    validar_url=False,
                    evidencias_fontes=[evidencia],
                )
