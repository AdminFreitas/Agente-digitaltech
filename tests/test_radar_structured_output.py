import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from pipeline import gerar_radar


class RadarStructuredOutputTests(unittest.TestCase):
    def test_parser_respeita_chaves_dentro_de_strings(self):
        corpo = 'O exemplo usa {chaves} e a expressão "texto".'
        bruto = "prefixo " + json.dumps({
            "titulo": "Atualização técnica",
            "resumo": "Resumo verificável",
            "corpo_markdown": corpo,
            "itens_visuais": [],
        }, ensure_ascii=False) + " sufixo"
        dados = gerar_radar._extrair_json_resposta(bruto)
        self.assertEqual(dados["corpo_markdown"], corpo)

    def test_resposta_malformada_tenta_proximo_provedor(self):
        avaliacao = SimpleNamespace(
            classification="sinal_emergente",
            rationale="Evidências independentes observadas.",
            limitations=["sem histórico comparável"],
            dimensions={"recencia": 0.8},
        )
        sinais = [
            SimpleNamespace(
                period_start=SimpleNamespace(isoformat=lambda: "2026-12-18T00:00:00+00:00"),
                period_end=SimpleNamespace(isoformat=lambda: "2026-12-18T01:00:00+00:00"),
            )
        ]
        evidencias = [{"url": "https://example.org/fonte", "conteudo_fonte": "Fato documentado."}]
        valido = json.dumps({
            "titulo": "Atualização técnica baseada em evidências",
            "resumo": "Resumo factual e verificável sobre a mudança observada.",
            "corpo_markdown": "Texto factual com limitações claramente descritas.",
            "itens_visuais": [],
        }, ensure_ascii=False)
        visual_valido = json.dumps({
            "titulo": "Atualização técnica baseada em evidências",
            "resumo": "Resumo factual e verificável sobre a mudança observada.",
            "corpo_markdown": "Texto factual com NestJS e limitações claramente descritas.",
            "itens_visuais": [{"nome": "NestJS", "consulta": "NestJS framework logo"}],
        }, ensure_ascii=False)
        with patch.object(
            gerar_radar,
            "gerar_texto_com_metadados",
            side_effect=[
                {"texto": "Isto não é JSON", "provedor": "groq"},
                {"texto": valido, "provedor": "openrouter"},
                {"texto": visual_valido, "provedor": "openrouter"},
            ],
        ) as gerar:
            resultado = gerar_radar._gerar_atualizacao(
                "ferramentas de desenvolvimento", sinais, avaliacao, evidencias
            )
        self.assertEqual(resultado["titulo"], "Atualização técnica baseada em evidências")
        self.assertEqual(gerar.call_count, 3)
        self.assertEqual(gerar.call_args_list[1].kwargs["provedores_excluidos"], {"groq"})
        self.assertEqual(gerar.call_args_list[2].kwargs["provedores_excluidos"], {"groq"})

    def test_parser_rejeita_json_incompleto(self):
        with self.assertRaises(ValueError):
            gerar_radar._extrair_json_resposta('{"titulo":"sem fechamento"')


if __name__ == "__main__":
    unittest.main()
