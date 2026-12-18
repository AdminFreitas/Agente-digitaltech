import unittest

from editorial.quality_gate import (
    avaliar_qualidade_editorial,
    encontrar_pauta_repetida,
    exigir_qualidade_editorial,
)


def evidencia(url="https://docs.example.test/guide"):
    return {"url": url, "fonte_extraida": True, "conteudo_fonte": "Documentação técnica extraída."}


class EditorialQualityGateTests(unittest.TestCase):
    def test_artigo_pratico_e_com_fontes_passa(self):
        corpo = """Introdução que apresenta o problema e explica por que a decisão técnica importa para a equipe.

## Como funciona
A arquitetura separa responsabilidades e permite observar cada etapa. Por exemplo, uma aplicação pode validar os dados antes de gravar no banco. Esse exemplo demonstra como o conceito se aplica a um cenário real.

## Implementação
Para configurar a solução, siga estas etapas. Primeiro, prepare o ambiente. Depois, implemente a validação e execute testes automatizados. A comparação com uma abordagem manual ajuda a identificar diferenças de manutenção e confiabilidade.

## Limitações e cuidados
A implementação também possui limitações. Avalie os riscos, as dependências e os custos operacionais antes de adotar a solução. Em aplicações reais, registre erros e monitore os resultados para corrigir problemas.
"""
        resultado = avaliar_qualidade_editorial(
            "artigo", "Guia prático de implementação técnica", "Entenda a implementação e seus cuidados.",
            corpo, [evidencia()],
        )
        self.assertTrue(resultado["aprovada"], resultado["problemas"])

    def test_artigo_curto_e_generico_e_bloqueado(self):
        with self.assertRaisesRegex(ValueError, "qualidade_editorial_reprovada"):
            exigir_qualidade_editorial(
                "artigo", "Guia de tecnologia", "Um resumo curto e genérico.",
                "Texto genérico sem explicações suficientes.", [evidencia()],
            )

    def test_noticia_sem_fontes_nao_passa(self):
        resultado = avaliar_qualidade_editorial(
            "noticia", "Empresa anuncia mudança técnica", "Resumo da mudança anunciada.",
            "A empresa anunciou uma mudança no produto.\n\nA alteração afeta usuários e merece atenção pelo impacto operacional.",
            [],
        )
        self.assertFalse(resultado["aprovada"])
        self.assertIn("sem_evidencia_fonte_rastreavel", resultado["problemas"])

    def test_detecta_pauta_semelhante_antes_da_geracao(self):
        titulo = "Como configurar índices no PostgreSQL para acelerar consultas"
        encontrada = encontrar_pauta_repetida(
            "Configurar índices PostgreSQL para melhorar o desempenho das consultas",
            [titulo],
        )
        self.assertEqual(encontrada, titulo)

    def test_pautas_diferentes_nao_sao_bloqueadas(self):
        self.assertIsNone(encontrar_pauta_repetida(
            "Como proteger uma API REST contra abuso de credenciais",
            ["Como otimizar consultas SQL no PostgreSQL"],
        ))


if __name__ == "__main__":
    unittest.main()
