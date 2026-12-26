import os
import unittest
from unittest.mock import patch

from radar.evidence import (
    avaliar_fontes_independentes,
    compactar_evidencias_para_prompt,
    dominio_registravel,
    selecionar_sinais_para_pesquisa,
    _mapa_grupos_proprietarios,
)


def evidencia(url, tipo, conteudo=None, **extra):
    return {
        "url": url,
        "source_type": tipo,
        "fonte_extraida": True,
        "conteudo_fonte": conteudo or ((f"Conteúdo técnico extraído e suficientemente longo para permitir uma verificação editorial objetiva. Origem {url}. ") * 2),
        **extra,
    }


class RadarEvidenceTests(unittest.TestCase):
    def test_compacta_contexto_para_llm_sem_alterar_evidencia_completa(self):
        conteudo = (
            "Introdução geral sem relação direta com o tema. " * 120
            + "\nA integração NestJS AI corrige a validação de tokens e documenta a configuração segura do serviço."
        )
        fonte = evidencia(
            "https://github.com/acme/nestjs-ai",
            "github",
            conteudo=conteudo,
            source_role="primary",
        )

        resultado = compactar_evidencias_para_prompt(
            [fonte],
            "NestJS AI validação de tokens configuração segura",
        )

        self.assertLessEqual(len(resultado[0]["conteudo_fonte"]), 700)
        self.assertIn("NestJS AI", resultado[0]["conteudo_fonte"])
        self.assertTrue(resultado[0]["conteudo_truncado_para_prompt"])
        self.assertEqual(len(fonte["conteudo_fonte"]), len(conteudo))

    def test_subdominios_nao_contam_como_dominios_independentes(self):
        fontes = [
            evidencia("https://docs.acme.com/guide", "github", source_role="primary"),
            evidencia("https://blog.acme.com/post", "rss", source_role="independent"),
        ]
        resultado = avaliar_fontes_independentes(fontes)
        self.assertFalse(resultado["aprovada"])
        self.assertIn("fontes_compartilham_dominio_ou_grupo_proprietario", resultado["problemas"])

    def test_imagens_editoriais_nao_sao_contabilizadas_como_fontes(self):
        fontes = [
            evidencia("https://github.com/acme/projeto", "github"),
            evidencia("https://revista-tech.example.org/noticia", "rss", source_role="independent"),
            evidencia("https://security-review.example.net/report", "rss", source_role="independent"),
            {
                "tipo": "imagem_item_visual",
                "imagem_url": "https://images.example.org/photo.jpg",
                "imagem_fonte": "Openverse",
            },
        ]
        resultado = avaliar_fontes_independentes(fontes)
        self.assertTrue(resultado["aprovada"], resultado)
        self.assertEqual(resultado["fontes_invalidas"], 0)

    def test_exige_uma_fonte_primaria_e_duas_independentes_de_grupos_distintos(self):
        fontes = [
            evidencia("https://github.com/acme/projeto", "github"),
            evidencia("https://revista-tech.example.org/noticia", "rss", source_role="independent", autor="Ana"),
            evidencia("https://security-review.example.net/report", "rss", source_role="independent", autor="Bruno"),
        ]
        resultado = avaliar_fontes_independentes(fontes)
        self.assertTrue(resultado["aprovada"], resultado)
        self.assertEqual(resultado["total_dominios"], 3)
        self.assertEqual(resultado["total_grupos_independentes"], 2)

    def test_apenas_uma_fonte_independente_nao_aprova(self):
        fontes = [
            evidencia("https://github.com/acme/projeto", "github", source_role="primary"),
            evidencia("https://revista-tech.example.org/noticia", "rss", source_role="independent"),
        ]
        resultado = avaliar_fontes_independentes(fontes)
        self.assertFalse(resultado["aprovada"])
        self.assertIn("fontes_independentes_insuficientes", resultado["problemas"])
        self.assertEqual(resultado["total_grupos_independentes"], 1)

    def test_duas_publicacoes_do_mesmo_grupo_contam_como_uma_fonte(self):
        fontes = [
            evidencia("https://github.com/acme/projeto", "github", source_role="primary"),
            evidencia("https://www.wired.com/story/example", "rss", source_role="independent", autor="Ana"),
            evidencia("https://arstechnica.com/security/example", "rss", source_role="independent", autor="Bruno"),
        ]
        resultado = avaliar_fontes_independentes(fontes)
        self.assertFalse(resultado["aprovada"])
        self.assertIn("fontes_independentes_insuficientes", resultado["problemas"])
        self.assertIn("fontes_compartilham_dominio_ou_grupo_proprietario", resultado["problemas"])

    def test_duas_fontes_do_mesmo_autor_nao_contam_como_independentes(self):
        fontes = [
            evidencia("https://github.com/acme/projeto", "github", source_role="primary"),
            evidencia("https://revista-a.example.org/noticia", "rss", source_role="independent", autor="Maria Silva"),
            evidencia("https://revista-b.example.net/reportagem", "rss", source_role="independent", autor="Maria Silva"),
        ]
        resultado = avaliar_fontes_independentes(fontes)
        self.assertFalse(resultado["aprovada"])
        self.assertIn("fontes_independentes_insuficientes", resultado["problemas"])
        self.assertIn("fontes_compartilham_autor", resultado["problemas"])


    def test_same_author_with_different_internal_whitespace_counts_once(self):
        fontes = [
            evidencia("https://github.com/acme/projeto", "github", source_role="primary", autor="Equipe Acme"),
            evidencia("https://revista-a.example.org/noticia", "rss", source_role="independent", autor="Jane Doe"),
            evidencia("https://revista-b.example.net/reportagem", "rss", source_role="independent", autor="Jane   Doe"),
        ]
        resultado = avaliar_fontes_independentes(fontes)
        self.assertFalse(resultado["aprovada"])
        self.assertEqual(resultado["total_grupos_independentes"], 1)
        self.assertIn("fontes_compartilham_autor", resultado["problemas"])

    def test_publisher_keeps_other_author_article_when_one_author_overlaps_primary(self):
        fontes = [
            evidencia("https://github.com/acme/projeto", "github", source_role="primary", autor="Jane Doe"),
            evidencia("https://revista.example.org/noticia-1", "rss", source_role="independent", autor="Jane Doe"),
            evidencia("https://revista.example.org/noticia-2", "rss", source_role="independent", autor="John Smith"),
            evidencia("https://security-review.example.net/report", "rss", source_role="independent", autor="Ana Silva"),
        ]
        resultado = avaliar_fontes_independentes(fontes)
        self.assertTrue(resultado["aprovada"], resultado)
        self.assertIn("https://revista.example.org/noticia-2", resultado["fontes_independentes_validas"])

    def test_domains_owned_by_same_group_do_not_count_as_independent(self):
        fontes = [
            evidencia("https://yahoo.com/technology", "rss", source_role="primary"),
            evidencia("https://techcrunch.com/story", "rss", source_role="independent"),
        ]
        resultado = avaliar_fontes_independentes(fontes)
        self.assertFalse(resultado["aprovada"])
        self.assertIn(
            "fontes_compartilham_dominio_ou_grupo_proprietario",
            resultado["problemas"],
        )

    def test_default_owner_groups_include_github_google_and_publisher_groups(self):
        grupos = _mapa_grupos_proprietarios()
        self.assertEqual(grupos["github.com"], "github")
        self.assertEqual(grupos["github.blog"], "github")
        self.assertEqual(grupos["projectzero.google"], "google")
        self.assertEqual(grupos["techcrunch.com"], "yahoo")

    def test_rss_sem_papel_explicito_nao_e_promovido_a_independente(self):
        fontes = [
            evidencia("https://github.com/acme/projeto", "github"),
            evidencia("https://reuters.com/technology/example", "rss"),
        ]
        resultado = avaliar_fontes_independentes(fontes)
        self.assertFalse(resultado["aprovada"])
        self.assertIn("fonte_independente_extraida_ausente", resultado["problemas"])

    def test_rss_explicitamente_nao_classificado_nao_vira_fonte_independente(self):
        fontes = [
            evidencia("https://github.com/acme/projeto", "github", source_role="primary"),
            evidencia(
                "https://unknown-blog.example/article",
                "rss",
                source_role="unclassified",
            ),
        ]
        resultado = avaliar_fontes_independentes(fontes)
        self.assertFalse(resultado["aprovada"])
        self.assertIn("fonte_independente_extraida_ausente", resultado["problemas"])

    def test_dois_dominios_de_fontes_secundarias_nao_substituem_fonte_primaria(self):
        fontes = [
            evidencia("https://revista-a.example.org/noticia", "rss", source_role="independent"),
            evidencia("https://revista-b.example.net/noticia", "rss", source_role="independent"),
        ]
        resultado = avaliar_fontes_independentes(fontes)
        self.assertFalse(resultado["aprovada"])
        self.assertIn("fonte_primaria_extraida_ausente", resultado["problemas"])

    def test_distribuidor_de_press_release_nao_conta_como_independente(self):
        fontes = [
            evidencia("https://github.com/acme/projeto", "github"),
            evidencia("https://www.prnewswire.com/release", "rss", source_role="independent"),
        ]
        resultado = avaliar_fontes_independentes(fontes)
        self.assertFalse(resultado["aprovada"])
        self.assertIn("fonte_independente_extraida_ausente", resultado["problemas"])

    def test_fonte_sem_extracao_nao_e_contabilizada(self):
        fontes = [
            evidencia("https://github.com/acme/projeto", "github"),
            {"url": "https://revista-tech.example.org/noticia", "source_type": "rss",
             "fonte_extraida": False, "conteudo_fonte": ""},
        ]
        self.assertFalse(avaliar_fontes_independentes(fontes)["aprovada"])

    def test_grupos_de_proprietario_bloqueiam_dominio_relacionado(self):
        fontes = [
            evidencia("https://github.com/acme/projeto", "github", source_role="primary"),
            evidencia("https://revista-tech.example.org/noticia", "rss", source_role="independent"),
        ]
        with patch.dict(os.environ, {
            "RADAR_SOURCE_OWNER_GROUPS": '{"github.com":"acme","example.org":"acme"}'
        }):
            resultado = avaliar_fontes_independentes(fontes)
        self.assertFalse(resultado["aprovada"])

    def test_dominio_registravel_remove_subdominios(self):
        self.assertEqual(dominio_registravel("https://docs.example.co.uk/page"), "example.co.uk")

    def test_selecao_prioriza_fontes_distintas_e_descarta_repetidas(self):
        class Signal:
            def __init__(self, source_type, url):
                self.source_type = source_type
                self.source_url = url

        sinais = [
            Signal("github", "https://github.com/a/repo"),
            Signal("github", "https://github.com/b/repo"),
            Signal("rss", "https://site-a.example.org/post"),
            Signal("rss", "https://site-b.example.net/post"),
        ]
        selecionados = selecionar_sinais_para_pesquisa(sinais)
        self.assertEqual(len(selecionados), 3)
        self.assertEqual([item.source_type for item in selecionados], ["github", "rss", "rss"])


if __name__ == "__main__":
    unittest.main()
