import unittest
from unittest.mock import patch

from services import llm_service


class ProviderQuotaRecoveryTests(unittest.TestCase):
    def setUp(self):
        llm_service._PROVEDOR_COOLDOWNS.clear()
        llm_service._ESTADO_PROVEDORES.clear()
        llm_service._PERSISTENCIA_COOLDOWNS_CARREGADA = False

    @patch.object(llm_service, "GEMINI_KEY", "test-key")
    @patch("google.genai.Client")
    def test_gemini_output_token_budget_is_explicit(self, client_class):
        client = client_class.return_value.__enter__.return_value
        client.models.generate_content.return_value.text = "resposta"
        self.assertEqual(llm_service._tentar_gemini("prompt"), "resposta")
        config = client.models.generate_content.call_args.kwargs["config"]
        self.assertEqual(
            config["max_output_tokens"],
            llm_service.GEMINI_MAX_OUTPUT_TOKENS,
        )

    @patch("httpx.post")
    def test_ollama_uses_configured_output_token_budget(self, post):
        from unittest.mock import Mock

        response = Mock()
        response.json.return_value = {"message": {"content": "resposta"}}
        post.return_value = response
        self.assertEqual(llm_service._tentar_ollama("prompt"), "resposta")
        payload = post.call_args.kwargs["json"]
        self.assertEqual(
            payload["options"]["num_predict"],
            llm_service.OLLAMA_MAX_OUTPUT_TOKENS,
        )
        self.assertEqual(
            post.call_args.kwargs["timeout"],
            llm_service.OLLAMA_TIMEOUT_SECONDS,
        )

    def test_structured_json_fallback_includes_local_ollama(self):
        from unittest.mock import Mock

        ollama = Mock(return_value='{"ok": true}')
        schema = {
            "type": "object",
            "required": ["ok"],
            "properties": {"ok": {"type": "boolean"}},
            "additionalProperties": False,
        }
        llm_service._PROVEDOR_COOLDOWNS.clear()
        with patch.object(llm_service, "PROVEDORES", [("Ollama local", ollama)]):
            resultado = llm_service._gerar_json_com_provedores_gratuitos(
                "verifique o projeto",
                "validar",
                "validar evidências",
                schema,
                1,
                [],
            )
        self.assertEqual(resultado["dados"], {"ok": True})
        self.assertEqual(resultado["provedor"], "Ollama local")
        ollama.assert_called_once()
        llm_service._PROVEDOR_COOLDOWNS.clear()

    def test_daily_gemini_quota_is_not_retried(self):
        self.assertFalse(llm_service._erro_transitorio(
            RuntimeError("HTTP 429 RESOURCE_EXHAUSTED: daily quota exceeded")
        ))

    def test_groq_tpm_limit_is_not_retried(self):
        self.assertFalse(llm_service._erro_transitorio(
            RuntimeError("HTTP 429: tokens per minute (TPM) limit reached")
        ))

    def test_temporary_server_error_is_retryable(self):
        self.assertTrue(llm_service._erro_transitorio(
            RuntimeError("HTTP 503 temporarily unavailable")
        ))

    def test_authentication_error_is_not_retryable(self):
        self.assertFalse(llm_service._erro_transitorio(
            RuntimeError("HTTP 401 Unauthorized")
        ))

    @patch.object(llm_service.time, "sleep")
    def test_backoff_is_exponential_and_bounded(self, sleep):
        llm_service._aguardar_retry(1)
        sleep.assert_called_once_with(2)

    def test_daily_quota_blocks_provider_for_the_rest_of_the_run(self):
        llm_service._PROVEDOR_COOLDOWNS.clear()
        with patch.object(llm_service.time, "monotonic", return_value=100):
            llm_service._registrar_falha_provedor(
                "Gemini", RuntimeError("HTTP 429 RESOURCE_EXHAUSTED: daily quota exceeded")
            )
            self.assertTrue(llm_service._provedor_em_cooldown("Gemini"))
            self.assertFalse(llm_service._provedor_em_cooldown("Groq"))
        llm_service._PROVEDOR_COOLDOWNS.clear()

    def test_any_groq_429_is_cooled_down_even_when_tpm_detail_is_truncated(self):
        llm_service._PROVEDOR_COOLDOWNS.clear()
        with patch.object(llm_service.time, "monotonic", return_value=100):
            llm_service._registrar_falha_provedor(
                "Groq", RuntimeError("HTTP 429: Limit 8000, Used 4777, Req")
            )
            self.assertTrue(llm_service._provedor_em_cooldown("Groq"))
            self.assertFalse(llm_service._erro_transitorio(
                RuntimeError("HTTP 429: Limit 8000, Used 4777, Req")
            ))
        llm_service._PROVEDOR_COOLDOWNS.clear()

    def test_openrouter_daily_free_quota_sets_long_cooldown_from_response_body(self):
        class Response:
            status_code = 429
            text = '{"error":{"message":"Rate limit exceeded: free-models-per-day"}}'
            headers = {}

        class ApiError(Exception):
            response = Response()

        llm_service._PROVEDOR_COOLDOWNS.clear()
        with patch.object(llm_service.time, "monotonic", return_value=200):
            llm_service._registrar_falha_provedor("OpenRouter", ApiError("HTTP 429"))
            self.assertEqual(
                llm_service._PROVEDOR_COOLDOWNS["openrouter"],
                200 + 24 * 60 * 60,
            )
        llm_service._PROVEDOR_COOLDOWNS.clear()

    def test_gemini_retry_delay_is_respected_in_provider_cooldown(self):
        llm_service._PROVEDOR_COOLDOWNS.clear()
        with patch.object(llm_service.time, "monotonic", return_value=300):
            llm_service._registrar_falha_provedor(
                "Gemini",
                RuntimeError('HTTP 429 RESOURCE_EXHAUSTED {"retryDelay":"37061s"}'),
            )
            self.assertEqual(llm_service._PROVEDOR_COOLDOWNS["gemini"], 300 + 37061)
        llm_service._PROVEDOR_COOLDOWNS.clear()

    def test_text_generation_moves_to_next_provider_after_groq_429(self):
        from unittest.mock import Mock

        groq = Mock(side_effect=RuntimeError("HTTP 429: Limit 8000, Used 4777, Req"))
        gemini = Mock(return_value="resposta válida")
        llm_service._PROVEDOR_COOLDOWNS.clear()
        with patch.object(llm_service, "PROVEDORES", [("Groq", groq), ("Gemini", gemini)]):
            resultado = llm_service.gerar_texto("prompt", tentativas_por_provedor=2)
        self.assertEqual(resultado, "resposta válida")
        self.assertEqual(groq.call_count, 1)
        self.assertEqual(gemini.call_count, 1)
        llm_service._PROVEDOR_COOLDOWNS.clear()

    def test_retry_after_header_text_is_respected(self):
        llm_service._PROVEDOR_COOLDOWNS.clear()
        with patch.object(llm_service.time, "monotonic", return_value=500):
            llm_service._registrar_falha_provedor(
                "Groq", RuntimeError("HTTP 429: Rate limit. Retry-After: 23")
            )
            self.assertEqual(llm_service._PROVEDOR_COOLDOWNS["groq"], 523)
        llm_service._PROVEDOR_COOLDOWNS.clear()


    def test_gemini_per_day_quota_sets_long_cooldown(self):
        llm_service._PROVEDOR_COOLDOWNS.clear()
        with patch.object(llm_service.time, "monotonic", return_value=700):
            llm_service._registrar_falha_provedor(
                "Gemini",
                RuntimeError(
                    "HTTP 429 RESOURCE_EXHAUSTED: GenerateRequestsPerDayPerProjectPerModel-FreeTier"
                ),
            )
            self.assertEqual(
                llm_service._PROVEDOR_COOLDOWNS["gemini"],
                700 + 24 * 60 * 60,
            )
        llm_service._PROVEDOR_COOLDOWNS.clear()

    def test_groq_token_reset_header_is_respected(self):
        class Response:
            status_code = 429
            text = "TPM limit reached"
            headers = {"x-ratelimit-reset-tokens": "2.5s"}

        class ApiError(Exception):
            response = Response()

        llm_service._PROVEDOR_COOLDOWNS.clear()
        with patch.object(llm_service.time, "monotonic", return_value=800):
            llm_service._registrar_falha_provedor("Groq", ApiError("HTTP 429"))
            self.assertEqual(llm_service._PROVEDOR_COOLDOWNS["groq"], 803)
        llm_service._PROVEDOR_COOLDOWNS.clear()

    def test_provider_usage_metrics_record_requests_and_prompt_size(self):
        from unittest.mock import Mock

        llm_service._PROVEDOR_COOLDOWNS.clear()
        llm_service._ESTADO_PROVEDORES.clear()
        provider = Mock(return_value="resposta válida")
        with patch.object(llm_service, "PROVEDORES", [("Groq", provider)]):
            self.assertEqual(llm_service.gerar_texto("prompt curto"), "resposta válida")
        estado = llm_service.obter_estado_provedores()["groq"]
        self.assertEqual(estado["requisicoes"], 1)
        self.assertEqual(estado["sucessos"], 1)
        self.assertEqual(estado["falhas"], 0)
        self.assertEqual(estado["caracteres_prompt"], len("prompt curto"))
        llm_service._ESTADO_PROVEDORES.clear()
        llm_service._PROVEDOR_COOLDOWNS.clear()


    def test_loads_persisted_gemini_cooldown_from_neon(self):
        import json

        class Result:
            def fetchall(self):
                return [
                    (
                        "ai_provider_status_gemini",
                        json.dumps({
                            "provider": "gemini",
                            "estado": "cota_excedida",
                            "ultimo_erro": "daily quota",
                            "cooldown_until_epoch": 2000,
                        }),
                    ),
                    (
                        "ai_provider_status_ollama_local",
                        json.dumps({
                            "provider": "ollama local",
                            "estado": "indisponivel",
                            "cooldown_until_epoch": 3000,
                        }),
                    ),
                ]

        class Session:
            def execute(self, *args, **kwargs):
                return Result()
            def close(self):
                return None

        llm_service._PROVEDOR_COOLDOWNS.clear()
        llm_service._ESTADO_PROVEDORES.clear()
        with patch("config.database.SessionLocal", return_value=Session()), patch.object(
            llm_service, "_PERSISTENCIA_COOLDOWNS_CARREGADA", False
        ), patch.object(llm_service.time, "time", return_value=1000), patch.object(
            llm_service.time, "monotonic", return_value=50
        ):
            self.assertTrue(llm_service._provedor_em_cooldown("Gemini"))
            self.assertFalse(llm_service._provedor_em_cooldown("Ollama local"))
            self.assertEqual(llm_service._ESTADO_PROVEDORES["gemini"]["estado"], "cota_excedida")
        llm_service._PROVEDOR_COOLDOWNS.clear()
        llm_service._ESTADO_PROVEDORES.clear()
        llm_service._PERSISTENCIA_COOLDOWNS_CARREGADA = False

    def test_persists_daily_quota_cooldown_to_neon(self):
        import json

        class Session:
            def __init__(self):
                self.sql = ""
                self.params = {}
                self.committed = False
            def execute(self, statement, params):
                self.sql = str(statement)
                self.params = params
            def commit(self):
                self.committed = True
            def rollback(self):
                return None
            def close(self):
                return None

        session = Session()
        llm_service._PROVEDOR_COOLDOWNS.clear()
        with patch("config.database.SessionLocal", return_value=session), patch.object(
            llm_service.time, "time", return_value=1000
        ), patch.object(llm_service.time, "monotonic", return_value=50):
            llm_service._registrar_falha_provedor(
                "Gemini", RuntimeError("HTTP 429 daily quota exceeded?key=secretvalue Bearer token123")
            )

        payload = json.loads(session.params["valor"])
        self.assertEqual(session.params["chave"], "ai_provider_status_gemini")
        self.assertEqual(payload["provider"], "gemini")
        self.assertEqual(payload["estado"], "cota_excedida")
        self.assertEqual(payload["cooldown_until_epoch"], 1000 + 24 * 60 * 60)
        self.assertNotIn("secretvalue", payload["ultimo_erro"])
        self.assertNotIn("token123", payload["ultimo_erro"])
        estado_memoria = llm_service._ESTADO_PROVEDORES["gemini"]["ultimo_erro"]
        self.assertNotIn("secretvalue", estado_memoria)
        self.assertNotIn("token123", estado_memoria)
        self.assertIn("ON CONFLICT", session.sql)
        self.assertTrue(session.committed)
        llm_service._PROVEDOR_COOLDOWNS.clear()


    def test_openrouter_invalid_structured_output_moves_to_next_model_without_same_model_retry(self):
        from unittest.mock import Mock
        import httpx

        response = httpx.Response(
            200,
            json={"choices": [{"message": {"tool_calls": []}}]},
            request=httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions"),
        )
        post = Mock(return_value=response)
        fallback_result = {
            "dados": {"ok": True},
            "provedor": "Ollama local",
            "modelo": "qwen2.5:3b",
            "tempo_ms": 12,
        }
        schema = {
            "type": "object",
            "required": ["ok"],
            "properties": {"ok": {"type": "boolean"}},
            "additionalProperties": False,
        }
        with patch.object(llm_service, "OPENROUTER_KEY", "test-key"), patch.object(
            llm_service, "OPENROUTER_MODEL", "model-one:free"
        ), patch.object(
            llm_service, "OPENROUTER_FALLBACK_MODELS", ["model-two:free"]
        ), patch("httpx.post", post), patch.object(
            llm_service, "_gerar_json_com_provedores_gratuitos",
            return_value=fallback_result,
        ) as fallback:
            resultado = llm_service.gerar_json_com_metadados(
                "prompt", "validar", "descrição", schema, tentativas_por_modelo=2
            )

        self.assertEqual(resultado, fallback_result)
        self.assertEqual(post.call_count, 2)
        fallback.assert_called_once()

    def test_openrouter_429_stops_other_models_and_uses_external_fallback(self):
        from unittest.mock import Mock
        import httpx

        response = httpx.Response(
            429,
            text='{"error":{"message":"free-models-per-day quota exceeded"}}',
            request=httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions"),
        )
        post = Mock(return_value=response)
        fallback_result = {
            "dados": {"ok": True},
            "provedor": "Ollama local",
            "modelo": "qwen2.5:3b",
            "tempo_ms": 12,
        }
        schema = {
            "type": "object",
            "required": ["ok"],
            "properties": {"ok": {"type": "boolean"}},
            "additionalProperties": False,
        }
        with patch.object(llm_service, "OPENROUTER_KEY", "test-key"), patch.object(
            llm_service, "OPENROUTER_MODEL", "model-one:free"
        ), patch.object(
            llm_service, "OPENROUTER_FALLBACK_MODELS", ["model-two:free"]
        ), patch("httpx.post", post), patch.object(
            llm_service, "_gerar_json_com_provedores_gratuitos",
            return_value=fallback_result,
        ) as fallback:
            resultado = llm_service.gerar_json_com_metadados(
                "prompt", "validar", "descrição", schema, tentativas_por_modelo=2
            )

        self.assertEqual(resultado, fallback_result)
        self.assertEqual(post.call_count, 1)
        fallback.assert_called_once()


    def test_ollama_cooldown_is_local_to_ephemeral_workflow(self):
        with patch.object(llm_service, "_persistir_cooldown_provedor") as persist, patch.object(
            llm_service.time, "monotonic", return_value=50
        ):
            llm_service._registrar_falha_provedor(
                "Ollama local", RuntimeError("connection refused")
            )

        self.assertEqual(llm_service._PROVEDOR_COOLDOWNS["ollama local"], 50 + 5 * 60)
        persist.assert_not_called()


    def test_invalid_json_moves_to_next_free_provider_without_retrying_same_one(self):
        from unittest.mock import Mock

        groq = Mock(return_value="resposta sem JSON")
        ollama = Mock(return_value='{"ok": true}')
        schema = {
            "type": "object",
            "required": ["ok"],
            "properties": {"ok": {"type": "boolean"}},
            "additionalProperties": False,
        }
        with patch.object(
            llm_service, "PROVEDORES", [("Groq", groq), ("Ollama local", ollama)]
        ), patch.object(llm_service, "GROQ_KEY", "test-key"), patch.object(
            llm_service, "GEMINI_KEY", ""
        ):
            resultado = llm_service._gerar_json_com_provedores_gratuitos(
                "prompt", "validar", "descrição", schema,
                tentativas_por_modelo=2, erros_anteriores=[],
            )

        self.assertEqual(resultado["dados"], {"ok": True})
        self.assertEqual(resultado["provedor"], "Ollama local")
        groq.assert_called_once()
        ollama.assert_called_once()


    def test_malformed_article_output_moves_to_next_provider_without_retry(self):
        from unittest.mock import Mock

        groq = Mock(return_value="resposta sem título nem corpo")
        ollama = Mock(return_value=(
            "TITULO: Artigo de teste\n"
            "RESUMO: Resumo factual.\n"
            "TEMPO_LEITURA: 3 min\n"
            "===CORPO===\n"
            "Conteúdo técnico validado para o teste."
        ))
        with patch.object(
            llm_service, "PROVEDORES", [("Groq", groq), ("Ollama local", ollama)]
        ), patch.object(llm_service, "GROQ_KEY", "test-key"), patch.object(
            llm_service, "GEMINI_KEY", ""
        ), patch.object(
            llm_service, "_registrar_sucesso_provedor"
        ) as sucesso, patch.object(
            llm_service, "_registrar_falha_provedor"
        ) as falha:
            artigo = llm_service.gerar_artigo(
                "Tema de teste", "Tecnologia", tentativas_por_provedor=2
            )

        self.assertEqual(artigo["titulo"], "Artigo de teste")
        self.assertEqual(artigo["provedor"], "Ollama local")
        groq.assert_called_once()
        ollama.assert_called_once()
        falha.assert_called_once()
        sucesso.assert_called_once_with("Ollama local")


if __name__ == "__main__":
    unittest.main()
