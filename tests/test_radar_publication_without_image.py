import json
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

from pipeline import gerar_radar
from radar.images import RadarImageError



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
    def __init__(self):
        self.saved_update = None
        self.saved_updates = []
        self.commits = 0

    def historico(self, topic):
        return []

    def salvar_sinal(self, signal):
        pass

    def possui_atualizacao_recente(self, topic, desde):
        return False

    def salvar_atualizacao(self, update):
        self.saved_update = update
        self.saved_updates.append(update)
        return 41 + len(self.saved_updates)

    def commit(self):
        self.commits += 1

    def rollback(self):
        pass


class RadarPublicationWithoutImageTests(unittest.TestCase):
    def setUp(self):
        patcher = patch(
            "pipeline.gerar_radar.pesquisador._descobrir_e_extrair_fontes",
            return_value=([], []),
        )
        patcher.start()
        self.addCleanup(patcher.stop)
    def test_imagem_especifica_ausente_bloqueia_publicacao(self):
        now = datetime(2026, 12, 15, tzinfo=timezone.utc)
        signal = SimpleNamespace(
            topic="ferramentas de desenvolvimento",
            period_start=now,
            period_end=now,
        )
        collector = SimpleNamespace(
            collect=lambda _now: SimpleNamespace(signals=[signal], errors=[])
        )
        repository = FakeRepository()
        evaluation = SimpleNamespace(
            approved_for_editorial=True,
            score=0.9,
            classification="tendencia_identificada",
            rationale="Sinal confirmado em fontes independentes.",
            limitations=[],
            dimensions={"recencia": 0.9},
        )
        source_evidence = [
            {
                "url": "https://github.com/acme/projeto",
                "titulo": "Repositório oficial",
                "source_type": "github",
                "fonte_extraida": True,
                "conteudo_fonte": "Evidência primária verificável sobre o projeto e a alteração técnica observada no repositório.",
            },
            {
                "url": "https://revista-tech.example.org/fonte",
                "titulo": "Fonte técnica independente",
                "source_type": "rss",
                "source_role": "independent",
                "fonte_extraida": True,
                "conteudo_fonte": "Evidência independente verificável que contextualiza a alteração técnica observada.",
            },
            {
                "url": "https://security-review.example.net/fonte",
                "titulo": "Segunda fonte técnica independente",
                "source_type": "rss",
                "source_role": "independent",
                "fonte_extraida": True,
                "conteudo_fonte": "Segunda evidência independente com análise própria e contexto técnico verificável.",
            },
        ]
        generated = {
            "titulo": "Atualização do Radar",
            "resumo": RESUMO_RADAR_VALIDO,
            "descricao": CORPO_RADAR_VALIDO,
            "itens_visuais": [{"nome": "Ferramenta X", "consulta": "Ferramenta X"}],
            "categoria": "Radar Tech",
            "classificacao": "tendencia_identificada",
            "justificativa_editorial": evaluation.rationale,
            "fontes": ["https://example.org/fonte"],
            "periodo_analisado": {"inicio": now.isoformat(), "fim": now.isoformat()},
            "indicadores": evaluation.dimensions,
            "limitacoes": [],
        }

        with (
            patch.object(gerar_radar, "avaliar_tendencia", return_value=evaluation),
            patch.object(gerar_radar, "_extrair_evidencias", return_value=source_evidence),
            patch.object(gerar_radar, "_gerar_atualizacao", return_value=generated),
            patch.object(gerar_radar, "buscar_imagens_radar", side_effect=RadarImageError(
                "imagem_especifica_nao_encontrada:Ferramenta X"
            )),
            patch.object(gerar_radar.revisor, "revisar_artigo", return_value={
                "verificacao_factual": {"estado": "ok", "aprovada": True}
            }),
        ):
            result = gerar_radar.executar_radar(
                repository=repository,
                collector=collector,
                now=now,
                max_updates=1,
            )

        self.assertEqual(result["atualizacoes_aprovadas"], 0)
        self.assertEqual(result["atualizacoes_sem_imagem"], 1)
        self.assertEqual(result["atualizacoes_rejeitadas"], 1, result)
        self.assertEqual(result["ids"], [42])
        self.assertIsNotNone(repository.saved_update)
        self.assertEqual(repository.saved_update.categoria, "Radar Tech")
        self.assertEqual(repository.saved_update.status, "rejeitado")
        self.assertEqual(
            repository.saved_update.verificacao_factual["estado_visual"],
            "reprovado",
        )
        self.assertEqual(len(repository.saved_update.evidencias), len(source_evidence))
        for original, salvo in zip(source_evidence, repository.saved_update.evidencias):
            for chave, valor in original.items():
                self.assertEqual(salvo.get(chave), valor)
        self.assertEqual(repository.saved_update.evidencias[0]["source_role"], "primary")
        self.assertEqual(repository.saved_update.evidencias[0]["papel_fonte"], "primary")
        self.assertTrue(repository.saved_update.verificacao_factual["publicacao_bloqueada"])


    def test_editorial_quality_failure_is_persisted_as_rejected_with_reason(self):
        now = datetime(2026, 12, 15, tzinfo=timezone.utc)
        signal = SimpleNamespace(topic="ferramentas de desenvolvimento", period_start=now, period_end=now)
        collector = SimpleNamespace(collect=lambda _now: SimpleNamespace(signals=[signal], errors=[]))
        repository = FakeRepository()
        evaluation = SimpleNamespace(
            approved_for_editorial=True, score=0.9, classification="sinal_emergente",
            rationale="Sinal observado em fonte verificável.", limitations=[],
            dimensions={"recencia": 0.9},
        )
        evidence = [
            {
                "url": "https://github.com/acme/projeto",
                "source_type": "github",
                "fonte_extraida": True,
                "conteudo_fonte": "Documentação técnica primária extraída e verificada com contexto suficiente para análise.",
            },
            {
                "url": "https://revista-tech.example.org/fonte",
                "source_type": "rss",
                "source_role": "independent",
                "fonte_extraida": True,
                "conteudo_fonte": "Confirmação editorial independente extraída e verificada com contexto suficiente.",
            },
            {
                "url": "https://security-review.example.net/fonte",
                "source_type": "rss",
                "source_role": "independent",
                "fonte_extraida": True,
                "conteudo_fonte": "Segunda confirmação editorial independente com contexto técnico próprio, descrição verificável dos impactos e detalhes adicionais obtidos por apuração separada.",
            },
        ]
        generated = {
            "titulo": "Atualização técnica em ferramenta de desenvolvimento",
            "resumo": RESUMO_RADAR_VALIDO,
            "descricao": "Texto curto sem desenvolvimento suficiente.",
            "itens_visuais": [{"nome": "Ferramenta X", "consulta": "Ferramenta X"}],
            "categoria": "Radar Tech",
            "classificacao": "sinal_emergente",
            "justificativa_editorial": evaluation.rationale,
            "fontes": ["https://example.org/fonte"],
            "periodo_analisado": {},
            "indicadores": {},
            "limitacoes": [],
        }
        with (
            patch.object(gerar_radar, "avaliar_tendencia", return_value=evaluation),
            patch.object(gerar_radar, "_extrair_evidencias", return_value=evidence),
            patch.object(gerar_radar, "_gerar_atualizacao", return_value=generated),
            patch.object(gerar_radar, "buscar_imagens_radar", return_value=[{
                "produto": "Ferramenta X", "imagem_url": "https://img.example/tool.jpg",
                "imagem_alt": "Ferramenta X", "imagem_fonte": "Openverse",
                "imagem_autor": "Autor", "imagem_credito_url": "https://openverse.org/",
                "imagem_licenca": "by", "imagem_licenca_url": "https://creativecommons.org/licenses/by/4.0/",
            }]),
            patch.object(gerar_radar.revisor, "revisar_artigo", return_value={
                "conteudo_markdown": generated["descricao"],
                "verificacao_factual": {"estado": "ok", "aprovada": True},
            }),
        ):
            result = gerar_radar.executar_radar(
                repository=repository, collector=collector, now=now, max_updates=1
            )

        self.assertEqual(result["atualizacoes_aprovadas"], 0)
        self.assertEqual(result["atualizacoes_rejeitadas"], 1)
        self.assertEqual(repository.saved_update.status, "rejeitado")
        self.assertEqual(repository.saved_update.verificacao_factual["estado_editorial"], "reprovado")
        self.assertIn("qualidade_editorial_reprovada", repository.saved_update.verificacao_factual["erro_editorial"])

    def test_item_visual_inconsistente_nao_invalida_conteudo_editorial(self):
        now = datetime(2026, 12, 15, tzinfo=timezone.utc)
        evaluation = SimpleNamespace(
            classification="tendencia_identificada",
            rationale="Sinal confirmado em fontes independentes.",
            limitations=[],
            dimensions={"recencia": 0.9},
        )
        signal = SimpleNamespace(period_start=now, period_end=now)
        evidence = [{
            "url": "https://example.org/fonte",
            "fonte_extraida": True,
            "conteudo_fonte": "A documentação técnica descreve o funcionamento e as alterações do projeto.",
        }]
        response = {
            "titulo": "Atualização do Radar sobre ferramenta técnica",
            "resumo": "Acompanhamento de evidências técnicas recentes e suas limitações.",
            "corpo_markdown": (
                "O projeto Ferramenta X apresentou uma atualização técnica que merece acompanhamento. "
                "A documentação disponível descreve mudanças no funcionamento, mas ainda não demonstra "
                "adoção ampla nem crescimento contínuo.\n\n"
                "O sinal deve ser interpretado com cautela. Novas coletas precisam verificar se outras "
                "fontes independentes confirmam a evolução e se surgem métricas comparáveis ao longo do tempo. "
                "Até que exista essa confirmação, a publicação deve descrever apenas o que foi observado, "
                "explicar as limitações e evitar conclusões sobre popularidade ou adoção pelo mercado."
            ),
            "itens_visuais": [{"nome": "Modelo Y inexistente no texto", "consulta": "Modelo Y"}],
        }

        with patch.object(
            gerar_radar,
            "gerar_texto_com_metadados",
            return_value={"texto": json.dumps(response, ensure_ascii=False)},
        ):
            article = gerar_radar._gerar_atualizacao(
                "ferramentas de desenvolvimento",
                [signal],
                evaluation,
                evidence,
            )

        self.assertEqual(article["titulo"], "Atualização do Radar sobre ferramenta técnica")
        self.assertEqual(article["itens_visuais"], [])
        self.assertEqual(article["aviso_visual"], "item_visual_invalido_ignorado")


    def test_item_visual_inconsistente_rejeita_apenas_a_pauta_e_continua_lote(self):
        now = datetime(2026, 12, 15, tzinfo=timezone.utc)
        signals = [
            SimpleNamespace(topic="pauta-inconsistente", period_start=now, period_end=now),
            SimpleNamespace(topic="pauta-valida", period_start=now, period_end=now),
        ]
        collector = SimpleNamespace(
            collect=lambda _now: SimpleNamespace(signals=signals, errors=[])
        )
        repository = FakeRepository()
        evaluation = SimpleNamespace(
            approved_for_editorial=True,
            score=0.9,
            classification="tendencia_identificada",
            rationale="Sinal confirmado em fontes independentes.",
            limitations=[],
            dimensions={"recencia": 0.9},
        )
        evidence = [
            {
                "url": "https://github.com/acme/projeto",
                "source_type": "github",
                "fonte_extraida": True,
                "conteudo_fonte": "Evidência primária verificável sobre a alteração técnica observada no projeto e sua implementação.",
            },
            {
                "url": "https://revista-tech.example.org/fonte",
                "source_type": "rss",
                "source_role": "independent",
                "fonte_extraida": True,
                "conteudo_fonte": "Evidência independente verificável sobre a alteração técnica observada no projeto.",
            },
            {
                "url": "https://security-review.example.net/fonte",
                "source_type": "rss",
                "source_role": "independent",
                "fonte_extraida": True,
                "conteudo_fonte": "Segunda análise técnica independente com contexto próprio sobre o projeto, detalhes verificáveis de implementação e confirmação separada dos impactos técnicos observados.",
            },
        ]
        pauta_inconsistente = {
            "titulo": "Pauta inconsistente",
            "resumo": RESUMO_RADAR_VALIDO,
            "descricao": CORPO_RADAR_VALIDO,
            "itens_visuais": [],
            "aviso_visual": "item_visual_invalido_ignorado",
        }
        pauta_valida = {
            "titulo": "Pauta válida",
            "resumo": RESUMO_RADAR_VALIDO,
            "descricao": CORPO_RADAR_VALIDO,
            "itens_visuais": [{"nome": "Ferramenta X", "consulta": "Ferramenta X"}],
            "categoria": "Radar Tech",
            "classificacao": "tendencia_identificada",
            "justificativa_editorial": evaluation.rationale,
            "fontes": ["https://example.org/fonte"],
            "periodo_analisado": {"inicio": now.isoformat(), "fim": now.isoformat()},
            "indicadores": evaluation.dimensions,
            "limitacoes": [],
        }

        with (
            patch.object(gerar_radar, "avaliar_tendencia", return_value=evaluation),
            patch.object(gerar_radar, "_extrair_evidencias", return_value=evidence),
            patch.object(
                gerar_radar, "_gerar_atualizacao",
                side_effect=[pauta_inconsistente, pauta_valida],
            ),
            patch.object(gerar_radar, "buscar_imagens_radar", return_value=[]),
            patch.object(gerar_radar.revisor, "revisar_artigo", return_value={
                "verificacao_factual": {"estado": "ok", "aprovada": True}
            }),
        ):
            result = gerar_radar.executar_radar(
                repository=repository,
                collector=collector,
                now=now,
                max_updates=2,
            )

        self.assertEqual(result["atualizacoes_rejeitadas"], 2)
        self.assertEqual(result["atualizacoes_aprovadas"], 0, result)
        self.assertEqual(result["ids"], [42, 43])
        self.assertEqual([update.status for update in repository.saved_updates], ["rejeitado", "rejeitado"])
        self.assertEqual(len(repository.saved_updates), 2)
        self.assertEqual(
            [update.topic for update in repository.saved_updates],
            ["pauta-inconsistente", "pauta-valida"],
        )
        self.assertEqual(
            result["avisos_imagens"],
            [{"topico": "pauta-inconsistente", "motivo": "item_visual_invalido_ignorado"},
             {"topico": "pauta-valida", "motivo": "quantidade_de_imagens_incompleta"}],
        )


if __name__ == "__main__":
    unittest.main()
