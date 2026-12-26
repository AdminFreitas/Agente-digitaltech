"""Regressões do contrato estruturado do verificador factual compartilhado."""
import ast
import unittest
from pathlib import Path
from unittest.mock import patch

from agents import revisor
from services import llm_service


SCHEMA = {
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


class OllamaStructuredOutputTests(unittest.TestCase):
    @patch("httpx.post")
    def test_ollama_receives_native_json_schema(self, post):
        post.return_value.json.return_value = {
            "message": {
                "content": (
                    '{"afirmacoes":[{"texto":"A organização publicou a nota.",'
                    '"suportada":true,"fonte":"https://example.com/fonte","motivo":""}]}'
                )
            },
            "eval_count": 45,
        }
        post.return_value.raise_for_status.return_value = None

        texto = llm_service._tentar_ollama_json("Verifique a nota.", SCHEMA)

        self.assertIn('"afirmacoes"', texto)
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["format"], SCHEMA)
        self.assertFalse(payload["stream"])
        self.assertEqual(payload["options"]["temperature"], 0.1)

    def test_schema_rejects_missing_afirmacoes(self):
        with self.assertRaisesRegex(ValueError, "afirmacoes"):
            llm_service._validar_schema_json({}, SCHEMA)

    def test_schema_rejects_empty_afirmacoes(self):
        with self.assertRaisesRegex(ValueError, "pelo menos 1"):
            llm_service._validar_schema_json({"afirmacoes": []}, SCHEMA)

    def test_schema_rejects_missing_required_item_field(self):
        with self.assertRaisesRegex(ValueError, "sem campos obrigatórios"):
            llm_service._validar_schema_json(
                {"afirmacoes": [{"texto": "A nota saiu."}]}, SCHEMA
            )


class SharedVerifierFailClosedTests(unittest.TestCase):
    def test_structured_failure_does_not_fall_back_to_free_text(self):
        with (
            patch.object(
                revisor,
                "gerar_json_com_metadados",
                side_effect=RuntimeError("429 quota exceeded"),
            ),
            patch.object(revisor, "gerar_texto") as texto_livre,
        ):
            with self.assertRaisesRegex(RuntimeError, "429"):
                revisor._gerar_resposta_verificacao("prompt")
        texto_livre.assert_not_called()

    def test_articles_and_news_both_use_shared_reviewer(self):
        raiz = Path(__file__).resolve().parents[1]
        for relativo in ("pipeline/gerar_artigos.py", "pipeline/gerar_noticias.py"):
            arvore = ast.parse((raiz / relativo).read_text(encoding="utf-8"))
            chamadas = {
                no.func.attr
                for no in ast.walk(arvore)
                if isinstance(no, ast.Call)
                and isinstance(no.func, ast.Attribute)
                and isinstance(no.func.value, ast.Name)
                and no.func.value.id == "revisor"
            }
            self.assertTrue(
                {"revisar_artigo", "verificar_artigo"} & chamadas,
                f"{relativo} deixou de usar o verificador compartilhado",
            )

    def test_verification_returns_error_when_structured_provider_fails(self):
        artigo = {
            "titulo": "Teste factual",
            "conteudo_markdown": "A organização publicou uma nota.",
            "evidencias": [{
                "url": "https://example.com/fonte",
                "fonte_extraida": True,
                "conteudo_fonte": "Conteúdo da fonte para teste.",
            }],
        }
        with patch.object(
            revisor,
            "gerar_json_com_metadados",
            side_effect=RuntimeError("429 quota exceeded"),
        ):
            resultado = revisor.verificar_artigo(artigo)

        self.assertEqual(resultado["estado"], "erro")
        self.assertEqual(resultado["erro"], "servico_verificacao_indisponivel")
        self.assertEqual(resultado["afirmacoes"], [])


if __name__ == "__main__":
    unittest.main()
