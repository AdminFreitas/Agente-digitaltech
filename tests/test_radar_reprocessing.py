import unittest
from types import SimpleNamespace
from unittest.mock import patch

from scripts.reprocessar_rascunhos_radar import (
    _mesclar_evidencias,
    _pesquisar_fontes_com_retry,
    _sinais_das_fontes_registradas,
    _remover_anexos_visuais_antigos,
    _consulta_pesquisa_registro,
    _filtrar_evidencias_por_relevancia,
    _verificacao_base_reprocessamento,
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

    def test_relevance_filter_keeps_pywhat_sources_and_drops_unrelated_security_news(self):
        evidencias = [
            {"url": "https://github.com/bee-san/pyWhat", "titulo": "pyWhat repository"},
            {"url": "https://pypi.org/project/pywhat/", "titulo": "pyWhat on PyPI"},
            {"url": "https://www.tomshardware.com/security/gpuscope", "titulo": "GPUScope browser extension"},
            {"url": "https://techcrunch.com/security/microsoft", "titulo": "Microsoft cybersecurity report"},
        ]
        filtradas = _filtrar_evidencias_por_relevancia(
            "pyWhat: ferramenta para identificar formatos e padrões em arquivos e texto",
            evidencias,
        )
        urls = {item["url"] for item in filtradas}
        self.assertIn("https://github.com/bee-san/pyWhat", urls)
        self.assertIn("https://pypi.org/project/pywhat/", urls)
        self.assertNotIn("https://www.tomshardware.com/security/gpuscope", urls)
        self.assertNotIn("https://techcrunch.com/security/microsoft", urls)

    def test_reprocess_verification_base_clears_stale_error_fields(self):
        base = _verificacao_base_reprocessamento({
            "verificacao_factual": {
                "estado": "erro",
                "erro": "erro antigo",
                "erro_visual": "imagem GPUScope",
                "validacao_fontes": {"aprovada": False},
                "publicacao_bloqueada": True,
                "imagens_reprovadas": [{"url": "https://example.com/old.jpg"}],
            }
        })
        self.assertNotIn("erro", base)
        self.assertNotIn("erro_visual", base)
        self.assertNotIn("validacao_fontes", base)
        self.assertNotIn("publicacao_bloqueada", base)
        self.assertIn("imagens_reprovadas", base)

    def test_relevance_filter_supports_radar_signal_objects(self):
        sinais = [
            SimpleNamespace(
                source_url="https://github.com/bee-san/pyWhat",
                title="pyWhat repository",
                summary="File format identification tool",
                source_name="GitHub",
                topic="cybersecurity",
            ),
            SimpleNamespace(
                source_url="https://www.tomshardware.com/gpuscope",
                title="GPUScope browser extension",
                summary="Browser security research",
                source_name="Tom's Hardware",
                topic="cybersecurity",
            ),
        ]
        filtrados = _filtrar_evidencias_por_relevancia(
            "pyWhat: ferramenta para identificar formatos e padrões em arquivos e texto",
            sinais,
        )
        self.assertEqual(len(filtrados), 1)
        self.assertEqual(filtrados[0].source_name, "GitHub")


if __name__ == "__main__":
    unittest.main()
