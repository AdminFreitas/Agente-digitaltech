"""Homologação de integração: executa o pipeline inteiro e persiste rascunho no Neon dev.

Os serviços externos de pesquisa, geração, revisão e capa são determinísticos/mocados
para não consumir APIs pagas. O pipeline, quality gate, resolução de categoria e
repositório SQL são reais. O registro de teste é removido após a verificação.
"""
import os
import unittest
from uuid import uuid4
from unittest.mock import patch

from sqlalchemy import text

from config.database import SessionLocal
from pipeline import gerar_investigacoes as pipeline


def _artigo_fixture(slug: str) -> dict:
    corpo = """## Contexto e objetivo

A autenticação multifator acrescenta uma etapa de verificação à senha e reduz a dependência de um único segredo. A escolha do método precisa considerar o risco do ambiente, a experiência das pessoas e a capacidade de recuperação da conta. Em uma aplicação corporativa, por exemplo, o acesso administrativo exige controles mais fortes do que uma conta de leitura. A análise deve separar a proteção oferecida pelo mecanismo da qualidade da implementação, porque uma política mal configurada pode criar uma falsa sensação de segurança.

## Aplicação prática e etapas

Na prática, a implantação começa pelo inventário de contas, sistemas críticos e fluxos de recuperação. As etapas recomendadas são habilitar o segundo fator para administradores, definir métodos aceitos, proteger códigos de recuperação e registrar eventos de autenticação. Um exemplo operacional é exigir uma chave física para contas privilegiadas e permitir um aplicativo autenticador para usuários comuns, desde que exista um procedimento seguro para perda do dispositivo. A equipe deve testar o fluxo de entrada e recuperação antes de ampliar a política para toda a organização.

## Comparação dos métodos

A comparação entre SMS, aplicativos autenticadores e chaves de segurança precisa considerar resistência a phishing, disponibilidade e suporte. O SMS é simples, mas depende da segurança da linha telefônica. Aplicativos autenticadores reduzem essa dependência, enquanto chaves físicas compatíveis com padrões modernos oferecem proteção mais forte contra páginas falsas. A alternativa adequada varia conforme o impacto de uma conta comprometida, o orçamento operacional e a capacidade de atendimento. Não existe um método que elimine a necessidade de monitoramento e resposta a incidentes.

## Limitações e cuidados

As limitações incluem dispositivos perdidos, contas de recuperação frágeis, exceções permanentes e dependência de fornecedores. Os riscos aumentam quando equipes compartilham códigos, aprovam notificações sem conferir o contexto ou mantêm contas privilegiadas fora da política. A organização deve documentar exceções, revisar acessos periodicamente e acompanhar tentativas anormais. Também é importante manter procedimentos de contingência testados, sem transformar a recuperação em um caminho mais fácil do que a autenticação principal.

## Critérios de validação

A validação deve medir cobertura de contas, adoção dos métodos fortes, falhas de autenticação e tempo de recuperação. Um cenário de teste deve incluir usuário comum, administrador, dispositivo perdido e tentativa de phishing simulada em ambiente controlado. A equipe compara os resultados com a política aprovada e registra as limitações encontradas. A aplicação gradual permite corrigir problemas sem enfraquecer os controles, e a revisão contínua mantém a configuração alinhada às mudanças do ambiente.
"""
    return {
        "slug": slug,
        "titulo": "Homologação técnica: autenticação multifator e controles de acesso",
        "excerpt": "Registro técnico temporário para verificar o fluxo investigativo, a rastreabilidade das fontes e a persistência de rascunhos no Neon de desenvolvimento.",
        "subtitulo": "Validação controlada do pipeline de Investigação Digital",
        "conteudo_markdown": corpo,
        "editoria_destaque": False,
        "titulo_seo": "Autenticação multifator e proteção de contas",
        "meta_description": "Entenda como escolher métodos de autenticação multifator, proteger contas e testar a recuperação de acesso.",
        "keyword_principal": "autenticação multifator",
        "intencao_busca": "informacional",
        "keywords_secundarias": ["chaves de segurança", "proteção de contas"],
        "tags": ["segurança", "autenticação", "controle de acesso"],
        "og_titulo": "Autenticação multifator: guia de implantação",
        "og_description": "Veja como implantar autenticação multifator, reduzir riscos e validar a recuperação segura das contas.",
        "imagem_alt": "Ilustração técnica de autenticação multifator e proteção de contas",
    }


@unittest.skipUnless(
    os.getenv("DATABASE_URL") and os.getenv("INVESTIGACAO_HOMOLOGACAO") == "1",
    "Requer DATABASE_URL apontando para security-hardening-dev e INVESTIGACAO_HOMOLOGACAO=1",
)
class PipelineNeonIntegrationTests(unittest.TestCase):
    def test_pipeline_completo_persiste_rascunho_e_nao_publica(self):
        if SessionLocal is None:
            self.fail("SessionLocal não foi configurada para o Neon de desenvolvimento")

        # A persistência de tags depende da migration 007. Não iniciar o
        # pipeline no Neon dev enquanto a relação artigo_tags não existir.
        with SessionLocal() as db:
            tags_disponiveis = db.execute(
                text("SELECT to_regclass('public.artigo_tags') IS NOT NULL")
            ).scalar()
        if not tags_disponiveis:
            self.skipTest(
                "Migration 007 ainda não aplicada no Neon dev; "
                "persistência investigativa depende de public.artigo_tags."
            )

        # A homologação não chama provedores externos; valida a política de
        # configuração gratuita sem exigir nem expor uma chave de API.
        self.assertEqual(os.getenv("FALLBACK_ORDER", "").strip().lower(), "openrouter")
        self.assertTrue(os.getenv("OPENROUTER_MODEL", "").endswith(":free"))
        modelos_fallback = [
            item.strip()
            for item in os.getenv("OPENROUTER_FALLBACK_MODELS", "").split(",")
            if item.strip()
        ]
        self.assertTrue(modelos_fallback)
        self.assertTrue(
            all(model.endswith(":free") or model == "openrouter/free"
                for model in modelos_fallback)
        )

        identificador = uuid4().hex[:12]
        tema = (
            "Homologação de autenticação multifator e controles de acesso "
            f"em ambiente de desenvolvimento {identificador}"
        )
        slug = f"homologacao-investigacao-{identificador}"
        artigo = _artigo_fixture(slug)
        evidencias = [
            {
                "url": "https://www.nist.gov/example-mfa-guidance",
                "titulo": "Orientação técnica NIST sobre autenticação",
                "site_fonte": "NIST",
                "fonte_extraida": True,
                "conteudo_fonte": "Documento institucional de referência sobre autenticação multifator e gestão de credenciais.",
            },
            {
                "url": "https://www.reuters.com/example-security-report",
                "titulo": "Reportagem independente sobre segurança digital",
                "site_fonte": "Reuters",
                "fonte_extraida": True,
                "conteudo_fonte": "Reportagem contextual sobre incidentes e adoção de controles de autenticação.",
            },
        ]
        briefing = {"estado_pesquisa": "ok", "problemas": [], "evidencias": evidencias}

        def revisar(valor, briefing=None):
            valor["verificacao_factual"] = {"estado": "ok", "aprovada": True}
            return valor

        capa = {
            "imagem_url": f"https://digitaltech.digital/homologacao/{identificador}.webp",
            "imagem_alt": "Imagem temporária de homologação técnica",
            "imagem_autor": "DigitalTech QA",
            "imagem_link": "https://digitaltech.digital/",
            "imagem_fonte": "fixture_homologacao",
            "imagem_query": "homologacao",
        }

        try:
            with (
                patch.object(pipeline.pesquisador, "pesquisar_tema", return_value=briefing),
                patch.object(pipeline.editor, "gerar_artigo_base", return_value=artigo),
                patch.object(pipeline.revisor, "revisar_artigo", side_effect=revisar),
                patch.object(pipeline.revisor, "verificar_artigo", return_value={"estado": "ok", "aprovada": True}),
                patch.object(pipeline.seo, "otimizar_seo", side_effect=lambda valor, imagem=None: valor),
                patch.object(pipeline, "criar_capa_artigo", return_value=capa),
                patch.object(pipeline.publisher, "publicar") as publicar,
            ):
                resultado = pipeline.gerar_e_processar_investigacao(
                    tema=tema,
                    subcategoria_slug="laboratorio-hacker",
                    publicar_imediatamente=False,
                )

            self.assertEqual(resultado["slug"], slug)
            self.assertEqual(resultado["status"], "rascunho")
            self.assertTrue(resultado["validacao_editorial"]["aprovada"])
            self.assertTrue(resultado["corroboracao"]["aprovada"])
            publicar.assert_not_called()

            with SessionLocal() as db:
                registro = db.execute(
                    text("""
                        SELECT a.id, a.status, a.subtitulo, a.fontes, a.evidencias,
                               a.editoria_destaque, c.slug AS categoria_slug
                        FROM artigos a
                        JOIN categorias c ON c.id = a.categoria_id
                        WHERE a.slug = :slug
                    """),
                    {"slug": slug},
                ).mappings().one()
                self.assertEqual(registro["status"], "rascunho")
                self.assertEqual(registro["categoria_slug"], "laboratorio-hacker")
                self.assertIsNotNone(registro["subtitulo"])
                self.assertEqual(len(registro["fontes"]), 2)
                self.assertEqual(len(registro["evidencias"]), 2)
                self.assertFalse(registro["editoria_destaque"])
        finally:
            # Remove somente o rascunho criado por este teste, nunca conteúdo real.
            with SessionLocal() as db:
                db.execute(
                    text("""
                        DELETE FROM artigos
                        WHERE slug = :slug
                          AND status = 'rascunho'
                          AND titulo = :titulo
                    """),
                    {
                        "slug": slug,
                        "titulo": artigo["titulo"],
                    },
                )
                db.commit()



    def test_publicacao_imediata_chama_publicador_apos_validacoes(self):
        if SessionLocal is None:
            self.fail("SessionLocal não foi configurada para o Neon de desenvolvimento")

        # O journal depende da migration 008. Não aplicar migrations nesta
        # homologação; quando a tabela não existir, manter o teste isolado
        # de journal coberto pelo PostgreSQL descartável do CI.
        with SessionLocal() as db:
            journal_disponivel = db.execute(
                text("SELECT to_regclass('public.automatic_publication_runs') IS NOT NULL")
            ).scalar()
        if not journal_disponivel:
            self.skipTest(
                "Migration 008 ainda não aplicada no Neon dev; "
                "journal permanece coberto pelos testes PostgreSQL isolados."
            )

        identificador = uuid4().hex[:12]
        tema = (
            "Homologação de gestão de segredos e rotação de credenciais "
            f"em serviços internos {identificador}"
        )
        slug = f"homologacao-publicacao-investigacao-{identificador}"
        artigo = _artigo_fixture(slug)
        artigo["titulo"] = f"Homologação técnica de gestão de segredos {identificador}"
        briefing = {
            "estado_pesquisa": "ok",
            "problemas": [],
            "evidencias": [
                {
                    "url": "https://www.nist.gov/example-secrets-guidance",
                    "titulo": "Orientação técnica NIST sobre gestão de credenciais",
                    "site_fonte": "NIST",
                    "fonte_extraida": True,
                    "conteudo_fonte": "Documento institucional de referência sobre gestão de credenciais e rotação de segredos.",
                },
                {
                    "url": "https://www.reuters.com/example-secrets-report",
                    "titulo": "Reportagem independente sobre segurança de credenciais",
                    "site_fonte": "Reuters",
                    "fonte_extraida": True,
                    "conteudo_fonte": "Reportagem contextual sobre incidentes e proteção de credenciais digitais.",
                },
            ],
        }

        def revisar(valor, briefing=None):
            valor["verificacao_factual"] = {"estado": "ok", "aprovada": True}
            return valor

        capa = {
            "imagem_url": f"https://digitaltech.digital/homologacao/{identificador}.webp",
            "imagem_alt": "Imagem temporária de homologação de publicação",
            "imagem_autor": "DigitalTech QA",
            "imagem_link": "https://digitaltech.digital/",
            "imagem_fonte": "fixture_homologacao",
            "imagem_query": "homologacao_publicacao",
        }

        try:
            with (
                patch.object(pipeline.pesquisador, "pesquisar_tema", return_value=briefing),
                patch.object(pipeline.editor, "gerar_artigo_base", return_value=artigo),
                patch.object(pipeline.revisor, "revisar_artigo", side_effect=revisar),
                patch.object(pipeline.revisor, "verificar_artigo", return_value={"estado": "ok", "aprovada": True}),
                patch.object(pipeline.seo, "otimizar_seo", side_effect=lambda valor, imagem=None: valor),
                patch.object(pipeline, "criar_capa_artigo", return_value=capa),
                patch.object(
                    pipeline.publisher,
                    "publicar",
                    return_value={
                        "id": 999,
                        "status": "publicado",
                        "github_url": "https://github.com/AdminFreitas/DigitalTech/test",
                        "blog_url": "https://digitaltech.digital/investigacao-digital/test",
                    },
                ) as publicar,
            ):
                resultado = pipeline.gerar_e_processar_investigacao(
                    tema=tema,
                    subcategoria_slug="laboratorio-hacker",
                    publicar_imediatamente=True,
                )

            self.assertEqual(resultado["status"], "publicado")
            self.assertIsNotNone(resultado["publicacao"])
            publicar.assert_called_once()

            with SessionLocal() as db:
                journal = db.execute(
                    text("""
                        SELECT status, content_id
                        FROM automatic_publication_runs
                        WHERE content_type = 'investigacao' AND slug = :slug
                    """),
                    {"slug": slug},
                ).mappings().one()
                self.assertEqual(journal["status"], "published")
                self.assertIsNotNone(journal["content_id"])
        finally:
            # Remove primeiro o journal exclusivo deste slug de homologação;
            # depois remove somente o artigo temporário ainda em rascunho.
            with SessionLocal() as db:
                db.execute(
                    text("""
                        DELETE FROM automatic_publication_runs
                        WHERE content_type = 'investigacao'
                          AND slug = :slug
                    """),
                    {"slug": slug},
                )
                db.execute(
                    text("""
                        DELETE FROM artigos
                        WHERE slug = :slug
                          AND status = 'rascunho'
                          AND titulo = :titulo
                    """),
                    {
                        "slug": slug,
                        "titulo": artigo["titulo"],
                    },
                )
                db.commit()


if __name__ == "__main__":
    unittest.main()
