import unittest
from unittest.mock import patch

from services import llm_service


class LLMProviderExclusionTests(unittest.TestCase):
    def test_excluded_provider_is_skipped_during_recovery(self):
        provedores = [
            ("groq", lambda prompt: "invalid"),
            ("openrouter", lambda prompt: "valid"),
            ("gemini", lambda prompt: "later"),
        ]
        with patch.object(llm_service, "PROVEDORES", provedores):
            result = llm_service.gerar_texto_com_metadados(
                "prompt",
                tentativas_por_provedor=1,
                provedores_excluidos={"groq"},
            )
        self.assertEqual(result["texto"], "valid")
        self.assertEqual(result["provedor"], "openrouter")

    def test_all_excluded_providers_raise_explicit_error(self):
        with patch.object(llm_service, "PROVEDORES", [("groq", lambda prompt: "ok")]):
            with self.assertRaisesRegex(RuntimeError, "Nenhum provedor"):
                llm_service.gerar_texto_com_metadados(
                    "prompt",
                    provedores_excluidos={"groq"},
                )


if __name__ == "__main__":
    unittest.main()
