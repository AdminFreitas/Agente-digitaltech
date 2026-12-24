import unittest
from unittest.mock import patch

from agents import pesquisador


def _briefing_valido():
    return {
        "intencao_busca": "investigativa",
        "pergunta_principal": "Como verificar a exposição de serviços usando apenas fontes públicas?",
        "angulo": "Método de verificação passiva, limites e confirmação por fontes independentes.",
        "publico_alvo": "Profissionais de segurança e administradores de sistemas.",
        "nivel_tecnico": "intermediario",
        "pontos_chave": [
            "Definir o escopo e as fontes públicas consultadas.",
            "Separar observação passiva de testes ativos.",
            "Registrar evidências e limitações antes de concluir.",
        ],
        "perguntas_secundarias": [],
        "entidades": ["NIST"],
        "termos_relacionados": ["OSINT", "superfície de ataque"],
        "fontes_sugeridas": [],
        "links_oficiais": [
            {"nome": "NIST", "url": "https://www.nist.gov/example"},
            {"nome": "URL inventada", "url": "https://example.com/nao-evidenciada"},
        ],
        "ferramentas": [],
        "riscos_verificacao": ["Resultados públicos podem estar desatualizados."],
        "oportunidades_imagem": [],
        "oportunidades_link": [],
    }


class PesquisaBriefingEstruturadoTests(unittest.TestCase):
    def setUp(self):
        self.evidencias = [{
            "url": "https://www.nist.gov/example",
            "titulo": "NIST - referência técnica",
            "conteudo_fonte": "Documento público de referência sobre segurança e exposição de serviços.",
            "fonte_extraida": True,
        }]

    @patch.object(pesquisador, "_descobrir_e_extrair_fontes")
    @patch.object(pesquisador, "gerar_json_com_metadados")
    def test_usa_tool_calling_e_preserva_evidencias_reais(self, gerar_json, descobrir):
        descobrir.return_value = (self.evidencias, [])
        gerar_json.return_value = {"dados": _briefing_valido(), "provedor": "OpenRouter"}

        resultado = pesquisador.pesquisar_tema(
            "Verificação passiva de exposição de serviços",
            "Investigação Digital",
        )

        self.assertEqual(resultado["estado_pesquisa"], "ok")
        self.assertEqual(resultado["pergunta_principal"], _briefing_valido()["pergunta_principal"])
        self.assertEqual(resultado["evidencias"], self.evidencias)
        self.assertEqual(
            resultado["links_oficiais"],
            [{"nome": "NIST", "url": "https://www.nist.gov/example"}],
        )
        gerar_json.assert_called_once()
        self.assertEqual(
            gerar_json.call_args.kwargs["nome_funcao"],
            "registrar_briefing_investigativo",
        )

    @patch.object(pesquisador, "_descobrir_e_extrair_fontes")
    @patch.object(pesquisador, "gerar_json_com_metadados")
    def test_tenta_corrigir_campos_essenciais_sem_excluir_provedor(self, gerar_json, descobrir):
        descobrir.return_value = (self.evidencias, [])
        incompleto = {
            **_briefing_valido(),
            "pergunta_principal": "",
            "angulo": "",
            "pontos_chave": [],
        }
        gerar_json.side_effect = [
            {"dados": incompleto, "provedor": "OpenRouter"},
            {"dados": _briefing_valido(), "provedor": "OpenRouter"},
        ]

        resultado = pesquisador.pesquisar_tema(
            "Verificação passiva de exposição de serviços",
            "Investigação Digital",
        )

        self.assertEqual(resultado["estado_pesquisa"], "ok")
        self.assertEqual(gerar_json.call_count, 2)
        segundo_prompt = gerar_json.call_args_list[1].kwargs["prompt"]
        self.assertIn("campos", segundo_prompt)
        self.assertIn("registrar_briefing_investigativo", segundo_prompt)
        self.assertNotIn("provedores_excluidos", gerar_json.call_args.kwargs)

    @patch.object(pesquisador, "_descobrir_e_extrair_fontes")
    @patch.object(pesquisador, "gerar_json_com_metadados", side_effect=RuntimeError("tool call indisponível"))
    def test_falha_de_estrutura_bloqueia_pesquisa_sem_inventar_briefing(self, gerar_json, descobrir):
        descobrir.return_value = (self.evidencias, [])

        resultado = pesquisador.pesquisar_tema(
            "Verificação passiva de exposição de serviços",
            "Investigação Digital",
        )

        self.assertEqual(resultado["estado_pesquisa"], "erro_servico")
        self.assertEqual(resultado["pergunta_principal"], "")
        self.assertEqual(resultado["angulo"], "")
        self.assertEqual(resultado["pontos_chave"], [])
        self.assertEqual(gerar_json.call_count, 3)


if __name__ == "__main__":
    unittest.main()
