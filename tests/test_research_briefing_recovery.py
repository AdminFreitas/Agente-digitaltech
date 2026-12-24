import json
import unittest
from unittest.mock import patch

from agents import pesquisador


class ResearchBriefingRecoveryTests(unittest.TestCase):
    def test_extrator_json_ignora_chaves_dentro_de_strings(self):
        bruto = "prefixo " + json.dumps({"angulo": 'uso de { } e "aspas" no exemplo', "pontos_chave": ["um"]}) + " sufixo"
        extraido = pesquisador._extrair_json(bruto)
        self.assertIsNotNone(extraido)
        dados = json.loads(extraido)
        self.assertEqual(dados["pontos_chave"], ["um"])
        self.assertIn("{ }", dados["angulo"])

    def test_campos_alternativos_sao_normalizados_para_o_schema_canonico(self):
        briefing = pesquisador._preencher_briefing_do_dict({
            "main_question": "Como funciona?",
            "editorial_angle": "Visão prática",
            "key_points": ["ponto verificável"],
        })
        self.assertEqual(briefing.pergunta_principal, "Como funciona?")
        self.assertEqual(briefing.angulo, "Visão prática")
        self.assertEqual(briefing.pontos_chave, ["ponto verificável"])

    def test_briefing_incompleto_gera_uma_nova_tentativa_sem_burlar_validacao(self):
        briefing_valido = {
            "intencao_busca": "investigativa",
            "pergunta_principal": "Como o recurso funciona?",
            "angulo": "Explicação prática baseada nas fontes",
            "publico_alvo": "Profissionais de tecnologia",
            "nivel_tecnico": "intermediario",
            "pontos_chave": [
                "A fonte documenta o recurso",
                "A implementação possui limites",
                "A verificação exige contexto adicional",
            ],
            "perguntas_secundarias": [],
            "entidades": [],
            "termos_relacionados": [],
            "fontes_sugeridas": [],
            "links_oficiais": [],
            "ferramentas": [],
            "riscos_verificacao": [],
            "oportunidades_imagem": [],
            "oportunidades_link": [],
        }
        incompleto = {**briefing_valido, "pontos_chave": []}
        evidencias = [{
            "url": "https://example.com/docs",
            "titulo": "Documentação oficial",
            "titulo_fonte": "Documentação oficial",
            "conteudo_fonte": "A documentação descreve o recurso e seus limites.",
            "fonte_extraida": True,
        }]
        with patch.object(pesquisador, "_descobrir_e_extrair_fontes", return_value=(evidencias, [])):
            with patch.object(
                pesquisador,
                "gerar_json_com_metadados",
                side_effect=[
                    {"dados": incompleto, "provedor": "OpenRouter"},
                    {"dados": briefing_valido, "provedor": "OpenRouter"},
                ],
            ) as gerar:
                resultado = pesquisador.pesquisar_tema("Recurso técnico", "Tecnologia")
        self.assertEqual(gerar.call_count, 2)
        self.assertIn("pontos_chave", gerar.call_args_list[1].kwargs["prompt"])
        self.assertEqual(resultado["estado_pesquisa"], "ok")
        self.assertEqual(len(resultado["pontos_chave"]), 3)
        self.assertEqual(resultado["evidencias"], evidencias)


if __name__ == "__main__":
    unittest.main()
