"""Pipeline independente do Radar Tech: sinais -> análise -> atualização aprovada."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from config.database import SessionLocal
from agents import editor, revisor
from services.llm_service import gerar_texto_com_metadados
from services.source_extractor import extrair_conteudo_fonte, extrair_og_image_segura
from radar.analysis import avaliar_tendencia
from radar.config import RADAR_LOOKBACK_DAYS, RADAR_TIMEZONE, RADAR_UPDATES_PER_DAY
from radar.models import RadarSignal, RadarUpdate
from radar.repository import RadarRepository
from radar.sources import RadarCollector


def executar_radar(
    db=None,
    collector: RadarCollector | None = None,
    repository: RadarRepository | None = None,
    now: datetime | None = None,
    max_updates: int = RADAR_UPDATES_PER_DAY,
) -> dict[str, Any]:
    """Executa o Radar e persiste sinais/atualizações sem publicar conteúdo."""
    owns_db = db is None and repository is None
    if owns_db:
        if SessionLocal is None:
            raise RuntimeError("Configuração de banco ausente para o Radar")
        db = SessionLocal()
    repo = repository or RadarRepository(db)
    agora = now or datetime.now(timezone.utc)
    coleta = (collector or RadarCollector()).collect(agora)
    por_topico: dict[str, list[RadarSignal]] = defaultdict(list)
    for sinal in coleta.signals:
        por_topico[sinal.topic].append(sinal)

    resultado = {
        "coletados": len(coleta.signals),
        "fontes_com_erro": coleta.errors,
        "atualizacoes_aprovadas": 0,
        "atualizacoes_rejeitadas": 0,
        "topicos_sem_evidencia": 0,
        "ids": [],
    }
    try:
        historicos = {topic: repo.historico(topic) for topic in por_topico}
        for sinal in coleta.signals:
            repo.salvar_sinal(sinal)
        repo.commit()

        candidatos = []
        for topic, sinais in por_topico.items():
            historico = historicos.get(topic, [])
            recente = repo.possui_atualizacao_recente(topic, agora - timedelta(days=1))
            avaliacao = avaliar_tendencia(topic, sinais, historico, recente)
            if not avaliacao.approved_for_editorial:
                resultado["topicos_sem_evidencia"] += 1
                continue
            candidatos.append((avaliacao.score, topic, sinais, avaliacao))
        candidatos.sort(key=lambda item: item[0], reverse=True)

        for _, topic, sinais, avaliacao in candidatos[:max_updates]:
            evidencias = _extrair_evidencias(sinais)
            if not evidencias:
                resultado["topicos_sem_evidencia"] += 1
                continue
            artigo = _gerar_atualizacao(topic, sinais, avaliacao, evidencias)
            artigo["evidencias"] = evidencias
            artigo["briefing"] = {"evidencias": evidencias, "estado_pesquisa": "ok"}
            revisado = revisor.revisar_artigo(artigo, briefing=artigo["briefing"])
            verificacao = revisado.get("verificacao_factual", {})
            artigo["verificacao_factual"] = verificacao
            if verificacao.get("estado") != "ok" or not verificacao.get("aprovada", False):
                resultado["atualizacoes_rejeitadas"] += 1
                artigo["status"] = "erro_verificacao" if verificacao.get("estado") != "ok" else "rejeitado"
            else:
                resultado["atualizacoes_aprovadas"] += 1
                artigo["status"] = "aprovado"
            update_id = repo.salvar_atualizacao(_montar_modelo_update(artigo, topic, avaliacao, agora))
            resultado["ids"].append(update_id)
        repo.commit()
        return resultado
    except Exception:
        repo.rollback()
        raise
    finally:
        if owns_db:
            db.close()


def _extrair_evidencias(sinais: list[RadarSignal]) -> list[dict[str, Any]]:
    evidencias = []
    for sinal in sinais[:5]:
        extraido = extrair_conteudo_fonte(sinal.source_url)
        if not extraido.get("fonte_extraida") or not extraido.get("conteudo_fonte"):
            continue
        imagem = extrair_og_image_segura(sinal.source_url)
        evidencias.append({
            "url": sinal.source_url,
            "titulo": sinal.title,
            "resumo": sinal.summary,
            "fonte": sinal.source_name,
            "source_type": sinal.source_type,
            "metrics": sinal.metrics,
            **extraido,
            **imagem,
        })
    return evidencias


def _gerar_atualizacao(topic, sinais, avaliacao, evidencias) -> dict[str, Any]:
    prompt = f"""Você é editor do Radar Tech do DigitalTech. Escreva uma atualização curta em português brasileiro.
Explique o sinal, por que merece atenção e limite claramente o que os dados não permitem afirmar.
Não invente números, crescimento, fontes ou URLs. Use apenas as evidências fornecidas.
Responda somente JSON com titulo, resumo e corpo_markdown.
Tema: {topic}
Classificação determinada por regras: {avaliacao.classification}
Justificativa: {avaliacao.rationale}
Limitações: {', '.join(avaliacao.limitations) or 'nenhuma'}
Evidências: {evidencias}
"""
    resultado = gerar_texto_com_metadados(prompt)
    dados = editor._parsear_resposta(resultado["texto"], contexto="radar")
    return {
        "titulo": dados["titulo"],
        "resumo": dados["excerpt"],
        "descricao": dados["corpo"],
        "categoria": "Radar Tech",
        "classificacao": avaliacao.classification,
        "justificativa_editorial": avaliacao.rationale,
        "fontes": [e["url"] for e in evidencias],
        "periodo_analisado": {
            "inicio": min(e.period_start for e in sinais).isoformat(),
            "fim": max(e.period_end for e in sinais).isoformat(),
        },
        "indicadores": avaliacao.dimensions,
        "limitacoes": avaliacao.limitations,
    }


def _montar_modelo_update(artigo, topic, avaliacao, agora) -> RadarUpdate:
    return RadarUpdate(
        topic=topic,
        title=artigo.get("titulo", ""),
        resumo=artigo.get("resumo", ""),
        descricao=artigo.get("conteudo_markdown", artigo.get("descricao", "")),
        categoria=artigo.get("categoria", "Radar Tech"),
        classificacao=artigo.get("classificacao", avaliacao.classification),
        justificativa_editorial=artigo.get("justificativa_editorial", avaliacao.rationale),
        evidencias=artigo.get("evidencias", []),
        fontes=artigo.get("fontes", []),
        data_atualizacao=agora,
        periodo_analisado=artigo.get("periodo_analisado", {}),
        indicadores=artigo.get("indicadores", avaliacao.dimensions),
        limitacoes=artigo.get("limitacoes", avaliacao.limitations),
        verificacao_factual=artigo.get("verificacao_factual", {}),
        status=artigo.get("status", "rascunho"),
    )
