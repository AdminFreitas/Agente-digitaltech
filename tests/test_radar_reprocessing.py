import unittest
from unittest.mock import patch

from scripts.reprocessar_rascunhos_radar import (
    _mesclar_evidencias,
    _pesquisar_fontes_com_retry,
    _reclassificar_evidencias_registradas,
    _sinais_das_fontes_registradas,
    _remover_anexos_visuais_antigos,
    _consulta_pesquisa_registro,
    _verificacao_base_reprocessamento,\n    _titulo_fonte_legacy,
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
            "autor": "Reuters Staff",
        }
        independente2 = {
            "url": "https://apnews.com/article/project",
            "source_role": "independent",
            "fonte_extraida": True,
            "conteudo_fonte": "Segunda reportagem independente confirma os fatos por apuração própria e apresenta contexto adicional sem republicar a primeira cobertura.",
            "titulo_fonte": "Segunda cobertura independente",
            "autor": "AP News Staff",
        }
        with patch(
            "scripts.reprocessar_rascunhos_radar._descobrir_e_extrair_fontes",
            side_effect=[([], ["nenhuma fonte nova"]), ([independente, independente2], [])],
        ) as pesquisa, patch("scripts.reprocessar_rascunhos_radar.time.sleep"):
            evidencias, fontes, erros, tentativas = _pesquisar_fontes_com_retry(
                "projeto de tecnologia", [primaria], max_tentativas=3
            )

        self.assertTrue(fontes["aprovada"], fontes)
        self.assertEqual(tentativas, 2)
        self.assertEqual(pesquisa.call_count, 2)
        self.assertIn("nenhuma fonte nova", erros)
        self.assertEqual(len(evidencias), 3)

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

    def test_legacy_unclassified_sources_are_reclassified_with_current_domain_rules(self):
        from datetime import datetime, timezone

        registro = {
            "id": 2,
            "topic": "Agentes de IA e ferramentas de desenvolvimento",
            "evidencias": [
                {"url": "https://github.blog/ai-and-ml/example", "source_type": "rss", "source_role": "unclassified"},
                {"url": "https://www.thoughtworks.com/insights/example", "source_type": "rss", "source_role": "unclassified"},
                {"url": "https://anmolkabra.com/blog/example", "source_type": "rss", "source_role": "unclassified"},
                {"url": "https://projectzero.google/2026/example.html", "source_type": "rss", "source_role": "unclassified"},
                {"url": "https://docs.nestjs.com/providers", "source_type": "rss", "source_role": "unclassified"},
                {"url": "https://example.org/research", "source_type": "rss", "source_role": "unclassified"},
            ],
        }
        sinais = _sinais_das_fontes_registradas(registro, datetime.now(timezone.utc))
        papeis = {sinal.source_url: sinal.raw["source_role"] for sinal in sinais}

        self.assertEqual(papeis["https://github.blog/ai-and-ml/example"], "primary")
        self.assertEqual(papeis["https://www.thoughtworks.com/insights/example"], "independent")
        self.assertEqual(papeis["https://anmolkabra.com/blog/example"], "independent")
        self.assertEqual(papeis["https://projectzero.google/2026/example.html"], "independent")
        self.assertEqual(papeis["https://docs.nestjs.com/providers"], "primary")
        self.assertEqual(papeis["https://example.org/research"], "unclassified")

    def test_source_gate_reclassifies_legacy_evidence_before_evaluation(self):
        texto = "Documentação técnica detalhada e verificável. " * 20
        evidencias = [
            {
                "url": "https://github.blog/2026/ai/example",
                "titulo_fonte": "GitHub Blog — AI",
                "fonte": "GitHub Blog",
                "source_type": "rss",
                "source_role": "unclassified",
                "fonte_extraida": True,
                "conteudo_fonte": texto,
                "autor": "GitHub Editorial",
            },
            {
                "url": "https://www.thoughtworks.com/insights/blog/example",
                "titulo_fonte": "Thoughtworks — AI engineering",
                "fonte": "Thoughtworks",
                "source_type": "rss",
                "source_role": "unclassified",
                "fonte_extraida": True,
                "conteudo_fonte": texto + " Evidência independente com metodologia e contexto próprios.",
                "autor": "Thoughtworks Research",
            },
            {
                "url": "https://anmolkabra.com/blog/research/example",
                "titulo_fonte": "Anmol Kabra — Research",
                "fonte": "Anmol Kabra",
                "source_type": "rss",
                "source_role": "unclassified",
                "fonte_extraida": True,
                "conteudo_fonte": texto + " Pesquisa independente com experimento e resultados próprios.",
                "autor": "Anmol Kabra",
            },
        ]
        with patch(
            "scripts.reprocessar_rascunhos_radar._descobrir_e_extrair_fontes",
            return_value=([], []),
        ):
            resultado, validacao, erros, tentativas = _pesquisar_fontes_com_retry(
                "Agentes de IA e desenvolvimento", evidencias, max_tentativas=1
            )

        self.assertEqual(resultado[0]["source_role"], "primary")
        self.assertEqual(resultado[1]["source_role"], "independent")
        self.assertEqual(resultado[2]["source_role"], "independent")
        self.assertTrue(validacao["aprovada"])
        self.assertEqual(tentativas, 0)
        self.assertEqual(erros, [])


    def test_legacy_url_only_source_does_not_inherit_update_title(self):
        from datetime import datetime, timezone

        registro = {
            "title": "pyWhat: ferramenta para identificar formatos de arquivos",
            "topic": "cybersecurity",
            "fontes": ["https://example.org/unrelated-project/release-notes"],
        }
        sinais = _sinais_das_fontes_registradas(registro, datetime.now(timezone.utc))
        self.assertEqual(len(sinais), 1)
        self.assertNotIn("pyWhat", sinais[0].title)
        self.assertEqual(sinais[0].title, "release notes")

    def test_legacy_url_title_uses_host_when_path_is_empty(self):
        self.assertEqual(_titulo_fonte_legacy("https://example.org/"), "example.org")

    def test_reprocessing_preserves_original_source_role_metadata(self):
        agora = __import__("datetime").datetime(2026, 12, 24, tzinfo=__import__("datetime").timezone.utc)
        registro = {
            "id": 6,
            "topic": "Projeto técnico",
            "evidencias": [{
                "url": "https://docs.vendor.example/project",
                "source_type": "official",
                "source_role": "primary",
                "titulo_fonte": "Documentação oficial",
                "fonte_extraida": True,
                "conteudo_fonte": "Documentação oficial do projeto com detalhes técnicos suficientes.",
            }],
        }

        sinais = _sinais_das_fontes_registradas(registro, agora)

        self.assertEqual(len(sinais), 1)
        self.assertEqual(sinais[0].source_type, "official")
        self.assertEqual(sinais[0].raw["source_role"], "primary")

    def test_reprocessing_does_not_reuse_stale_visual_validation(self):
        registro = {
            "verificacao_factual": {
                "estado_visual": "reprovado",
                "erro_visual": "erro antigo de Openverse",
                "validacao_fontes": {"aprovada": False},
                "revisao_anterior": "preservada",
            }
        }
        base = _verificacao_base_reprocessamento(registro)
        self.assertNotIn("estado_visual", base)
        self.assertNotIn("erro_visual", base)
        self.assertEqual(base["validacao_fontes"], {"aprovada": False})
        self.assertEqual(base["revisao_anterior"], "preservada")

    def test_old_visual_attachments_are_removed_before_reprocessing(self):
        evidencias = [
            {"tipo": "fonte", "url": "https://example.com/source"},
            {"tipo": "imagem_item_visual", "imagem_url": "https://example.com/old.jpg"},
        ]
        result = _remover_anexos_visuais_antigos(evidencias)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["tipo"], "fonte")

    def test_research_query_prioritizes_specific_title_over_generic_topic(self):
        consulta = _consulta_pesquisa_registro({
            "title": "pyWhat: ferramenta para identificar formatos e padrões em arquivos e texto",
            "topic": "cybersecurity",
        })
        self.assertTrue(consulta.startswith("pyWhat:"))
        self.assertIn("cybersecurity", consulta)


if __name__ == "__main__":
    unittest.main()
