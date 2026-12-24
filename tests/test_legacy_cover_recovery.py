import io
import unittest
from PIL import Image

from services.capa_original_service import (
    COVER_SIZE,
    _classificar_assunto_visual,
    _classificar_contexto_visual,
    _gerar_capa_local,
    _normalizar_gerada,
)
from scripts.recuperar_capas_legadas import _validar_texto


class LegacyCoverRecoveryTests(unittest.TestCase):
    def test_each_approved_legacy_topic_has_a_specific_visual_classifier(self):
        casos = {
            "Como modelos de linguagem mudaram o desenvolvimento em 2026": "AI",
            "Padrões assíncronos que todo back-end Python deveria usar": "PYTHON",
            "Saindo do júnior: as habilidades que ninguém te ensina": "CAREER",
            "AGI-64 Restaura jogos Sierra para Commodore 64": "RETRO",
            "Gmail pode ter envolvimento em recebimento errôneo de emails": "EMAIL",
            "Micron e SK Hynix: expansão de memória RAM": "MEMORY",
            "Neko Health abre escritório nos EUA": "HEALTH",
            "DOJ investiga Andreessen Horowitz": "GOVERNANCE",
            "Cursor lança hospedagem de código para competir com GitHub": "CODEHOST",
            "Projeto Palomar: matemática verificada em Lean": "MATH",
            "OWASP Top 10: riscos que equipes front-end precisam conhecer": "SECURITY",
            "PostgreSQL 17: novidades reais e cuidados antes do upgrade": "DATABASE",
            "Edge computing e Workers: quando distribuir a execução faz sentido": "CLOUD",
            "Como funciona o cache HTTP no navegador: Cache-Control e validação": "CACHE",
            "Monitoramento de logs no Kubernetes com Grafana Alloy e Loki": "OBSERVABILITY",
            "TorrentFreak: citação inexistente em pesquisa": "RESEARCH",
        }
        for assunto, esperado in casos.items():
            with self.subTest(assunto=assunto):
                self.assertEqual(_classificar_assunto_visual(assunto), esperado)

    def test_title_subject_overrides_secondary_body_keywords(self):
        self.assertEqual(
            _classificar_contexto_visual(
                "Como modelos de linguagem mudaram o desenvolvimento em 2026",
                "O texto também discute GitHub e hospedagem de código.",
                "Tecnologia",
            ),
            "AI",
        )
        self.assertEqual(
            _classificar_contexto_visual(
                "Projeto Palomar: Registro de Matemática Verificada em Lean",
                "Repositórios públicos no GitHub são parte da infraestrutura.",
                "Pesquisa",
            ),
            "MATH",
        )

    def test_image_credit_fits_the_stricter_articles_column(self):
        from scripts.recuperar_capas_legadas import IMAGE_SOURCE
        self.assertLessEqual(len(IMAGE_SOURCE), 50)

    def test_approved_visuals_generate_valid_1200_by_630_jpeg(self):
        casos = [
            ("Como modelos de linguagem mudaram o desenvolvimento em 2026", "IA e desenvolvimento", "Tecnologia"),
            ("Padrões assíncronos que todo back-end Python deveria usar", "asyncio e TaskGroup", "Programação"),
            ("Saindo do júnior: as habilidades que ninguém te ensina", "carreira de desenvolvedor", "Carreira"),
            ("AGI-64 Restaura jogos Sierra para Commodore 64", "jogos retro", "Games"),
            ("Gmail pode ter envolvimento em recebimento errôneo de emails", "entrega de emails", "Internet"),
            ("Micron e SK Hynix: expansão de memória RAM", "chips de memória HBM", "Hardware"),
            ("Neko Health abre escritório nos EUA", "escaneamento corporal", "Tecnologia"),
            ("DOJ investiga Andreessen Horowitz", "governança corporativa", "Mercado"),
            ("Cursor lança hospedagem de código para competir com GitHub", "repositórios de código", "Desenvolvimento"),
            ("Projeto Palomar: matemática verificada em Lean", "provas formais", "Pesquisa"),
            ("OWASP Top 10: riscos que equipes front-end precisam conhecer", "segurança de aplicações web", "Segurança"),
            ("PostgreSQL 17: novidades reais e cuidados antes do upgrade", "banco de dados PostgreSQL", "Banco de dados"),
            ("Edge computing e Workers: quando distribuir a execução faz sentido", "execução distribuída na borda", "Cloud"),
            ("Como funciona o cache HTTP no navegador: Cache-Control e validação", "cache HTTP e validação", "Desenvolvimento Web"),
            ("Monitoramento de logs no Kubernetes com Grafana Alloy e Loki", "observabilidade de logs Kubernetes", "Infraestrutura"),
            ("TorrentFreak: citação inexistente em pesquisa", "bibliografia e checagem de fontes", "Investigação"),
        ]
        for titulo, tema, categoria in casos:
            with self.subTest(titulo=titulo):
                imagem = _normalizar_gerada(_gerar_capa_local(titulo, tema, categoria))
                with Image.open(io.BytesIO(imagem)) as aberta:
                    self.assertEqual(aberta.size, COVER_SIZE)
                    self.assertEqual(aberta.format, "JPEG")

    def test_allowlist_excludes_records_with_unresolved_editorial_errors(self):
        from scripts.recuperar_capas_legadas import APPROVED

        self.assertEqual(len(APPROVED["artigos"]), 8)
        self.assertEqual(len(APPROVED["noticias"]), 7)
        self.assertEqual(set(APPROVED["artigos"]), {1, 2, 3, 4, 5, 6, 7, 161})
        self.assertNotIn(31, APPROVED["noticias"])
        self.assertNotIn(382, APPROVED["noticias"])

    def test_rejects_malformed_json_content_before_image_generation(self):
        with self.assertRaisesRegex(ValueError, "JSON/frontmatter bruto"):
            _validar_texto("artigos", {
                "id": 1,
                "slug": "modelos-de-linguagem-2026",
                "titulo": "Como funciona o cache do navegador",
                "conteudo_md": '{"titulo":"conteúdo em JSON"}',
                "resumo": "Resumo",
            })

    def test_rejects_news_source_from_unreviewed_domain(self):
        with self.assertRaisesRegex(ValueError, "domínio não confere"):
            _validar_texto("noticias", {
                "id": 34,
                "slug": "neko-health-startup-de-escaneamento-corporal-de-daniel-ek-abre-escritorio-nos-eu",
                "titulo": "Neko Health abre escritório nos EUA",
                "conteudo_md": "Conteúdo editorial " * 20,
                "resumo": "Resumo",
                "url_fonte": "https://example.org/fonte",
            })

    def test_accepts_news_with_audited_primary_editorial_source(self):
        registro = {
            "id": 36,
            "slug": "cursor-lanca-plataforma-de-hospedagem-de-codigo-para-concorrer-com-o-github",
            "titulo": "Cursor lança hospedagem de código para competir com GitHub",
            "conteudo_md": "Conteúdo editorial " * 20,
            "resumo": "Resumo",
            "url_fonte": "https://techcrunch.com/2026/08/18/cursor-origin/",
        }
        _validar_texto("noticias", registro)
        self.assertIn("Conteúdo editorial", registro["tema_visual"])


if __name__ == "__main__":
    unittest.main()
