import unittest

from agents.pesquisador import _termos_busca_artigo
from agents.revisor import _interpretar_resposta_verificacao


class SourceDiscoveryAndFactCheckTests(unittest.TestCase):
    def test_expande_termos_tecnicos_portugues_para_ingles(self):
        termos = _termos_busca_artigo(
            "migração de monólito Java para microsserviços com Spring Boot"
        )
        self.assertIn("migration", termos)
        self.assertIn("monolith", termos)
        self.assertIn("microservices", termos)
        self.assertIn("java", termos)
        self.assertIn("spring", termos)

    def test_aceita_null_apenas_em_afirmacao_nao_suportada(self):
        resultado = _interpretar_resposta_verificacao(
            '{"afirmacoes":[{"texto":"A afirmação não foi confirmada",'
            '"suportada":false,"fonte":null}]}',
            {"https://example.com/fonte"},
        )
        self.assertEqual(resultado["estado"], "ok")
        self.assertFalse(resultado["aprovada"])
        self.assertEqual(resultado["afirmacoes"][0]["fonte"], "")

    def test_nao_aceita_null_em_afirmacao_marcada_como_suportada(self):
        with self.assertRaisesRegex(ValueError, "afirmacao_suportada_sem_fonte"):
            _interpretar_resposta_verificacao(
                '{"afirmacoes":[{"texto":"Fato alegado",'
                '"suportada":true,"fonte":null}]}',
                {"https://example.com/fonte"},
            )

    def test_nao_aceita_url_que_nao_esteja_nas_evidencias(self):
        with self.assertRaisesRegex(ValueError, "fonte_nao_presente_nas_evidencias"):
            _interpretar_resposta_verificacao(
                '{"afirmacoes":[{"texto":"Fato alegado",'
                '"suportada":true,"fonte":"https://evil.example/fonte"}]}',
                {"https://example.com/fonte"},
            )


if __name__ == "__main__":
    unittest.main()
