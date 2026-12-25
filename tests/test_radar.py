import base64
import json
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

from agents import revisor
from pipeline.gerar_radar import _extrair_evidencia_github, _gerar_atualizacao, executar_radar
from radar.images import RadarImageError
from radar.models import RadarSignal
from radar.analysis import avaliar_tendencia
from radar.sources import SourceCollection


CORPO_RADAR_VALIDO = (
    "Este sinal reúne evidências recentes sobre uma ferramenta de desenvolvimento e explica por que merece acompanhamento. "
    "As fontes identificam uma alteração concreta no projeto, mas não demonstram adoção ampla, popularidade ou crescimento contínuo. "
    "A informação descreve o que foi observado e limita as conclusões possíveis."
    "\n\n"
    "Para avaliar a evolução, é necessário acompanhar novas versões, contribuições e documentação em coletas posteriores. "
    "Uma única observação não permite concluir que existe uma tendência consolidada. "
    "A equipe deve comparar dados equivalentes, verificar fontes independentes e atualizar esta página somente quando houver evidências novas."
)
RESUMO_RADAR_VALIDO = "Acompanhamento de evidências recentes, contexto técnico e limitações de interpretação."

class FakeRepository:
    def __init__(self, history=None, recent=False):
        self.history = history or []
        self.recent = recent
        self.signals = []
        self.updates = []

    def historico(self, topic):
        return list(self.history)

    def possui_atualizacao_recente(self, topic, desde):
        return self.recent

    def salvar_sinal(self, signal):
        self.signals.append(signal)

    def salvar_atualizacao(self, update):
        self.updates.append(update)
        return len(self.updates)

    def commit(self):
        pass

    def rollback(self):
        pass


class FakeCollector:
    def __init__(self, signals):
        self.signals = signals

    def collect(self, now):
        return SourceCollection(signals=self.signals)


def sinal(stars=150, *, source_type="github", external_id="1", source_url="https://github.com/acme/tool"):
    agora = datetime.now(timezone.utc)
    return RadarSignal(
        topic="developer tools",
        title=external_id,
        summary="Ferramenta técnica",
        source_type=source_type,
        source_name="GitHub public API" if source_type == "github" else "Independent RSS",
        source_url=source_url,
        observed_at=agora,
        period_start=agora,
        period_end=agora,
        metrics={"stars": stars},
        external_id=external_id,
        raw={"source_role": "independent"} if source_type == "rss" else {},
    )


def sinais_com_independencia():
    return [
        sinal(150, external_id="1", source_url="https://github.com/acme/tool"),
        sinal(250, external_id="2", source_url="https://github.com/acme/tool-two"),
        sinal(12, source_type="rss", external_id="rss-1", source_url="https://independent.example.org/acme-tool"),
        sinal(18, source_type="rss", external_id="rss-2", source_url="https://security-review.example.net/acme-tool"),
    ]


def historico_comparavel():
    return [
        {"source_type": "github", "external_id": "1", "source_url": "https://github.com/acme/tool", "metrics": {"stars": 100}},
        {"source_type": "github", "external_id": "2", "source_url": "https://github.com/acme/tool-two", "metrics": {"stars": 200}},
    ]

class RadarTests(unittest.TestCase):
    def test_generator_limits_radar_update_to_one_primary_visual(self):
        resposta = {
            "titulo": "Nova ferramenta baseada em NestJS",
            "resumo": "Atualização técnica com fonte primária e contexto.",
            "corpo_markdown": "A ferramenta usa NestJS e Python para automação.",
            "itens_visuais": [
                {"nome": "NestJS", "consulta": "NestJS logo"},
                {"nome": "Python", "consulta": "Python logo"},
            ],
        }
        avaliacao = SimpleNamespace(
            classification="sinal_emergente",
            rationale="Há evidência técnica suficiente.",
            limitations=[],
            dimensions={},
        )
        agora = datetime.now(timezone.utc)
        sinais = [SimpleNamespace(period_start=agora, period_end=agora)]

        with patch(
            "pipeline.gerar_radar.gerar_texto_com_metadados",
            return_value={"texto": json.dumps(resposta), "provedor": "gemini"},
        ):
            artigo = _gerar_atualizacao("NestJS AI", sinais, avaliacao, [])

        self.assertEqual(len(artigo["itens_visuais"]), 1)
        self.assertEqual(artigo["itens_visuais"][0]["nome"], "NestJS")
        self.assertEqual(artigo["aviso_visual"], "itens_visuais_excedentes_ignorados")

    def test_github_primary_source_uses_official_api_and_readme(self):
        readme_text = (
            "# Acme Project\n\n"
            "This repository contains the official implementation, installation instructions, "
            "architecture, supported integrations, configuration examples, and usage guidance. "
            "The documentation describes the project behavior and its current capabilities."
        )
        encoded = base64.b64encode(readme_text.encode("utf-8")).decode("ascii")

        class FakeResponse:
            def __init__(self, payload):
                self.payload = payload

            def raise_for_status(self):
                return None

            def json(self):
                return self.payload

        respostas = [
            FakeResponse({
                "full_name": "acme/project",
                "description": "Official Acme project",
                "language": "Python",
                "topics": ["developer-tools"],
                "created_at": "2026-01-01T00:00:00Z",
                "updated_at": "2026-12-24T00:00:00Z",
                "stargazers_count": 42,
                "forks_count": 7,
                "html_url": "https://github.com/acme/project",
            }),
            FakeResponse({"encoding": "base64", "content": encoded}),
        ]

        with patch("pipeline.gerar_radar.requests.get", side_effect=respostas) as request:
            evidencia = _extrair_evidencia_github("https://github.com/acme/project")

        self.assertTrue(evidencia["fonte_extraida"])
        self.assertEqual(evidencia["source_role"], "primaria")
        self.assertIn(readme_text, evidencia["conteudo_fonte"])
        self.assertIn("42", evidencia["conteudo_fonte"])
        self.assertEqual(request.call_count, 2)


    def test_unrelated_repositories_do_not_create_historical_growth(self):
        agora = datetime.now(timezone.utc)
        sinais = [
            sinal(300, external_id="repo-a", source_url="https://github.com/acme/repo-a"),
            sinal(500, external_id="repo-b", source_url="https://github.com/acme/repo-b"),
            sinal(25, source_type="rss", external_id="news-a", source_url="https://independent.example.org/topic"),
        ]
        historico = [
            {"source_type": "github", "external_id": "old-repo-a", "source_url": "https://github.com/other/repo-a", "metrics": {"stars": 10}, "observed_at": agora},
            {"source_type": "github", "external_id": "old-repo-b", "source_url": "https://github.com/other/repo-b", "metrics": {"stars": 20}, "observed_at": agora},
        ]
        avaliacao = avaliar_tendencia("developer tools", sinais, historico)
        self.assertEqual(avaliacao.classification, "sinal_emergente")
        self.assertEqual(avaliacao.dimensions["crescimento"], 0.0)
        self.assertTrue(avaliacao.approved_for_editorial)
        self.assertTrue(any("histórico comparável" in item for item in avaliacao.limitations))

    def test_multiple_github_repositories_are_not_independent_sources(self):
        sinais = [
            sinal(150, external_id="repo-a", source_url="https://github.com/acme/repo-a"),
            sinal(200, external_id="repo-b", source_url="https://github.com/acme/repo-b"),
        ]
        avaliacao = avaliar_tendencia("developer tools", sinais, [])
        self.assertEqual(avaliacao.classification, "evidencia_insuficiente")
        self.assertFalse(avaliacao.approved_for_editorial)
        self.assertTrue(any("fontes independentes" in item for item in avaliacao.limitations))

    def test_recent_update_blocks_another_editorial_update_within_24_hours(self):
        repo = FakeRepository(recent=True)
        with patch("pipeline.gerar_radar._gerar_atualizacao") as generate:
            result = executar_radar(repository=repo, collector=FakeCollector(sinais_com_independencia()))
        self.assertEqual(result["atualizacoes_aprovadas"], 0)
        self.assertEqual(result["topicos_sem_evidencia"], 1)
        generate.assert_not_called()
        self.assertEqual(repo.updates, [])

    def test_first_snapshot_does_not_claim_growth_or_generate_update(self):
        repo = FakeRepository()
        with patch("pipeline.gerar_radar._gerar_atualizacao") as generate:
            result = executar_radar(repository=repo, collector=FakeCollector([sinal()]))
        self.assertEqual(result["coletados"], 1)
        self.assertEqual(result["atualizacoes_aprovadas"], 0)
        generate.assert_not_called()
        self.assertEqual(len(repo.signals), 1)

    def test_first_snapshot_can_publish_only_as_emerging_signal_with_independent_sources(self):
        repo = FakeRepository()
        signal_a = sinal()
        signal_b = RadarSignal(
            topic="developer tools",
            title="Acme Tool coverage",
            summary="Another independent technical source",
            source_type="rss",
            source_name="Independent Tech",
            source_url="https://independent.example.org/acme-tool",
            external_id="rss-2",
            observed_at=signal_a.observed_at,
            period_start=signal_a.period_start,
            period_end=signal_a.period_end,
            metrics={},
            raw={"source_role": "independent"},
        )
        signal_c = RadarSignal(
            topic="developer tools",
            title="Acme Tool security review",
            summary="A second independent technical analysis",
            source_type="rss",
            source_name="Security Review",
            source_url="https://security-review.example.net/acme-tool",
            external_id="rss-3",
            observed_at=signal_a.observed_at,
            period_start=signal_a.period_start,
            period_end=signal_a.period_end,
            metrics={},
            raw={"source_role": "independent"},
        )
        generated = {
            "titulo": "Sinal emergente em ferramentas de desenvolvimento",
            "resumo": RESUMO_RADAR_VALIDO,
            "descricao": CORPO_RADAR_VALIDO,
            "itens_visuais": [{"nome": "Acme Tool", "consulta": "Acme Tool"}],
            "categoria": "Radar Tech",
            "classificacao": "sinal_emergente",
            "justificativa_editorial": "Duas fontes independentes, sem histórico comparável.",
            "fontes": ["https://github.com/acme/tool", "https://independent.example.org/acme-tool", "https://security-review.example.net/acme-tool"],
            "periodo_analisado": {},
            "indicadores": {},
            "limitacoes": ["sem histórico comparável"],
        }
        evidencias = [
            {"url": "https://github.com/acme/tool", "source_type": "github", "fonte_extraida": True, "conteudo_fonte": "Evidence one with enough extracted technical detail to validate the source independently."},
            {"url": "https://independent.example.org/acme-tool", "source_type": "rss", "source_role": "independent", "fonte_extraida": True, "conteudo_fonte": "Evidence two with enough independent editorial context to validate the source thoroughly."},
            {"url": "https://security-review.example.net/acme-tool", "source_type": "rss", "source_role": "independent", "fonte_extraida": True, "conteudo_fonte": "Evidence three with a separate security analysis and independent editorial context."},
        ]
        revisado = {
            "titulo": generated["titulo"],
            "conteudo_markdown": generated["descricao"],
            "evidencias": evidencias,
            "verificacao_factual": {"estado": "ok", "aprovada": True, "afirmacoes": [
                {"texto": "Há fontes relacionadas", "suportada": True, "fonte": "https://github.com/acme/tool"}
            ]},
        }
        with (
            patch("pipeline.gerar_radar._extrair_evidencias", return_value=evidencias),
            patch("pipeline.gerar_radar._gerar_atualizacao", return_value=generated),
            patch("pipeline.gerar_radar.buscar_imagens_radar", return_value=[{
                "produto": "Acme Tool", "imagem_url": "https://img.example/acme.jpg",
                "imagem_alt": "Acme Tool", "imagem_fonte": "Openverse",
                "imagem_autor": "Autor", "imagem_credito_url": "https://openverse.org/",
                "imagem_licenca": "by", "imagem_licenca_url": "https://creativecommons.org/licenses/by/4.0/",
            }]),
            patch("pipeline.gerar_radar.revisor.revisar_artigo", return_value=revisado),
        ):
            result = executar_radar(repository=repo, collector=FakeCollector([signal_a, signal_b, signal_c]))

        self.assertEqual(result["atualizacoes_aprovadas"], 1, result)
        self.assertEqual(repo.updates[0].classificacao, "sinal_emergente")
        self.assertTrue(any("sem histórico comparável" in item for item in repo.updates[0].limitacoes))
        self.assertEqual(repo.updates[0].status, "aprovado")
        self.assertTrue(any(
            item.get("tipo") == "imagem_item_visual"
            for item in repo.updates[0].evidencias
        ))

    def test_comparable_history_allows_only_verified_update(self):
        repo = FakeRepository(historico_comparavel())
        generated = {
            "titulo": "Sinal emergente em ferramentas de desenvolvimento",
            "resumo": RESUMO_RADAR_VALIDO,
            "itens_visuais": [{"nome": "Acme Tool", "consulta": "Acme Tool"}],
            "descricao": CORPO_RADAR_VALIDO,
            "categoria": "Radar Tech",
            "classificacao": "tendencia_em_crescimento",
            "justificativa_editorial": "Histórico comparável.",
            "fontes": ["https://github.com/acme/tool"],
            "periodo_analisado": {},
            "indicadores": {},
            "limitacoes": [],
        }
        imagens = [{"produto": "Acme Tool", "imagem_url": "https://img.example/acme.jpg",
                    "imagem_alt": "Acme Tool", "imagem_fonte": "Openverse",
                    "imagem_autor": "Autor", "imagem_credito_url": "https://openverse.org/",
                    "imagem_licenca": "by", "imagem_licenca_url": "https://creativecommons.org/licenses/by/4.0/"}]
        revisado = {
            "titulo": generated["titulo"],
            "conteudo_markdown": CORPO_RADAR_VALIDO,
            "evidencias": [
                {"url": "https://github.com/acme/tool", "source_type": "github", "fonte_extraida": True, "conteudo_fonte": "Fato técnico extraído do repositório oficial com contexto suficiente para verificação."},
                {"url": "https://independent.example.org/acme-tool", "source_type": "rss", "source_role": "independent", "fonte_extraida": True, "conteudo_fonte": "Confirmação independente extraída de publicação técnica externa com contexto suficiente."},
                {"url": "https://security-review.example.net/acme-tool", "source_type": "rss", "source_role": "independent", "fonte_extraida": True, "conteudo_fonte": "Segunda publicação técnica independente apresenta análise própria, descreve a implementação observada e acrescenta contexto verificável sobre o projeto."},
                {"url": "https://security-review.example.net/acme-tool", "source_type": "rss", "source_role": "independent", "fonte_extraida": True, "conteudo_fonte": "Segunda publicação independente apresenta apuração própria, descreve os fatos técnicos e acrescenta contexto verificável para a avaliação editorial."},
                {"url": "https://security-review.example.net/acme-tool", "source_type": "rss", "source_role": "independent", "fonte_extraida": True, "conteudo_fonte": "Segunda confirmação independente apresenta análise técnica própria, contextualiza os fatos observados e acrescenta evidências editoriais verificáveis."},
            ],
            "verificacao_factual": {"estado": "ok", "aprovada": True, "afirmacoes": [{"texto": "Descrição factual", "suportada": True, "fonte": "https://github.com/acme/tool"}]},
        }
        with (
            patch("pipeline.gerar_radar._extrair_evidencias", return_value=revisado["evidencias"]),
            patch("pipeline.gerar_radar._gerar_atualizacao", return_value=generated),
            patch("pipeline.gerar_radar.buscar_imagens_radar", return_value=imagens),
            patch("pipeline.gerar_radar.revisor.revisar_artigo", return_value=revisado),
        ):
            result = executar_radar(repository=repo, collector=FakeCollector(sinais_com_independencia()))
        self.assertEqual(result["atualizacoes_aprovadas"], 1, result)
        self.assertEqual(repo.updates[0].status, "aprovado")
        self.assertEqual(repo.updates[0].classificacao, "sinal_emergente")
        self.assertEqual(repo.updates[0].classificacao, "sinal_emergente")

    def test_missing_specific_image_blocks_publication(self):
        repo = FakeRepository(historico_comparavel())
        generated = {
            "titulo": "Acme Tool no Radar",
            "resumo": RESUMO_RADAR_VALIDO,
            "descricao": CORPO_RADAR_VALIDO,
            "itens_visuais": [{"nome": "Acme Tool", "consulta": "Acme Tool"}],
            "categoria": "Radar Tech",
            "classificacao": "tendencia_em_crescimento",
            "justificativa_editorial": "Histórico comparável.",
            "fontes": ["https://github.com/acme/tool"],
            "periodo_analisado": {},
            "indicadores": {},
            "limitacoes": [],
        }
        revisado = {
            "titulo": generated["titulo"],
            "conteudo_markdown": CORPO_RADAR_VALIDO,
            "evidencias": [
                {"url": "https://github.com/acme/tool", "source_type": "github", "fonte_extraida": True, "conteudo_fonte": "Fato técnico extraído do repositório oficial com contexto suficiente para verificação."},
                {"url": "https://independent.example.org/acme-tool", "source_type": "rss", "source_role": "independent", "fonte_extraida": True, "conteudo_fonte": "Confirmação independente extraída de publicação técnica externa com contexto suficiente."},
                {"url": "https://security-review.example.net/acme-tool", "source_type": "rss", "source_role": "independent", "fonte_extraida": True, "conteudo_fonte": "Segunda confirmação independente com análise técnica e contexto editorial próprios."},
            ],
            "verificacao_factual": {"estado": "ok", "aprovada": True, "afirmacoes": [{"texto": "Descrição factual", "suportada": True, "fonte": "https://github.com/acme/tool"}]},
        }
        with (
            patch("pipeline.gerar_radar._extrair_evidencias", return_value=revisado["evidencias"]),
            patch("pipeline.gerar_radar._gerar_atualizacao", return_value=generated),
            patch("pipeline.gerar_radar.buscar_imagens_radar", side_effect=RadarImageError("imagem específica ausente")),
            patch("pipeline.gerar_radar.revisor.revisar_artigo", return_value=revisado),
        ):
            result = executar_radar(repository=repo, collector=FakeCollector(sinais_com_independencia()))

        self.assertEqual(result["atualizacoes_aprovadas"], 0, result)
        self.assertEqual(result["atualizacoes_sem_imagem"], 1)
        self.assertEqual(result["atualizacoes_rejeitadas"], 1)
        self.assertEqual(repo.updates[0].status, "rejeitado")
        self.assertTrue(repo.updates[0].verificacao_factual["publicacao_bloqueada"])

    def test_radar_description_reaches_real_factual_verifier(self):
        repo = FakeRepository(historico_comparavel())
        descricao = (
            "Acme Tool é um projeto público de desenvolvimento. O repositório disponibiliza código e documentação para consulta. "
            "Esses elementos confirmam a existência do projeto, mas não demonstram adoção ampla, popularidade ou crescimento contínuo. "
            "A observação descreve somente o que foi verificado nas fontes disponíveis.\n\n"
            "Para avaliar sua evolução, é necessário acompanhar novas versões, contribuições e documentação em coletas posteriores. "
            "Uma única observação não permite concluir que existe uma tendência consolidada. "
            "A equipe deve comparar dados equivalentes e verificar fontes independentes antes de afirmar mudanças de adoção."
        )
        generated = {
            "titulo": "Acme Tool no Radar",
            "resumo": RESUMO_RADAR_VALIDO,
            "descricao": descricao,
            "itens_visuais": [{"nome": "Acme Tool", "consulta": "Acme Tool"}],
            "categoria": "Radar Tech",
            "classificacao": "tendencia_em_crescimento",
            "justificativa_editorial": "Histórico comparável.",
            "fontes": ["https://github.com/acme/tool"],
            "periodo_analisado": {},
            "indicadores": {},
            "limitacoes": [],
        }
        evidencias = [
            {
                "url": "https://github.com/acme/tool",
                "source_type": "github",
                "fonte_extraida": True,
                "conteudo_fonte": "Projeto público com código, documentação e detalhes técnicos suficientes para validar sua existência.",
            },
            {
                "url": "https://independent.example.org/acme-tool",
                "source_type": "rss",
                "source_role": "independent",
                "fonte_extraida": True,
                "conteudo_fonte": "Publicação técnica independente que descreve o projeto e contextualiza a informação apresentada.",
            },
            {
                "url": "https://security-review.example.net/acme-tool",
                "source_type": "rss",
                "source_role": "independent",
                "fonte_extraida": True,
                "conteudo_fonte": "Segunda publicação técnica independente apresenta análise própria do projeto, descreve a implementação observada e acrescenta contexto verificável.",

            },
        ]
        prompts = []

        def responder_llm(prompt):
            prompts.append(prompt)
            if "Verifique o artigo abaixo" in prompt:
                return (
                    '{"afirmacoes":[{"texto":"Acme Tool é um projeto público",'
                    '"suportada":true,"fonte":"https://github.com/acme/tool"}]}'
                )
            return descricao

        with (
            patch("pipeline.gerar_radar._extrair_evidencias", return_value=evidencias),
            patch("pipeline.gerar_radar._gerar_atualizacao", return_value=generated),
            patch("pipeline.gerar_radar.buscar_imagens_radar", return_value=[{
                "produto": "Acme Tool", "imagem_url": "https://img.example/acme.jpg",
                "imagem_alt": "Acme Tool", "imagem_fonte": "Openverse",
                "imagem_autor": "Autor", "imagem_credito_url": "https://openverse.org/",
                "imagem_licenca": "by", "imagem_licenca_url": "https://creativecommons.org/licenses/by/4.0/",
            }]),
            patch("agents.revisor.gerar_texto", side_effect=responder_llm),
        ):
            result = executar_radar(repository=repo, collector=FakeCollector(sinais_com_independencia()))

        self.assertEqual(result["atualizacoes_aprovadas"], 1, result)
        self.assertEqual(repo.updates[0].status, "aprovado")
        self.assertIn(descricao, prompts[0])
        self.assertEqual(repo.updates[0].descricao, descricao)
        self.assertEqual(len(prompts), 3)  # verificação inicial, revisão editorial e verificação final

    def test_empty_factual_claims_are_never_approved(self):
        artigo = {
            "descricao": "Texto factual do Radar para verificação.",
            "evidencias": [{
                "url": "https://github.com/acme/tool",
                "fonte_extraida": True,
                "conteudo_fonte": "Evidência pública.",
            }],
        }
        with patch("agents.revisor.gerar_texto", return_value='{"afirmacoes": []}') as llm:
            resultado = revisor.verificar_artigo(artigo)

        self.assertEqual(resultado["estado"], "erro")
        self.assertEqual(resultado["erro"], "resposta_verificacao_invalida")
        self.assertEqual(resultado["afirmacoes"], [])
        self.assertFalse(resultado.get("aprovada", False))
        self.assertEqual(llm.call_count, 2)  # uma tentativa e um retry

    def test_factual_rejection_is_persisted_as_rejected_and_not_approved(self):
        repo = FakeRepository(historico_comparavel())
        generated = {"titulo": "Atualização", "resumo": "R", "descricao": "D",
                     "itens_visuais": [{"nome": "Acme Tool", "consulta": "Acme Tool"}],
                     "fontes": [], "periodo_analisado": {}, "indicadores": {}, "limitacoes": []}
        imagens = [{"produto": "Acme Tool", "imagem_url": "https://img.example/acme.jpg",
                    "imagem_alt": "Acme Tool", "imagem_fonte": "Openverse",
                    "imagem_autor": "Autor", "imagem_credito_url": "https://openverse.org/",
                    "imagem_licenca": "by", "imagem_licenca_url": "https://creativecommons.org/licenses/by/4.0/"}]
        revisado = {
            "titulo": "Atualização",
            "conteudo_markdown": "D",
            "evidencias": [
                {"url": "https://github.com/acme/tool", "source_type": "github", "fonte_extraida": True, "conteudo_fonte": "Fato técnico extraído do repositório oficial com contexto suficiente para verificação."},
                {"url": "https://independent.example.org/acme-tool", "source_type": "rss", "source_role": "independent", "fonte_extraida": True, "conteudo_fonte": "Confirmação independente extraída de publicação técnica externa com contexto suficiente."},
                {"url": "https://security-review.example.net/acme-tool", "source_type": "rss", "source_role": "independent", "fonte_extraida": True, "conteudo_fonte": "Segunda publicação técnica independente apresenta análise própria, descreve a implementação observada e acrescenta contexto verificável sobre o projeto."},
            ],
            "verificacao_factual": {"estado": "ok", "aprovada": False, "afirmacoes": [{"suportada": False}]},
        }
        with patch("pipeline.gerar_radar._extrair_evidencias", return_value=revisado["evidencias"]), \
             patch("pipeline.gerar_radar._gerar_atualizacao", return_value=generated), \
             patch("pipeline.gerar_radar.buscar_imagens_radar", return_value=imagens), \
             patch("pipeline.gerar_radar.revisor.revisar_artigo", return_value=revisado):
            result = executar_radar(repository=repo, collector=FakeCollector(sinais_com_independencia()))
        self.assertEqual(result["atualizacoes_aprovadas"], 0)
        self.assertEqual(result["atualizacoes_rejeitadas"], 1)
        self.assertEqual(repo.updates[0].status, "rejeitado")


if __name__ == "__main__":
    unittest.main()
