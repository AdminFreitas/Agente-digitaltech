import unittest
from unittest.mock import patch

from scripts.reprocessar_rascunhos_radar import (
    _mesclar_evidencias,
    _pesquisar_fontes_com_retry,
)


class RadarReprocessingEvidenceTests(unittest.TestCase):
    def test_fresh_extraction_replaces_stale_evidence_for_same_url(self):
        url = "https://github.com/acme/project"
        antiga = {
            "url": url,
            "source_type": "github",
            "fonte_extraida": False,
            "conteudo_fonte": "",
        }
        nova = {
            "url": url,
            "url_canonica_fonte": url,
            "source_type": "github",
            "source_role": "primaria",
            "fonte_extraida": True,
            "conteudo_fonte": "README oficial extraído com documentação suficiente para validar o projeto.",
        }

        resultado = _mesclar_evidencias([antiga], [nova])

        self.assertEqual(len(resultado), 1)
        self.assertTrue(resultado[0]["fonte_extraida"])
        self.assertEqual(resultado[0]["source_role"], "primaria")

    def test_visual_attachments_are_preserved_and_deduplicated(self):
        imagem = {
            "tipo": "imagem_item_visual",
            "imagem_url": "https://images.example.org/project.jpg",
        }

        resultado = _mesclar_evidencias([imagem], [imagem])

        self.assertEqual(resultado, [imagem])

    def test_research_retries_until_primary_and_independent_sources_are_found(self):
        primaria = {
            "url": "https://github.com/acme/project",
            "source_role": "primary",
            "fonte_extraida": True,
            "conteudo_fonte": "README oficial documenta os componentes, requisitos técnicos e etapas de instalação do projeto com detalhes suficientes para reprodução.",
            "titulo_fonte": "Projeto técnico",
        }
        independente = {
            "url": "https://reuters.com/technology/project",
            "source_role": "independent",
            "fonte_extraida": True,
            "conteudo_fonte": "Reportagem independente confirma o anúncio, descreve os fatos observados e apresenta declarações de fontes externas sem republicar o texto original.",
            "titulo_fonte": "Cobertura independente",
        }
        with patch(
            "scripts.reprocessar_rascunhos_radar._descobrir_e_extrair_fontes",
            side_effect=[([], ["nenhuma fonte nova"]), ([independente], [])],
        ) as pesquisa, patch("scripts.reprocessar_rascunhos_radar.time.sleep"):
            evidencias, fontes, erros, tentativas = _pesquisar_fontes_com_retry(
                "projeto de tecnologia", [primaria], max_tentativas=3
            )

        self.assertTrue(fontes["aprovada"], fontes)
        self.assertEqual(tentativas, 2)
        self.assertEqual(pesquisa.call_count, 2)
        self.assertIn("nenhuma fonte nova", erros)
        self.assertEqual(len(evidencias), 2)

    def test_research_retry_has_a_hard_limit_and_keeps_publication_blocked(self):
        primaria = {
            "url": "https://github.com/acme/project",
            "source_role": "primary",
            "fonte_extraida": True,
            "conteudo_fonte": "README oficial documenta os componentes e requisitos técnicos do projeto.",
        }
        with patch(
            "scripts.reprocessar_rascunhos_radar._descobrir_e_extrair_fontes",
            return_value=([], ["fontes insuficientes"]),
        ) as pesquisa, patch("scripts.reprocessar_rascunhos_radar.time.sleep"):
            evidencias, fontes, erros, tentativas = _pesquisar_fontes_com_retry(
                "projeto sem confirmação independente", [primaria], max_tentativas=3
            )

        self.assertFalse(fontes["aprovada"])
        self.assertEqual(tentativas, 3)
        self.assertEqual(pesquisa.call_count, 3)
        self.assertTrue(erros)


if __name__ == "__main__":
    unittest.main()
