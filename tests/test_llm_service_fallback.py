import unittest
from unittest.mock import patch

from services import llm_service


class StructuredLlmFallbackTests(unittest.TestCase):
    def test_gemini_flash_is_tried_after_ollama_returns_invalid_schema(self):
        schema = {
            "type": "object",
            "properties": {
                "afirmacoes": {
                    "type": "array",
                    "minItems": 1,
                    "items": {
                        "type": "object",
                        "properties": {
                            "texto": {"type": "string", "minLength": 1},
                            "suportada": {"type": "boolean"},
                            "fonte": {"type": "string"},
                            "motivo": {"type": "string"},
                        },
                        "required": ["texto", "suportada", "fonte", "motivo"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["afirmacoes"],
            "additionalProperties": False,
        }
        chamadas = {"ollama": 0, "gemini": 0}

        def ollama_invalido(_prompt, _schema):
            chamadas["ollama"] += 1
            return '{"afirmacoes": []}'

        def gemini_valido(_prompt):
            chamadas["gemini"] += 1
            return (
                '{"afirmacoes": [{"texto": "A empresa publicou o anúncio.", '
                '"suportada": true, "fonte": "https://example.com/fonte", "motivo": ""}]}'
            )

        with (
            patch.object(
                llm_service, "PROVEDORES",
                [("Ollama local", lambda _prompt: "não usado"), ("Gemini Flash", gemini_valido)],
            ),
            patch.object(llm_service, "_tentar_ollama_json", side_effect=ollama_invalido),
            patch.object(llm_service, "GEMINI_KEY", "test-key"),
            patch.object(llm_service, "GROQ_KEY", None),
            patch.object(llm_service, "_provedor_em_cooldown", return_value=False),
            patch.object(llm_service, "_registrar_falha_provedor"),
            patch.object(llm_service, "_erro_limite_provedor", return_value=False),
        ):
            resultado = llm_service._gerar_json_com_provedores_gratuitos(
                prompt="Verifique a afirmação.",
                nome_funcao="verificar_afirmacoes_factuais",
                descricao_funcao="Valida afirmações.",
                schema=schema,
                tentativas_por_modelo=1,
                erros_anteriores=[],
            )

        self.assertEqual(chamadas, {"ollama": 1, "gemini": 1})
        self.assertEqual(resultado["provedor"], "Gemini Flash")
        self.assertTrue(resultado["dados"]["afirmacoes"][0]["suportada"])


class ProviderQuotaCooldownTests(unittest.TestCase):
    def tearDown(self):
        llm_service._PROVEDOR_COOLDOWNS.clear()

    def test_groq_tpd_limit_uses_daily_cooldown(self):
        llm_service._PROVEDOR_COOLDOWNS.clear()
        with patch.object(llm_service.time, "monotonic", return_value=1000.0):
            erro = RuntimeError(
                "HTTP 429: Rate limit reached for model on tokens per day (TPD)"
            )

            llm_service._registrar_falha_provedor("Groq", erro)

            self.assertEqual(
                llm_service._PROVEDOR_COOLDOWNS["groq"],
                1000.0 + 24 * 60 * 60,
            )
            self.assertTrue(llm_service._erro_limite_provedor(erro))
            self.assertFalse(llm_service._erro_transitorio(erro))

    def test_groq_retry_after_overrides_default_daily_cooldown(self):
        llm_service._PROVEDOR_COOLDOWNS.clear()

        class Response:
            headers = {"Retry-After": "180"}
            text = "tokens per day (TPD)"

        class QuotaError(Exception):
            response = Response()

        with patch.object(llm_service.time, "monotonic", return_value=2000.0):
            llm_service._registrar_falha_provedor("Groq", QuotaError("HTTP 429"))

            self.assertEqual(
                llm_service._PROVEDOR_COOLDOWNS["groq"],
                2180.0,
            )


    def test_structured_groq_fallback_uses_low_temperature(self):
        schema = {
            "type": "object",
            "properties": {"resultado": {"type": "string"}},
            "required": ["resultado"],
            "additionalProperties": False,
        }
        resposta = {
            "choices": [{
                "message": {
                    "content": '{"resultado":"validado"}'
                }
            }]
        }

        with (
            patch.object(llm_service, "PROVEDORES", [("Groq", llm_service._tentar_groq)]),
            patch.object(llm_service, "GROQ_KEY", "test-key"),
            patch.object(llm_service, "_provedor_em_cooldown", return_value=False),
            patch("httpx.post") as post,
        ):
            post.return_value.raise_for_status.return_value = None
            post.return_value.json.return_value = resposta

            resultado = llm_service._gerar_json_com_provedores_gratuitos(
                prompt="Verifique a afirmação.",
                nome_funcao="verificar",
                descricao_funcao="Validação factual.",
                schema=schema,
                tentativas_por_modelo=1,
                erros_anteriores=[],
            )

        self.assertEqual(resultado["dados"], {"resultado": "validado"})
        self.assertEqual(post.call_args.kwargs["json"]["temperature"], 0.1)


if __name__ == "__main__":
    unittest.main()
