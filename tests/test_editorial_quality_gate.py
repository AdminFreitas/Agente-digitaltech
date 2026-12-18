import unittest

from editorial.quality_gate import (
    avaliar_qualidade_editorial,
    anexar_fontes_consultadas,
    encontrar_pauta_repetida,
    exigir_qualidade_editorial,
)


def evidencia(url="https://docs.example.test/guide"):
    return {"url": url, "fonte_extraida": True, "conteudo_fonte": "Documentação técnica extraída."}


class EditorialQualityGateTests(unittest.TestCase):
    def test_artigo_pratico_e_com_fontes_passa(self):
        corpo = """Introdução: uma equipe precisa compreender o problema antes de escolher uma solução. A decisão técnica envolve requisitos, restrições operacionais, segurança e manutenção. Este guia explica o funcionamento, apresenta critérios para avaliar alternativas e mostra como aplicar o conceito em um cenário de desenvolvimento real. O objetivo é que o leitor consiga tomar uma decisão fundamentada, e não apenas memorizar uma definição.

## Como funciona
A arquitetura separa responsabilidades e permite observar cada etapa do processo. Por exemplo, uma aplicação pode validar os dados recebidos antes de gravar qualquer informação no banco. Essa validação reduz inconsistências e deixa claro qual componente deve responder quando uma regra é violada. A equipe também consegue registrar erros com contexto suficiente para investigar falhas sem expor credenciais ou dados pessoais.

## Implementação prática
Para configurar a solução, siga estas etapas. Primeiro, identifique as entradas e os resultados esperados. Depois, implemente a validação no componente responsável e escreva testes para entradas válidas, inválidas e casos extremos. Em seguida, execute os testes em ambiente separado antes de liberar a alteração. Esse procedimento torna a implementação reproduzível e facilita localizar regressões.

Uma comparação com a abordagem manual ajuda a identificar diferenças de manutenção e confiabilidade. A execução automatizada reduz tarefas repetitivas, mas exige monitoramento, tratamento de exceções e controle de permissões. Em um projeto pequeno, uma rotina simples pode ser suficiente; em um ambiente maior, será necessário considerar filas, observabilidade e recuperação de falhas. A escolha depende do volume e dos requisitos reais.

## Limitações e cuidados
A implementação também possui limitações. Avalie riscos, dependências e custos operacionais antes de adotar a solução. Não presuma que a automação elimina a necessidade de revisão ou que um resultado positivo em um teste isolado garante segurança. Em aplicações reais, registre decisões, monitore os resultados e mantenha um procedimento de reversão para corrigir problemas sem interromper o serviço.

## Como avaliar o resultado
Defina critérios objetivos antes de comparar alternativas. Verifique se o processo atende aos requisitos, se os erros são identificáveis e se a equipe consegue manter a solução ao longo do tempo. Um teste controlado deve representar as condições de uso e documentar as limitações encontradas. Com esses dados, a equipe consegue decidir se a implementação deve avançar, ser ajustada ou permanecer em observação.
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

    def test_registra_apenas_fontes_extraidas_no_conteudo(self):
        body = "Texto editorial original."
        evidencias = [
            {
                "url": "https://docs.example.test/guide",
                "titulo_fonte": "Documentação técnica",
                "fonte_extraida": True,
                "conteudo_fonte": "Conteúdo efetivamente extraído.",
            },
            {
                "url": "https://docs.example.test/guide",
                "titulo_fonte": "Documentação duplicada",
                "fonte_extraida": True,
                "conteudo_fonte": "Mesmo conteúdo.",
            },
            {
                "url": "https://inventada.example.test",
                "fonte_extraida": False,
                "conteudo_fonte": "",
            },
        ]
        result = anexar_fontes_consultadas(body, evidencias)
        self.assertIn("## Fontes consultadas", result)
        self.assertIn("[Documentação técnica](https://docs.example.test/guide)", result)
        self.assertEqual(result.count("https://docs.example.test/guide"), 1)
        self.assertNotIn("inventada.example.test", result)

    def test_nao_cria_secao_de_fontes_sem_evidencias_validas(self):
        self.assertEqual(
            anexar_fontes_consultadas("Texto sem fonte.", []),
            "Texto sem fonte.",
        )

    def test_pautas_diferentes_nao_sao_bloqueadas(self):
        self.assertIsNone(encontrar_pauta_repetida(
            "Como proteger uma API REST contra abuso de credenciais",
            ["Como otimizar consultas SQL no PostgreSQL"],
        ))


if __name__ == "__main__":
    unittest.main()
