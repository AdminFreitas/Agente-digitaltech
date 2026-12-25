import unittest
from unittest.mock import MagicMock

from repositories.artigo_repository import ArtigoRepository

from pipeline.gerar_investigacoes import (
    classificar_confiabilidade,
    inferir_subcategoria,
    normalizar_evidencias,
    validar_corroboracao,
    selecionar_subcategoria_rotativa,
    validar_metadados_seo,
)


class InvestigacaoDigitalTests(unittest.TestCase):
    def test_classifica_dominio_institucional_como_fonte_primaria(self):
        resultado = classificar_confiabilidade("https://www.nist.gov/example")
        self.assertEqual(resultado["nivel"], "alta")

    def test_classifica_publicacao_secundaria_reconhecida(self):
        resultado = classificar_confiabilidade("https://arstechnica.com/example")
        self.assertEqual(resultado["nivel"], "media")

    def test_dominio_desconhecido_nao_recebe_confiabilidade_inventada(self):
        resultado = classificar_confiabilidade("https://unknown-example.invalid/article")
        self.assertEqual(resultado["nivel"], "nao_verificada")

    def test_normaliza_evidencias_sem_persistir_conteudo_integral(self):
        entrada = [{
            "url": "https://www.nist.gov/document",
            "titulo": "Documento técnico",
            "fonte_extraida": True,
            "conteudo_fonte": "Texto extraído de referência técnica. " * 100,
        }]
        fontes, evidencias = normalizar_evidencias(entrada)
        self.assertEqual(len(fontes), 1)
        self.assertEqual(len(evidencias), 1)
        self.assertNotIn("conteudo_fonte", evidencias[0])
        self.assertEqual(len(evidencias[0]["hash"]), 64)
        self.assertLessEqual(len(evidencias[0]["trecho"]), 400)

    def test_bloqueia_corroboracao_com_uma_unica_fonte(self):
        fontes, _ = normalizar_evidencias([{
            "url": "https://www.nist.gov/a",
            "fonte_extraida": True,
            "conteudo_fonte": "Texto extraído.",
        }])
        resultado = validar_corroboracao(fontes)
        self.assertFalse(resultado["aprovada"])
        self.assertIn("menos_de_duas_fontes_independentes", resultado["problemas"])

    def test_exige_fonte_primaria_e_secundaria(self):
        fontes, _ = normalizar_evidencias([
            {"url": "https://www.nist.gov/a", "fonte_extraida": True, "conteudo_fonte": "Documento."},
            {"url": "https://www.reuters.com/a", "fonte_extraida": True, "conteudo_fonte": "Reportagem."},
        ])
        self.assertTrue(validar_corroboracao(fontes)["aprovada"])


    def test_subdominios_do_mesmo_dominio_nao_sao_fontes_independentes(self):
        fontes, _ = normalizar_evidencias([
            {"url": "https://www.nist.gov/a", "fonte_extraida": True, "conteudo_fonte": "Documento oficial."},
            {"url": "https://csrc.nist.gov/b", "fonte_extraida": True, "conteudo_fonte": "Outro documento oficial."},
        ])
        resultado = validar_corroboracao(fontes)
        self.assertFalse(resultado["aprovada"])
        self.assertEqual(resultado["dominios_independentes"], 1)
        self.assertIn("menos_de_duas_fontes_independentes", resultado["problemas"])
        self.assertIn("sem_corroboração_secundaria_independente", resultado["problemas"])

    def test_rotacao_cobre_as_cinco_subcategorias_sem_repetir(self):
        slugs = [selecionar_subcategoria_rotativa(dia) for dia in range(5)]
        self.assertEqual(len(set(slugs)), 5)
        self.assertEqual(set(slugs), set((
            "submundo-digital",
            "arquivos-ocultos",
            "teorias-sob-investigacao",
            "laboratorio-hacker",
            "fronteiras-da-tecnologia",
        )))

    def test_nao_inventa_subcategoria_quando_tema_e_ambiguo(self):
        self.assertIsNone(inferir_subcategoria("Um assunto tecnológico amplo sem contexto editorial."))

    def test_classifica_subcategoria_com_sinal_especifico(self):
        self.assertEqual(inferir_subcategoria("Análise de ransomware e botnet no submundo digital."), "submundo-digital")



class SEOAutomaticPublicationGateTests(unittest.TestCase):
    def _metadados_validos(self):
        return {
            "slug": "investigacao-digital-exemplo",
            "titulo_seo": "Investigação digital: análise técnica de um caso",
            "meta_description": "Análise técnica de um caso digital, com contexto, evidências verificáveis e explicação dos impactos para a segurança e a privacidade.",
            "keyword_principal": "investigação digital",
            "keywords_secundarias": ["análise forense", "segurança digital"],
            "tags": ["Investigação digital", "Análise forense", "Segurança digital"],
            "og_titulo": "Investigação digital: análise técnica",
            "og_description": "Contexto, evidências verificáveis e impactos de um caso de investigação digital.",
            "imagem_alt": "Representação visual de análise forense de dados digitais",
            "intencao_busca": "informacional",
        }

    def test_aprova_metadados_seo_completos(self):
        self.assertEqual(validar_metadados_seo(self._metadados_validos()), [])

    def test_persiste_tags_com_o_artigo_na_mesma_transacao(self):
        db = MagicMock()
        insert_artigo = MagicMock()
        insert_artigo.fetchone.return_value = type(
            "Row", (), {"id": 123, "status": "rascunho"}
        )()
        tag_insert_1 = MagicMock()
        tag_insert_1.scalar_one.return_value = 42
        tag_insert_2 = MagicMock()
        tag_insert_2.scalar_one.return_value = 43
        db.execute.side_effect = [
            insert_artigo,
            MagicMock(),
            tag_insert_1,
            MagicMock(),
            tag_insert_2,
            MagicMock(),
        ]

        resultado = ArtigoRepository(db).salvar_investigacao(
            slug="investigacao-com-tags",
            titulo="Investigação com tags",
            categoria_id=1,
            resumo="Resumo",
            conteudo_markdown="Conteúdo validado",
            subtitulo=None,
            fontes=[{"url": "https://fonte-primaria.test"}],
            evidencias=[{"url": "https://fonte-primaria.test", "hash": "abc"}],
            editoria_destaque=False,
            imagem_url="https://cdn.exemplo.test/capa.jpg",
            imagem_alt="Capa de investigação digital",
            tags=["Análise Forense", "Segurança Digital", "análise forense"],
        )

        self.assertEqual(resultado, {"id": 123, "status": "rascunho"})
        self.assertEqual(db.execute.call_count, 6)
        self.assertIn("DELETE FROM artigo_tags", str(db.execute.call_args_list[1].args[0]))
        self.assertIn("INSERT INTO tags", str(db.execute.call_args_list[2].args[0]))
        self.assertIn("INSERT INTO artigo_tags", str(db.execute.call_args_list[3].args[0]))
        self.assertIn("INSERT INTO tags", str(db.execute.call_args_list[4].args[0]))
        self.assertIn("INSERT INTO artigo_tags", str(db.execute.call_args_list[5].args[0]))
        db.commit.assert_called_once()
        db.rollback.assert_not_called()

    def test_falha_na_tag_reverte_artigo_sem_commit(self):
        db = MagicMock()
        insert_artigo = MagicMock()
        insert_artigo.fetchone.return_value = type(
            "Row", (), {"id": 124, "status": "rascunho"}
        )()
        db.execute.side_effect = [insert_artigo, MagicMock(), RuntimeError("falha simulada na tag")]

        with self.assertRaisesRegex(RuntimeError, "falha simulada"):
            ArtigoRepository(db).salvar_investigacao(
                slug="investigacao-sem-tags",
                titulo="Investigação sem tags",
                categoria_id=1,
                resumo="Resumo",
                conteudo_markdown="Conteúdo validado",
                subtitulo=None,
                fontes=[{"url": "https://fonte-primaria.test"}],
                evidencias=[{"url": "https://fonte-primaria.test", "hash": "abc"}],
                editoria_destaque=False,
                imagem_url="https://cdn.exemplo.test/capa.jpg",
                imagem_alt="Capa de investigação digital",
                tags=["Análise Forense"],
            )

        db.commit.assert_not_called()
        db.rollback.assert_called_once()


    def test_reprova_metadados_seo_incompletos(self):
        artigo = self._metadados_validos()
        artigo["tags"] = ["Tecnologia"]
        artigo["keywords_secundarias"] = []
        artigo["imagem_alt"] = "Imagem relacionada a: investigação digital"
        problemas = validar_metadados_seo(artigo)
        self.assertIn("tags_fora_do_intervalo_3_6", problemas)
        self.assertIn("keywords_secundarias_ausentes", problemas)
        self.assertIn("imagem_alt_generico_ou_invalido", problemas)


class ArtigoPublicationImageGuardTests(unittest.TestCase):
    def test_criar_bloqueia_status_publicado_sem_capa(self):
        db = MagicMock()
        repo = ArtigoRepository(db)
        with self.assertRaisesRegex(ValueError, "sem capa válida"):
            repo.criar(
                slug="artigo-sem-capa",
                titulo="Artigo sem capa",
                categoria_id=1,
                resumo="Resumo",
                conteudo_markdown="Conteúdo",
                status="publicado",
            )
        db.execute.assert_not_called()

    def test_publicar_bloqueia_artigo_sem_capa(self):
        db = MagicMock()
        db.execute.return_value.fetchone.return_value = (None,)
        repo = ArtigoRepository(db)
        with self.assertRaisesRegex(ValueError, "sem capa válida"):
            repo.publicar(123)
        self.assertEqual(db.execute.call_count, 1)
        db.commit.assert_not_called()

    def test_atualizar_bloqueia_transicao_para_publicado_sem_capa(self):
        db = MagicMock()
        db.execute.return_value.fetchone.return_value = ("rascunho", None)
        repo = ArtigoRepository(db)
        with self.assertRaisesRegex(ValueError, "sem capa válida"):
            repo.atualizar(123, {"status": "publicado"})
        self.assertEqual(db.execute.call_count, 1)
        db.commit.assert_not_called()

    def test_atualizar_permite_publicacao_com_capa(self):
        db = MagicMock()
        db.execute.return_value.fetchone.return_value = ("rascunho", None)
        repo = ArtigoRepository(db)
        repo.atualizar(
            123,
            {
                "status": "publicado",
                "imagem_url": "https://digitaltech.digital/imagens/capa.jpg",
            },
        )
        self.assertEqual(db.execute.call_count, 2)
        db.commit.assert_called_once()

    def test_atualizar_bloqueia_remocao_de_capa_de_artigo_publicado(self):
        db = MagicMock()
        db.execute.return_value.fetchone.return_value = (
            "publicado",
            "https://digitaltech.digital/imagens/capa.jpg",
        )
        repo = ArtigoRepository(db)
        with self.assertRaisesRegex(ValueError, "sem capa válida"):
            repo.atualizar(123, {"imagem_url": None})
        db.commit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
