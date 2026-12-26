from datetime import datetime, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from agents import pesquisador
from pipeline.gerar_radar import (
    _montar_contexto_pesquisa_sinais,
    _pesquisar_fontes_com_retry,
)


class RadarResearchQueryTests(unittest.TestCase):
    def setUp(self):
        self.sinais = [
            SimpleNamespace(
                title="Hardik-K12/AI-Projects",
                summary="A collection of generative AI evaluation tools and agent workflows.",
                raw={
                    "full_name": "Hardik-K12/AI-Projects",
                    "metadata": {
                        "description": "Generative AI evaluation and agent orchestration",
                        "language": "Python",
                        "topics": ["generative-ai", "agents", "evaluation"],
                    },
                },
                metrics={"language": "Python", "topics": ["generative-ai", "agents"]},
            ),
            SimpleNamespace(
                title="ansvisor/ansvisor",
                summary="Open source tools for testing and observing AI applications.",
                raw={
                    "full_name": "ansvisor/ansvisor",
                    "metadata": {
                        "description": "Testing and observability for AI applications",
                        "language": "TypeScript",
                        "topics": ["ai", "testing"],
                    },
                },
                metrics={"language": "TypeScript"},
            ),
            SimpleNamespace(
                title="SSFSKIM/Palladion",
                summary="An agent framework for orchestrating generative AI tasks.",
                raw={
                    "full_name": "SSFSKIM/Palladion",
                    "metadata": {
                        "description": "Agent framework and generative AI task orchestration",
                        "language": "Python",
                        "topics": ["agents", "generative-ai"],
                    },
                },
                metrics={"language": "Python"},
            ),
        ]

    def test_context_uses_descriptions_and_technology_not_repository_names(self):
        contexto = _montar_contexto_pesquisa_sinais(self.sinais)

        self.assertIn("generative AI evaluation", contexto)
        self.assertIn("Python", contexto)
        self.assertIn("TypeScript", contexto)
        self.assertIn("agents", contexto)
        for identificador in ("Hardik-K12/AI-Projects", "ansvisor/ansvisor", "SSFSKIM/Palladion"):
            self.assertNotIn(identificador, contexto)

    def test_retry_sends_clean_theme_and_separate_context(self):
        validacao = {
            "aprovada": False,
            "problemas": ["fontes_independentes_insuficientes"],
            "dominios": [],
            "total_grupos_independentes": 0,
        }
        with (
            patch("pipeline.gerar_radar.avaliar_fontes_independentes", return_value=validacao),
            patch(
                "pipeline.gerar_radar.pesquisador._descobrir_e_extrair_fontes",
                return_value=([], []),
            ) as descobrir,
        ):
            _pesquisar_fontes_com_retry(
                "generative ai",
                self.sinais,
                [],
                max_tentativas=1,
            )

        descobrir.assert_called_once()
        args, kwargs = descobrir.call_args
        self.assertEqual(args[0], "generative ai")
        self.assertEqual(kwargs["max_fontes"], 6)
        contexto = kwargs["contexto_pesquisa"]
        self.assertIn("Python", contexto)
        for identificador in ("Hardik-K12/AI-Projects", "ansvisor/ansvisor", "SSFSKIM/Palladion"):
            self.assertNotIn(identificador, contexto)

    def test_contextual_query_keeps_topic_and_excludes_repository_identifiers(self):
        contexto = _montar_contexto_pesquisa_sinais(self.sinais)
        consulta = pesquisador._montar_consulta_contextual("generative ai", contexto)

        self.assertIn('"generative ai"', consulta)
        self.assertIn("Python", consulta)
        for identificador in ("Hardik-K12/AI-Projects", "ansvisor/ansvisor", "SSFSKIM/Palladion"):
            self.assertNotIn(identificador, consulta)

    def test_empty_context_does_not_create_an_extra_query(self):
        self.assertEqual(pesquisador._montar_consulta_contextual("generative ai", ""), "")


if __name__ == "__main__":
    unittest.main()
