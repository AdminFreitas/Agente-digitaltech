import unittest

from scripts.reprocessar_rascunhos_radar import _mesclar_evidencias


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


if __name__ == "__main__":
    unittest.main()
