import unittest

from radar.evidence import avaliar_fontes_independentes


def evidencia(url, papel, autor, titulo):
    return {
        "url": url,
        "source_role": papel,
        "fonte_extraida": True,
        "conteudo_fonte": (f"Conteúdo técnico próprio de {titulo}, com detalhes verificáveis. " * 18),
        "titulo_fonte": titulo,
        "autor_fonte": autor,
    }


class RadarSourceIndependenceGroupTests(unittest.TestCase):
    def test_wired_e_ars_technica_contam_como_um_grupo_proprietario(self):
        fontes = [
            evidencia("https://github.com/acme/project", "primary", "Maintainer", "Documentação oficial"),
            evidencia("https://wired.com/story/example", "independent", "Autor A", "Análise Wired"),
            evidencia("https://arstechnica.com/security/example", "independent", "Autor B", "Análise Ars Technica"),
        ]

        resultado = avaliar_fontes_independentes(fontes)

        self.assertFalse(resultado["aprovada"])
        self.assertEqual(resultado["total_grupos_independentes"], 1)
        self.assertIn("fontes_independentes_insuficientes", resultado["problemas"])

    def test_duas_organizacoes_independentes_com_autores_distintos_aprovam(self):
        fontes = [
            evidencia("https://github.com/acme/project", "primary", "Maintainer", "Documentação oficial"),
            evidencia("https://reuters.com/technology/example", "independent", "Autor Reuters", "Reportagem Reuters"),
            evidencia("https://apnews.com/article/example", "independent", "Autor AP", "Reportagem AP"),
        ]

        resultado = avaliar_fontes_independentes(fontes)

        self.assertTrue(resultado["aprovada"], resultado)
        self.assertEqual(resultado["total_grupos_independentes"], 2)

    def test_publicacoes_de_um_mesmo_autor_nao_sao_independentes(self):
        fontes = [
            evidencia("https://github.com/acme/project", "primary", "Maintainer", "Documentação oficial"),
            evidencia("https://reuters.com/technology/example", "independent", "Jane Doe", "Reportagem Reuters"),
            evidencia("https://apnews.com/article/example", "independent", "Jane Doe", "Reportagem AP"),
        ]

        resultado = avaliar_fontes_independentes(fontes)

        self.assertFalse(resultado["aprovada"])
        self.assertEqual(resultado["total_grupos_independentes"], 1)
        self.assertIn("fontes_compartilham_autor", resultado["problemas"])

    def test_nome_de_autor_normaliza_espacos_antes_da_corroboração(self):
        fontes = [
            evidencia("https://github.com/acme/project", "primary", "Maintainer", "Documentação oficial"),
            evidencia("https://reuters.com/technology/example", "independent", "Jane Doe", "Reportagem Reuters"),
            evidencia("https://apnews.com/article/example", "independent", "Jane   Doe", "Reportagem AP"),
        ]

        resultado = avaliar_fontes_independentes(fontes)

        self.assertFalse(resultado["aprovada"])
        self.assertEqual(resultado["total_grupos_independentes"], 1)


if __name__ == "__main__":
    unittest.main()
