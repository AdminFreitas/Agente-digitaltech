import json
import unittest
import httpx
from unittest.mock import MagicMock, patch

from services import llm_service


def _resposta_tool(modelo, argumentos=None, chamadas=True):
    resposta = MagicMock()
    resposta.raise_for_status.return_value = None
    tool_calls = []
    if chamadas:
        tool_calls = [{
            "type": "function",
            "function": {
                "name": "registrar_briefing_investigativo",
                "arguments": json.dumps(argumentos or {"pergunta_principal": "Pergunta"}),
            },
        }]
    resposta.json.return_value = {
        "model": modelo,
        "choices": [{"message": {"tool_calls": tool_calls}}],
    }
    return resposta


class OpenRouterStructuredOutputTests(unittest.TestCase):
    def setUp(self):
        llm_service._PROVEDOR_COOLDOWNS.clear()
        self.schema = {
            "type": "object",
            "properties": {"pergunta_principal": {"type": "string"}},
            "required": ["pergunta_principal"],
            "additionalProperties": False,
        }

    @patch.object(llm_service, "OPENROUTER_KEY", "test-key")
    @patch.object(llm_service, "OPENROUTER_MODEL", "nvidia/nemotron-3.5-lightning:free")
    @patch.object(llm_service, "OPENROUTER_FALLBACK_MODELS", [])
    @patch("httpx.post")
    def test_tool_call_retorna_argumentos_json_validos(self, post):
        esperado = {"pergunta_principal": "Como auditar uma superfície exposta?"}
        post.return_value = _resposta_tool(
            "nvidia/nemotron-3.5-lightning:free",
            esperado,
        )

        resultado = llm_service.gerar_json_com_metadados(
            prompt="Use as evidências fornecidas.",
            nome_funcao="registrar_briefing_investigativo",
            descricao_funcao="Retorne o briefing.",
            schema=self.schema,
        )

        self.assertEqual(resultado["dados"], esperado)
        self.assertEqual(resultado["provedor"], "OpenRouter")
        self.assertEqual(post.call_args.args[0], "https://openrouter.ai/api/v1/chat/completions")
        payload = post.call_args.kwargs["json"]
        self.assertIn("tools", payload)
        self.assertIn("tool_choice", payload)
        self.assertNotIn("response_format", payload)
        self.assertTrue(payload["provider"]["require_parameters"])
        self.assertTrue(payload["model"].endswith(":free"))

    @patch.object(llm_service, "OPENROUTER_KEY", "test-key")
    @patch.object(llm_service, "OPENROUTER_MODEL", "modelo-pago")
    @patch.object(llm_service, "OPENROUTER_FALLBACK_MODELS", [])
    @patch.object(llm_service, "PROVEDORES", [])
    @patch("httpx.post")
    def test_recusa_modelo_pago_sem_fazer_requisicao(self, post):
        with self.assertRaisesRegex(RuntimeError, "Nenhum provedor gratuito"):
            llm_service.gerar_json_com_metadados(
                prompt="prompt",
                nome_funcao="registrar_briefing_investigativo",
                descricao_funcao="Retorne o briefing.",
                schema=self.schema,
            )
        post.assert_not_called()

    def test_usa_groq_quando_openrouter_nao_tem_chave(self):
        esperado = {"pergunta_principal": "Como validar uma fonte primária?"}
        with patch.object(llm_service, "OPENROUTER_KEY", None), patch.object(
            llm_service, "GROQ_KEY", "test-groq-key"
        ), patch.object(
            llm_service, "PROVEDORES", [("Groq", lambda _: json.dumps(esperado))]
        ), patch("httpx.post") as post:
            resultado = llm_service.gerar_json_com_metadados(
                prompt="Use as evidências fornecidas.",
                nome_funcao="registrar_briefing_investigativo",
                descricao_funcao="Retorne o briefing.",
                schema=self.schema,
                tentativas_por_modelo=1,
            )

        self.assertEqual(resultado["dados"], esperado)
        self.assertEqual(resultado["provedor"], "Groq")
        post.assert_not_called()

    @patch.object(llm_service, "OPENROUTER_KEY", "test-key")
    @patch.object(llm_service, "OPENROUTER_MODEL", "nvidia/nemotron-3.5-lightning:free")
    @patch.object(llm_service, "OPENROUTER_FALLBACK_MODELS", [])
    def test_faz_fallback_para_groq_quando_openrouter_retorna_429(self):
        esperado = {"pergunta_principal": "Como confirmar uma atualização técnica?"}
        request = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
        response = httpx.Response(429, request=request, text="free daily limit")
        erro = httpx.HTTPStatusError("HTTP 429", request=request, response=response)

        with patch("httpx.post", side_effect=erro), patch.object(
            llm_service, "GROQ_KEY", "test-groq-key"
        ), patch.object(
            llm_service, "PROVEDORES", [("Groq", lambda _: json.dumps(esperado))]
        ):
            resultado = llm_service.gerar_json_com_metadados(
                prompt="Use as evidências fornecidas.",
                nome_funcao="registrar_briefing_investigativo",
                descricao_funcao="Retorne o briefing.",
                schema=self.schema,
                tentativas_por_modelo=1,
            )

        self.assertEqual(resultado["dados"], esperado)
        self.assertEqual(resultado["provedor"], "Groq")

    def test_rejeita_json_do_fallback_que_nao_respeita_schema(self):
        with patch.object(llm_service, "OPENROUTER_KEY", None), patch.object(
            llm_service, "GEMINI_KEY", "test-gemini-key"
        ), patch.object(
            llm_service, "PROVEDORES", [("Gemini", lambda _: '{"campo_extra":"x"}')]
        ):
            with self.assertRaisesRegex(RuntimeError, "pergunta_principal"):
                llm_service.gerar_json_com_metadados(
                    prompt="Use as evidências fornecidas.",
                    nome_funcao="registrar_briefing_investigativo",
                    descricao_funcao="Retorne o briefing.",
                    schema=self.schema,
                    tentativas_por_modelo=1,
                )

    @patch.object(llm_service, "OPENROUTER_KEY", "test-key")
    @patch.object(llm_service, "OPENROUTER_MODEL", "nvidia/nemotron-3.5-lightning:free")
    @patch.object(llm_service, "OPENROUTER_FALLBACK_MODELS", ["google/gemma-4-26b-a4b-it:free"])
    @patch("httpx.post")
    def test_resposta_sem_tool_call_tenta_proximo_modelo_gratuito(self, post):
        esperado = {"pergunta_principal": "Como verificar um domínio com fontes públicas?"}
        post.side_effect = [
            _resposta_tool("nvidia/nemotron-3.5-lightning:free", chamadas=False),
            _resposta_tool("google/gemma-4-26b-a4b-it:free", esperado),
        ]

        resultado = llm_service.gerar_json_com_metadados(
            prompt="Use as evidências fornecidas.",
            nome_funcao="registrar_briefing_investigativo",
            descricao_funcao="Retorne o briefing.",
            schema=self.schema,
        )

        self.assertEqual(resultado["dados"], esperado)
        self.assertEqual(post.call_count, 2)
        self.assertEqual(post.call_args_list[1].kwargs["json"]["model"], "google/gemma-4-26b-a4b-it:free")

    @patch.object(llm_service, "OPENROUTER_KEY", "test-key")
    @patch.object(llm_service, "OPENROUTER_MODEL", "nvidia/nemotron-3.5-lightning:free")
    @patch.object(
        llm_service, "OPENROUTER_FALLBACK_MODELS",
        ["google/gemma-4-26b-a4b-it:free"],
    )
    @patch.object(llm_service, "_aguardar_retry")
    @patch("httpx.post")
    def test_upstream_429_skips_openrouter_and_uses_external_fallback(self, post, aguardar_retry):
        esperado = {"pergunta_principal": "Como validar uma fonte primária?"}
        requisicao = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
        resposta_429 = httpx.Response(
            429,
            request=requisicao,
            text='{"error":{"message":"temporarily rate-limited upstream"}}',
        )
        post.side_effect = [
            resposta_429,
            _resposta_tool("google/gemma-4-26b-a4b-it:free", esperado),
        ]

        fallback_result = {
            "dados": esperado,
            "provedor": "Ollama local",
            "modelo": "qwen2.5:3b",
            "tempo_ms": 12,
        }
        with patch.object(
            llm_service, "_gerar_json_com_provedores_gratuitos",
            return_value=fallback_result,
        ) as fallback:
            resultado = llm_service.gerar_json_com_metadados(
                prompt="Use as evidências fornecidas.",
                nome_funcao="registrar_briefing_investigativo",
                descricao_funcao="Retorne o briefing.",
                schema=self.schema,
            )

        self.assertEqual(resultado, fallback_result)
        self.assertEqual(post.call_count, 1)
        fallback.assert_called_once()
        aguardar_retry.assert_not_called()


if __name__ == "__main__":
    unittest.main()
