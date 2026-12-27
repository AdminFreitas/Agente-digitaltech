"""Regressões para recuperação de evidências editoriais via RSS."""

from types import SimpleNamespace
import unittest

from agents import pesquisador


class ArticleRssEvidenceRecoveryTests(unittest.TestCase):
    def test_uses_integral_rss_content_and_ignores_scripts(self):
        corpo = (
            "<article><p>Documentação técnica sobre DNS passivo e análise de "
            "registros históricos para investigação de domínios. "
            + ("O conteúdo descreve métodos, limitações e contexto técnico. " * 8)
            + "</p><script>nao usar este texto</script></article>"
        )
        entrada = SimpleNamespace(
            content=[{"type": "text/html", "value": corpo}],
            summary="Resumo curto que não deve virar evidência.",
        )

        resultado = pesquisador._extrair_conteudo_integral_rss(entrada)

        self.assertGreaterEqual(len(resultado), 300)
        self.assertIn("DNS passivo", resultado)
        self.assertNotIn("nao usar este texto", resultado)
        self.assertNotIn("Resumo curto", resultado)

    def test_does_not_promote_summary_to_full_source_evidence(self):
        entrada = SimpleNamespace(
            content=[],
            summary=("Resumo longo que ainda é apenas um snippet. " * 20),
        )

        self.assertEqual(pesquisador._extrair_conteudo_integral_rss(entrada), "")

    def test_general_topics_receive_portuguese_and_english_recovery_queries(self):
        consultas = pesquisador._consultas_recuperacao_por_tema(
            "Como analisar registros DNS passivos",
            [["passive DNS"], ["registros DNS passivos"]],
            [["passive DNS records"]],
            ["unit42.paloaltonetworks.com", "bleepingcomputer.com"],
        )

        self.assertEqual(len(consultas), 2)
        self.assertIn('"passive DNS"', consultas[0][0])
        self.assertIn("site:unit42.paloaltonetworks.com", consultas[0][0])
        self.assertIn("&hl=pt-BR", consultas[0][1])
        self.assertIn("&hl=en-US", consultas[1][1])

    def test_recovery_queries_do_not_drop_theme_when_no_domain_is_available(self):
        consultas = pesquisador._consultas_recuperacao_por_tema(
            "PostgreSQL query optimization",
            [["PostgreSQL"], ["query optimization"]],
            [],
            [],
        )

        self.assertEqual(len(consultas), 2)
        self.assertIn("PostgreSQL", consultas[0][0])
        self.assertNotIn("site:", consultas[0][0])

    def test_passive_dns_topic_uses_security_research_domains(self):
        dominios = pesquisador._dominios_secundarios_por_tema(
            "Como analisar registros DNS passivos para investigar domínios suspeitos"
        )

        self.assertIn("unit42.paloaltonetworks.com", dominios)
        self.assertIn("cloudflare.com", dominios)
        self.assertIn("spamhaus.com", dominios)


if __name__ == "__main__":
    unittest.main()
