"""Regressões da política de imagens editoriais: somente bancos licenciados."""
import hashlib
import unittest
from unittest.mock import MagicMock, patch

from radar import images
from services import capa_original_service
from services import image_generation
from services import imagem_service
from scripts.corrigir_imagem_artigo_166 import _url_publica_digitaltech, _validar_imagem_publica


class StockImageOnlyTests(unittest.TestCase):
    def test_github_raw_image_url_maps_to_correct_vercel_public_path(self):
        raw = (
            "https://raw.githubusercontent.com/AdminFreitas/digitaltech/main/"
            "public/images/covers/proteger-agentes-ia-contra-prompt-injection.jpg"
        )
        self.assertEqual(
            _url_publica_digitaltech(raw),
            "https://digitaltech.digital/images/covers/proteger-agentes-ia-contra-prompt-injection.jpg",
        )

    def test_vercel_validation_rejects_a_stale_image_hash(self):
        with patch(
            "scripts.corrigir_imagem_artigo_166._baixar_imagem_publica",
            return_value=b"new-image-bytes",
        ):
            hash_antigo = hashlib.sha256(b"old-image-bytes").hexdigest()
            hash_atual = hashlib.sha256(b"new-image-bytes").hexdigest()
            self.assertFalse(
                _validar_imagem_publica(
                    "https://digitaltech.digital/images/covers/proteger-agentes-ia-contra-prompt-injection.jpg",
                    hash_esperado=hash_antigo,
                )
            )
            self.assertTrue(
                _validar_imagem_publica(
                    "https://digitaltech.digital/images/covers/proteger-agentes-ia-contra-prompt-injection.jpg",
                    hash_esperado=hash_atual,
                )
            )

    def test_vercel_url_helper_supports_a_news_slug(self):
        raw = (
            "https://raw.githubusercontent.com/AdminFreitas/digitaltech/main/"
            "public/images/covers/noticia-starlink.jpg"
        )
        self.assertEqual(
            _url_publica_digitaltech(raw, slug="noticia-starlink"),
            "https://digitaltech.digital/images/covers/noticia-starlink.jpg",
        )

    def test_news_backfill_uses_only_the_seven_audited_ids(self):
        from scripts.corrigir_imagens_noticias_sem_capa import NEWS_IDS
        self.assertEqual(NEWS_IDS, (382, 209, 89, 38, 31, 2, 1))

    def test_github_raw_url_rejects_a_different_article_slug(self):
        raw = (
            "https://raw.githubusercontent.com/AdminFreitas/digitaltech/main/"
            "public/images/covers/outro-artigo.jpg"
        )
        with self.assertRaisesRegex(RuntimeError, "não corresponde ao slug/formato"):
            _url_publica_digitaltech(raw)

    def test_article_cover_fails_closed_when_no_bank_returns_image(self):
        with (
            patch.object(capa_original_service, "buscar_imagem_capa", return_value=None),
            patch.object(capa_original_service, "registrar_evento_imagem"),
            patch.object(capa_original_service, "_gerar_capa_local") as arte_local,
            patch.object(image_generation, "gerar_imagem_ia") as geracao_ia,
        ):
            with self.assertRaisesRegex(RuntimeError, "geração artificial desabilitada"):
                capa_original_service.criar_capa_artigo(
                    slug="artigo-sem-imagem",
                    titulo="Artigo sem imagem",
                    tema="Teste de bloqueio",
                    categoria="Cibersegurança",
                )
        arte_local.assert_not_called()
        geracao_ia.assert_not_called()

    def test_article_cover_fails_closed_when_bank_search_raises(self):
        with (
            patch.object(
                capa_original_service,
                "buscar_imagem_capa",
                side_effect=RuntimeError("provedores indisponíveis"),
            ),
            patch.object(capa_original_service, "registrar_evento_imagem"),
            patch.object(capa_original_service, "_gerar_capa_local") as arte_local,
            patch.object(image_generation, "gerar_imagem_ia") as geracao_ia,
        ):
            with self.assertRaisesRegex(RuntimeError, "Artigo/notícia bloqueado"):
                capa_original_service.criar_capa_artigo(
                    slug="artigo-provedor-offline",
                    titulo="Artigo com provedor offline",
                    tema="Teste de falha",
                    categoria="Cibersegurança",
                )
        arte_local.assert_not_called()
        geracao_ia.assert_not_called()

    def test_openverse_result_records_the_actual_source_bank(self):
        payload = {
            "results": [{
                "url": "https://images.example/cybersecurity-agent.jpg",
                "thumbnail": "https://images.example/cybersecurity-agent-thumb.jpg",
                "title": "Cybersecurity agent shield",
                "alt": "Cybersecurity agent shield",
                "description": "Cybersecurity agent shield",
                "creator": "Photo Author",
                "license": "cc0",
                "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
                "foreign_landing_url": "https://stocksnap.io/photo/example",
                "width": 1200,
                "height": 800,
                "source": "stocksnap",
                "provider": "flickr",
            }]
        }
        with (
            patch.object(images, "_fontes_openverse_adicionais", return_value="stocksnap"),
            patch.object(images, "_consultar_openverse", return_value=payload),
        ):
            imagem = images.buscar_imagem_item(
                nome="cybersecurity agent",
                consulta="cybersecurity agent shield",
                http_get=MagicMock(),
                validar_url=False,
            )
        self.assertEqual(imagem["imagem_fonte"], "Openverse — acervo stocksnap (provedor flickr)")

    def test_openverse_general_search_runs_only_on_first_image_query(self):
        with (
            patch("radar.images._fontes_openverse_adicionais", return_value="source-a,source-b"),
            patch(
                "radar.images._consultar_openverse",
                side_effect=[{"results": []}] * 4,
            ) as consultar,
            patch("radar.images._buscar_imagem_commons", return_value=None),
            patch("radar.images._buscar_imagem_pexels", return_value=None),
        ):
            with self.assertRaises(images.RadarImageError):
                images.buscar_imagem_item(
                    "prompt injection",
                    "prompt injection AI agent cybersecurity",
                    validar_url=False,
                )
        self.assertLessEqual(consultar.call_count, 4)
        self.assertTrue(consultar.call_args_list[0].kwargs["incluir_geral"])
        self.assertTrue(
            all(not chamada.kwargs["incluir_geral"] for chamada in consultar.call_args_list[1:])
        )

    def test_starlink_topic_matches_satellite_internet_visual(self):
        ok, _ = images._corresponde_ao_item(
            images._tokens("SpaceX Starlink Ukraine drones"),
            images._tokens("satellite dish internet terminal"),
            "Starlink satellite internet dish",
        )
        self.assertTrue(ok)

    def test_rivian_topic_matches_electric_delivery_visual(self):
        ok, _ = images._corresponde_ao_item(
            images._tokens("Rivian logistics products"),
            images._tokens("electric delivery truck"),
            "Rivian electric delivery truck",
        )
        self.assertTrue(ok)

    def test_rivian_bicycle_article_rejects_pickup_truck_visual(self):
        ok, _ = images._corresponde_ao_item(
            images._tokens("Rivian"),
            images._tokens("green electric pickup truck"),
            "Rivian bicicletas elétricas para entregas Amazon",
        )
        self.assertFalse(ok)

    def test_rivian_bicycle_article_accepts_electric_cargo_bicycle_visual(self):
        ok, _ = images._corresponde_ao_item(
            images._tokens("Rivian"),
            images._tokens("electric cargo bicycle delivery"),
            "Rivian bicicletas elétricas para entregas Amazon",
        )
        self.assertTrue(ok)

    def test_image_search_prioritizes_summary_keywords(self):
        consultas = imagem_service._montar_queries(
            "Rivian anuncia novos produtos logísticos",
            "Descubra os próximos projetos de Rivian em bicicletas elétricas e entregas com a Amazon.",
        )
        self.assertIn("bicicletas", consultas[0].casefold())
        self.assertIn("rivian", consultas[0].casefold())

    def test_twitterwebviewer_topic_matches_social_platform_visual(self):
        ok, _ = images._corresponde_ao_item(
            images._tokens("Twitterwebviewer.com"),
            images._tokens("Twitter social media platform logo"),
            "Twitter X social media logo",
        )
        self.assertTrue(ok)

    def test_password_generator_topic_matches_privacy_visual(self):
        ok, _ = images._corresponde_ao_item(
            images._tokens("Gerador de Senhas Local Privacidade"),
            images._tokens("password security lock browser"),
            "password security privacy lock browser",
        )
        self.assertTrue(ok)

    def test_agi64_topic_matches_commodore_retro_visual(self):
        ok, _ = images._corresponde_ao_item(
            images._tokens("AGI-64 Sierra C64"),
            images._tokens("Commodore 64 retro computer games"),
            "Commodore 64 retro computer",
        )
        self.assertTrue(ok)

    def test_ai_poster_topic_matches_event_design_visual(self):
        ok, _ = images._corresponde_ao_item(
            images._tokens("IA design de cartazes"),
            images._tokens("AI event poster design"),
            "AI event poster design",
        )
        self.assertTrue(ok)

    def test_twitterwebviewer_accepts_relevant_social_media_app_visual(self):
        ok, _ = images._corresponde_ao_item(
            images._tokens("Twitterwebviewer.com"),
            images._tokens("social media app on smartphone"),
            "social media app on smartphone",
        )
        self.assertTrue(ok)

    def test_gpt5_accepts_relevant_ai_brain_visual(self):
        ok, _ = images._corresponde_ao_item(
            images._tokens("OpenAI GPT-5 capacidades multimodais"),
            images._tokens("AI brain neural network"),
            "AI brain neural network",
        )
        self.assertTrue(ok)

    def test_gpt5_topic_matches_multimodal_ai_visual(self):
        ok, _ = images._corresponde_ao_item(
            images._tokens("OpenAI GPT-5 capacidades multimodais"),
            images._tokens("artificial intelligence chatbot computer"),
            "OpenAI GPT artificial intelligence",
        )
        self.assertTrue(ok)

    def test_prompt_injection_accepts_relevant_ai_security_visual(self):
        ok, score = images._corresponde_ao_item(
            images._tokens("Prompt injection agents IA"),
            images._tokens("AI cybersecurity shield protecting computer systems"),
            "Prompt injection AI agent security",
        )
        self.assertTrue(ok)
        self.assertGreaterEqual(score, 2)

    def test_prompt_injection_rejects_unrelated_generic_visual(self):
        ok, _ = images._corresponde_ao_item(
            images._tokens("Prompt injection agents IA"),
            images._tokens("sunset beach ocean landscape"),
            "Prompt injection AI agent security",
        )
        self.assertFalse(ok)

    def test_prompt_injection_search_uses_semantic_synonyms(self):
        consulta = MagicMock(return_value={"results": []})
        with (
            patch.object(images, "_fontes_openverse_adicionais", return_value=""),
            patch.object(images, "_consultar_openverse", consulta),
            patch.object(images, "_buscar_imagem_commons", return_value=None),
            patch.object(images, "_buscar_imagem_pexels", return_value=None),
        ):
            with self.assertRaises(images.RadarImageError):
                images.buscar_imagem_item(
                    nome="Prompt injection agents IA",
                    consulta="Prompt injection agentes de IA",
                    http_get=MagicMock(),
                    validar_url=False,
                )
        termos = {call.args[0] for call in consulta.call_args_list}
        self.assertIn("AI agent cybersecurity", termos)
        self.assertIn("artificial intelligence security protection", termos)

    def test_cc0_image_with_unknown_author_is_labeled_as_no_attribution_required(self):
        candidato = {
            "imagem_url": "https://images.example/public-domain.jpg",
            "imagem_alt": "Public domain technology image",
            "imagem_fonte": "Wikimedia Commons",
            "imagem_autor": "not stated",
            "imagem_credito_url": "https://commons.wikimedia.org/wiki/File:Public_domain_example.jpg",
            "imagem_licenca": "cc0",
            "imagem_licenca_url": "https://creativecommons.org/publicdomain/zero/1.0/",
        }
        with (
            patch("radar.images.buscar_imagem_item", return_value=candidato),
            patch.object(imagem_service, "_buscar_no_pixabay", return_value=None),
        ):
            resultado = imagem_service.buscar_imagem_capa(
                titulo="Public domain technology",
                tema="Public domain technology",
                categoria="Tecnologia",
            )
        self.assertEqual(resultado["imagem_autor"], "Sem atribuição exigida (CC0/PDM)")

    def test_pexels_source_label_fits_article_varchar_50_and_keeps_full_audit_detail(self):
        candidato = {
            "imagem_url": "https://images.example/cybersecurity.jpg",
            "imagem_alt": "Cybersecurity " + ("x" * 300),
            "imagem_fonte": "Pexels",
            "imagem_autor": "cottonbro studio",
            "imagem_credito_url": "https://www.pexels.com/photo/example/",
            "imagem_licenca": "Pexels License",
            "imagem_licenca_url": "https://www.pexels.com/license/",
        }
        with (
            patch("radar.images.buscar_imagem_item", return_value=candidato),
            patch.object(imagem_service, "_buscar_no_pixabay", return_value=None),
        ):
            resultado = imagem_service.buscar_imagem_capa(
                titulo="Cybersecurity",
                tema="Cybersecurity",
                categoria="Tecnologia",
            )
        self.assertEqual(resultado["imagem_fonte"], "Pexels — Pexels License")
        self.assertLessEqual(len(resultado["imagem_fonte"]), 50)
        self.assertIn("https://www.pexels.com/license/", resultado["imagem_fonte_detalhe"])
        self.assertLessEqual(len(resultado["imagem_alt"]), 255)

    def test_openverse_source_label_fits_article_varchar_50(self):
        candidato = {
            "imagem_url": "https://images.example/cybersecurity.jpg",
            "imagem_alt": "Cybersecurity agent shield",
            "imagem_fonte": "Openverse — acervo stocksnap (provedor flickr)",
            "imagem_autor": "Photo Author",
            "imagem_credito_url": "https://stocksnap.io/photo/example",
            "imagem_licenca": "by",
            "imagem_licenca_url": "https://creativecommons.org/licenses/by/4.0/",
        }
        with (
            patch("radar.images.buscar_imagem_item", return_value=candidato),
            patch.object(imagem_service, "_buscar_no_pixabay", return_value=None),
        ):
            resultado = imagem_service.buscar_imagem_capa(
                titulo="Cybersecurity agent",
                tema="Cybersecurity agent",
                categoria="Tecnologia",
            )
        self.assertEqual(resultado["imagem_fonte"], "Openverse: stocksnap — CC BY")
        self.assertLessEqual(len(resultado["imagem_fonte"]), 50)

    def test_rejects_cc_by_result_without_real_author_or_specific_credit(self):
        candidato = {
            "imagem_url": "https://images.example/photo.jpg",
            "imagem_alt": "Prompt injection security",
            "imagem_fonte": "Wikimedia Commons",
            "imagem_autor": "not stated",
            "imagem_credito_url": "https://commons.wikimedia.org/wiki/File:Cybersecurity_example.jpg",
            "imagem_licenca": "by",
            "imagem_licenca_url": "https://creativecommons.org/licenses/by/4.0/",
        }
        with (
            patch("radar.images.buscar_imagem_item", return_value=candidato),
            patch.object(imagem_service, "_buscar_no_pixabay", return_value=None),
        ):
            resultado = imagem_service.buscar_imagem_capa(
                titulo="Prompt injection",
                tema="Prompt injection security",
                categoria="Cibersegurança",
            )
        self.assertIsNone(resultado)

    def test_resolves_all_twenty_additional_openverse_sources(self):
        stats = [
            {
                "source_name": f"provider_{index}",
                "source_url": f"https://{domain}/",
            }
            for index, (_, domain) in enumerate(images.FONTES_IMAGEM_ADICIONAIS, start=1)
        ]

        class Response:
            def raise_for_status(self):
                return None

            def json(self):
                return stats

        with (
            patch.object(images, "_OPENVERSE_SOURCES_CACHE", None),
            patch.object(images, "_OPENVERSE_SOURCES_EXPIRES_AT", 0.0),
            patch.object(images, "_openverse_headers", return_value={}),
        ):
            resolved = images._fontes_openverse_adicionais(
                lambda *_args, **_kwargs: Response()
            )

        providers = resolved.split(",")
        self.assertEqual(len(images.FONTES_IMAGEM_ADICIONAIS), 20)
        self.assertEqual(len(providers), 20)
        self.assertEqual(providers, [f"provider_{i}" for i in range(1, 21)])

    def test_image_search_passes_all_resolved_sources_to_openverse(self):
        sources = ",".join(f"provider_{i}" for i in range(1, 21))
        with (
            patch.object(images, "_fontes_openverse_adicionais", return_value=sources),
            patch.object(images, "_consultar_openverse", return_value={"results": []}) as consulta,
            patch.object(images, "_buscar_imagem_commons", return_value=None),
            patch.object(images, "_buscar_imagem_pexels", return_value=None),
        ):
            with self.assertRaises(images.RadarImageError):
                images.buscar_imagem_item(
                    nome="Prompt injection",
                    consulta="Prompt injection cybersecurity diagram",
                    http_get=MagicMock(),
                    validar_url=False,
                )

        self.assertGreater(consulta.call_count, 0)
        self.assertTrue(
            all(call.kwargs.get("fontes") == sources for call in consulta.call_args_list)
        )


    def test_commons_allows_share_alike_and_no_derivatives_licenses(self):
        for license_name in ("CC BY-SA 4.0", "CC BY-ND 4.0"):
            normalized = images._licenca_commons(license_name)
            self.assertIn(normalized, {"by-sa", "by-nd"})
            self.assertIn(normalized, images.LICENCAS_PERMITIDAS)

    def test_openverse_search_includes_commercial_no_derivatives_and_webp(self):
        class Response:
            def raise_for_status(self):
                return None

            def json(self):
                return {"results": []}

        request = MagicMock(return_value=Response())
        with (
            patch.object(images, "_OPENVERSE_COOLDOWN_UNTIL", 0.0),
            patch.object(images, "_openverse_headers", return_value={}),
        ):
            images._consultar_openverse("technology security", request, incluir_geral=False)
        params = request.call_args.kwargs["params"]
        self.assertEqual(params["license_type"], "commercial")
        self.assertIn("webp", params["extension"])

    def test_webp_is_accepted_without_modifying_original_bytes(self):
        from PIL import Image
        import io

        buffer = io.BytesIO()
        Image.new("RGB", (800, 450), "navy").save(buffer, format="WEBP")
        original = buffer.getvalue()
        self.assertIn("WEBP", capa_original_service.SUPPORTED_FORMATS)
        self.assertEqual(
            capa_original_service._validar_original_licenciada(original, "image/webp"),
            original,
        )

    def test_semantic_match_uses_moderate_token_coverage_for_long_topics(self):
        ok, coverage = images._corresponde_ao_item(
            images._tokens("Zero Trust Network Access Security Architecture"),
            images._tokens("network security architecture"),
            "Zero Trust network access security architecture",
        )
        self.assertTrue(ok)
        self.assertEqual(coverage, 3)

    def test_openverse_cooldown_skips_redundant_synonym_requests(self):
        with (
            patch.object(images, "_OPENVERSE_COOLDOWN_UNTIL", images.time.monotonic() + 60),
            patch.object(images, "_OPENVERSE_COOLDOWN_REASON", "http_429"),
            patch.object(images, "_fontes_openverse_adicionais", return_value=""),
            patch.object(
                images, "_consultar_openverse",
                side_effect=RuntimeError("openverse_em_cooldown:http_429"),
            ) as consultar,
            patch.object(images, "_buscar_imagem_commons", return_value=None),
            patch.object(images, "_buscar_imagem_pexels", return_value=None),
        ):
            with self.assertRaises(images.RadarImageError):
                images.buscar_imagem_item(
                    "prompt injection",
                    "prompt injection AI agent cybersecurity",
                    validar_url=False,
                )
        self.assertEqual(consultar.call_count, 1)

    def test_license_column_preserves_share_alike_and_no_derivatives_labels(self):
        self.assertEqual(
            imagem_service._fonte_imagem_para_coluna("Wikimedia Commons", "by-sa"),
            "Wikimedia Commons — CC BY-SA",
        )
        self.assertEqual(
            imagem_service._fonte_imagem_para_coluna("Openverse — acervo flickr", "by-nd"),
            "Openverse: flickr — CC BY-ND",
        )


if __name__ == "__main__":
    unittest.main()
