"""Reprocessa registros Radar e publica automaticamente os aprovados nas validações."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

# Permite executar este arquivo diretamente em GitHub Actions e localmente.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config.database import SessionLocal
from pipeline.gerar_radar import _extrair_evidencias, _gerar_atualizacao
from radar.analysis import avaliar_tendencia
from radar.evidence import avaliar_fontes_independentes, compactar_evidencias_para_prompt
from radar.models import RadarSignal, RadarUpdate
from radar.repository import RadarRepository
from radar.sources import RadarCollector
from agents import revisor
from agents.pesquisador import _descobrir_e_extrair_fontes
from editorial.quality_gate import exigir_qualidade_editorial
from radar.images import RadarImageError, buscar_imagens_radar


def _sinais_das_fontes_registradas(registro: dict[str, Any], agora: datetime) -> list[RadarSignal]:
    inicio = agora - timedelta(days=14)
    sinais = []
    vistos = set()
    evidencias = registro.get("evidencias") or []
    if isinstance(evidencias, list):
        for item in evidencias:
            if not isinstance(item, dict) or item.get("tipo") == "imagem_item_visual":
                continue
            url = item.get("url_canonica_fonte") or item.get("url")
            if not isinstance(url, str) or not url or url in vistos:
                continue
            try:
                host = (urlsplit(url).hostname or "").lower()
            except ValueError:
                continue
            if not host:
                continue
            papel = item.get("source_role") or item.get("papel_fonte")
            tipo = str(item.get("source_type") or "").strip().lower()
            if not tipo:
                tipo = "official" if str(papel or "").lower() in {
                    "primary", "primaria", "fonte_primaria"
                } else ("github" if host == "github.com" else "rss")
            if not papel and tipo in {"official", "documentation", "official_docs"}:
                papel = "primary"
            vistos.add(url)
            sinais.append(RadarSignal(
                topic=str(registro.get("topic") or ""),
                title=str(item.get("titulo_fonte") or item.get("titulo") or registro.get("title") or registro.get("topic") or ""),
                summary=str(item.get("resumo_fonte") or item.get("resumo") or "Fonte registrada; conteúdo será extraído novamente."),
                source_type=tipo,
                source_name=str(item.get("source_name") or item.get("fonte") or "Fonte registrada no Radar"),
                source_url=url,
                observed_at=agora,
                period_start=inicio,
                period_end=agora,
                external_id=url,
                metrics=item.get("metrics") or {},
                raw={"reprocessamento": True, "source_role": papel},
            ))

    # Compatibilidade com registros antigos que guardam apenas a lista de URLs.
    fontes = registro.get("fontes") or []
    if isinstance(fontes, list):
        for url in fontes:
            if not isinstance(url, str) or not url or url in vistos:
                continue
            try:
                host = (urlsplit(url).hostname or "").lower()
            except ValueError:
                continue
            if not host:
                continue
            vistos.add(url)
            tipo = "github" if host == "github.com" else "rss"
            sinais.append(RadarSignal(
                topic=str(registro.get("topic") or ""),
                title=str(registro.get("title") or registro.get("topic") or ""),
                summary="Fonte antiga registrada no Radar; conteúdo será extraído novamente.",
                source_type=tipo,
                source_name="Fonte registrada no Radar",
                source_url=url,
                observed_at=agora,
                period_start=inicio,
                period_end=agora,
                external_id=url,
                metrics={},
                raw={"reprocessamento": True},
            ))
    return sinais

def _mesclar_evidencias(anteriores: list[dict], novas: list[dict]) -> list[dict]:
    resultado = []
    vistos = set()
    for item in (novas or []) + (anteriores or []):
        if not isinstance(item, dict):
            continue
        if item.get("tipo") == "imagem_item_visual":
            chave = "imagem:" + str(item.get("imagem_url") or "")
            if not item.get("imagem_url") or chave in vistos:
                continue
            vistos.add(chave)
            resultado.append(item)
            continue
        url = item.get("url_canonica_fonte") or item.get("url")
        if not isinstance(url, str) or not url or url in vistos:
            continue
        vistos.add(url)
        resultado.append(item)
    return resultado




_STOPWORDS_RELEVANCIA = {
    "the", "and", "for", "with", "from", "that", "this", "com", "para",
    "uma", "um", "por", "dos", "das", "que", "como", "sobre", "novo",
    "nova", "novos", "novas", "tecnologia", "tecnologias", "digital",
    "tech", "radar", "atualizacao", "noticia", "projeto", "projetos",
    "ferramenta", "ferramentas", "sistema", "sistemas", "software",
    "aplicacao", "aplicativo", "app", "api", "github", "repository",
    "repo", "source", "open", "opensource", "ai", "ia", "inteligencia",
    "artificial", "generativa", "cybersecurity", "security", "seguranca",
    "technology", "tool", "tools", "platform", "plataforma", "dados",
    "data", "desenvolvimento", "development", "developer", "developers",
    "framework", "library", "biblioteca", "research", "pesquisa",
    "analysis", "analise", "feature", "features", "uso", "usos",
    "new", "emerging", "emergente", "emergentes", "latest", "recent",
    "recently", "today", "hoje", "year", "2026",
}


def _tokens_relevancia(texto: str) -> set[str]:
    normalizado = unicodedata.normalize("NFKD", str(texto or ""))
    normalizado = "".join(char for char in normalizado if not unicodedata.combining(char)).lower()
    return {
        token for token in re.findall(r"[a-z0-9]{3,}", normalizado)
        if token not in _STOPWORDS_RELEVANCIA
    }


def _filtrar_evidencias_por_relevancia(
    contexto: str, evidencias: list[Any]
) -> list[Any]:
    """Remove fontes antigas ou novas que não se relacionam ao conteúdo específico."""
    tokens_alvo = _tokens_relevancia(contexto)
    if not tokens_alvo:
        return list(evidencias or [])
    aprovadas = []
    removidas = 0
    for evidencia in evidencias or []:
        if isinstance(evidencia, dict):
            url = str(evidencia.get("url_canonica_fonte") or evidencia.get("url") or "")
            campos = (
                evidencia.get("titulo"), evidencia.get("title"), evidencia.get("resumo"),
                evidencia.get("descricao"), evidencia.get("snippet"),
                evidencia.get("conteudo_fonte"), evidencia.get("texto"),
                evidencia.get("url"), evidencia.get("url_canonica_fonte"),
            )
        else:
            url = str(getattr(evidencia, "source_url", "") or "")
            campos = (
                getattr(evidencia, "title", ""), getattr(evidencia, "summary", ""),
                getattr(evidencia, "source_name", ""), getattr(evidencia, "source_url", ""),
                getattr(evidencia, "topic", ""),
            )
        if not url:
            aprovadas.append(evidencia)
            continue
        texto = " ".join(str(valor) for valor in campos if valor)
        if tokens_alvo.intersection(_tokens_relevancia(texto)):
            aprovadas.append(evidencia)
        else:
            removidas += 1
    if removidas:
        print(f"[RADAR] Evidências sem relação com o conteúdo removidas: {removidas}", flush=True)
    return aprovadas


def _fontes_anteriores_auditoria(registro: dict[str, Any]) -> list[dict[str, str]]:
    anteriores = []
    vistos = set()
    for item in list(registro.get("fontes") or []) + list(registro.get("evidencias") or []):
        if isinstance(item, str):
            url, titulo = item, ""
        elif isinstance(item, dict):
            url = str(item.get("url_canonica_fonte") or item.get("url") or "")
            titulo = str(item.get("titulo") or item.get("title") or "")
        else:
            continue
        if url and url not in vistos:
            vistos.add(url)
            anteriores.append({"url": url[:1000], "titulo": titulo[:300]})
    return anteriores[:30]


def _verificacao_base_reprocessamento(registro: dict[str, Any]) -> dict[str, Any]:
    base = dict(registro.get("verificacao_factual") or {})
    for chave in (
        "erro", "erro_visual", "validacao_fontes", "tentativas_pesquisa",
        "erros_pesquisa", "publicacao_bloqueada",
    ):
        base.pop(chave, None)
    return base


def _consulta_pesquisa_registro(registro: dict[str, Any]) -> str:
    """Combina o título específico com a categoria, sem deixar o tema genérico dominar."""
    titulo = str(registro.get("title") or "").strip()
    tema = str(registro.get("topic") or "").strip()
    partes = [parte for parte in (titulo, tema) if parte]
    return " ".join(dict.fromkeys(partes))


def _remover_anexos_visuais_antigos(evidencias: list[dict]) -> list[dict]:
    """Descarta imagens de execuções anteriores para exigir validação atual."""
    return [
        item for item in evidencias or []
        if not (isinstance(item, dict) and item.get("tipo") == "imagem_item_visual")
    ]



def _pesquisar_fontes_com_retry(
    tema: str,
    evidencias_iniciais: list[dict],
    max_tentativas: int = 3,
    contexto_relevancia: str = "",
) -> tuple[list[dict], dict[str, Any], list[str], int]:
    """Repete pesquisa e extração quando a evidência não cumpre o mínimo editorial."""
    evidencias = _filtrar_evidencias_por_relevancia(
        contexto_relevancia, list(evidencias_iniciais or [])
    ) if contexto_relevancia else list(evidencias_iniciais or [])
    fontes = avaliar_fontes_independentes(evidencias)
    erros = []
    tentativas = 0
    while not fontes["aprovada"] and tentativas < max(1, int(max_tentativas)):
        tentativas += 1
        try:
            adicionais, erros_tentativa = _descobrir_e_extrair_fontes(
                tema, max_fontes=6
            )
            erros.extend(erros_tentativa or [])
            evidencias = _mesclar_evidencias(evidencias, adicionais)
            if contexto_relevancia:
                evidencias = _filtrar_evidencias_por_relevancia(
                    contexto_relevancia, evidencias
                )
            fontes = avaliar_fontes_independentes(evidencias)
        except Exception as exc:
            erros.append(f"tentativa_{tentativas}:{type(exc).__name__}")
        if not fontes["aprovada"] and tentativas < max_tentativas:
            time.sleep(min(2 ** tentativas, 8))
    return evidencias, fontes, erros[:12], tentativas



def _atualizar_registro(repo: RadarRepository, registro: dict[str, Any], *,
                     agora: datetime, evidencias: list[dict], verificacao: dict,
                     classificacao: str | None = None, titulo: str | None = None,
                     resumo: str | None = None, descricao: str | None = None,
                     limitacoes: list[str] | None = None,
                     indicadores: dict | None = None, status: str = "erro_verificacao") -> int:
    update = RadarUpdate(
        topic=str(registro.get("topic") or ""),
        title=titulo or str(registro.get("title") or ""),
        resumo=resumo or str(registro.get("resumo") or ""),
        descricao=descricao or str(registro.get("descricao") or ""),
        categoria=str(registro.get("categoria") or "Radar Tech"),
        classificacao=classificacao or str(registro.get("classificacao") or "evidencia_insuficiente"),
        justificativa_editorial=str(registro.get("justificativa_editorial") or ""),
        evidencias=evidencias,
        fontes=[e.get("url_canonica_fonte") or e.get("url") for e in evidencias
                if isinstance(e, dict) and (e.get("url_canonica_fonte") or e.get("url"))],
        data_atualizacao=agora,
        periodo_analisado=registro.get("periodo_analisado") or {},
        indicadores=indicadores or registro.get("indicadores") or {},
        limitacoes=limitacoes if limitacoes is not None else (registro.get("limitacoes") or []),
        verificacao_factual=verificacao,
        status=status,
    )
    permitir_aprovado = os.getenv("RADAR_REPROCESS_APPROVED", "false").strip().lower() == "true"
    return repo.atualizar_rascunho_por_id(
        int(registro["id"]), update, permitir_aprovado=permitir_aprovado
    )


def reprocessar_rascunhos(ids: list[int]) -> dict[str, Any]:
    if SessionLocal is None:
        raise RuntimeError("Configuração de banco ausente para reprocessamento do Radar")
    db = SessionLocal()
    repo = RadarRepository(db)
    agora = datetime.now(timezone.utc)
    resultado = {"solicitados": ids, "reprocessados": [], "ignorados": [], "erros": []}
    try:
        registros = repo.buscar_atualizacoes_por_ids(ids)
        status_reprocessaveis = {"rascunho", "erro_verificacao", "rejeitado"}
        if os.getenv("RADAR_REPROCESS_APPROVED", "false").strip().lower() == "true":
            status_reprocessaveis.add("aprovado")
        por_id = {
            int(item["id"]): item for item in registros
            if item.get("status") in status_reprocessaveis
        }
        collector = RadarCollector()

        for update_id in ids:
            registro = por_id.get(update_id)
            if not registro:
                resultado["ignorados"].append({"id": update_id, "motivo": "registro_nao_encontrado_ou_ja_publicado"})
                continue

            try:
                verificacao_base = _verificacao_base_reprocessamento(registro)
                fontes_anteriores = _fontes_anteriores_auditoria(registro)
                contexto_relevancia = " ".join(str(registro.get(campo) or "") for campo in (
                    "title", "resumo", "descricao"
                ))
                evidencias_para_falha = _remover_anexos_visuais_antigos(
                    registro.get("evidencias") or []
                )
                evidencias_para_falha = _filtrar_evidencias_por_relevancia(
                    contexto_relevancia, evidencias_para_falha
                )
                sinais = _sinais_das_fontes_registradas(registro, agora)
                sinais = _filtrar_evidencias_por_relevancia(contexto_relevancia, sinais)
                consultas = list(dict.fromkeys([
                    str(registro.get("title") or ""),
                    str(registro.get("topic") or ""),
                ]))
                for consulta in consultas:
                    if not consulta.strip():
                        continue
                    try:
                        sinais.extend(collector._hackernews_signals(consulta, agora))
                    except Exception as exc:
                        resultado["erros"].append({
                            "id": update_id,
                            "etapa": "pesquisa_hackernews",
                            "erro": type(exc).__name__,
                        })

                novas = _extrair_evidencias(sinais)
                evidencias_iniciais = _mesclar_evidencias(
                    evidencias_para_falha, novas
                )
                evidencias_iniciais = _remover_anexos_visuais_antigos(evidencias_iniciais)
                evidencias_iniciais = _filtrar_evidencias_por_relevancia(
                    contexto_relevancia, evidencias_iniciais
                )
                evidencias_para_falha = evidencias_iniciais
                evidencias, fontes, erros_pesquisa, tentativas_pesquisa = (
                    _pesquisar_fontes_com_retry(
                        _consulta_pesquisa_registro(registro),
                        evidencias_iniciais,
                        max_tentativas=3,
                        contexto_relevancia=contexto_relevancia,
                    )
                )
                evidencias = _filtrar_evidencias_por_relevancia(
                    contexto_relevancia, evidencias
                )
                evidencias_para_falha = evidencias

                if not fontes["aprovada"]:
                    verificacao = {
                        **verificacao_base,
                        "fontes_anteriores": fontes_anteriores,
                        "estado": "erro",
                        "aprovada": False,
                        "erro": "fontes_independentes_insuficientes",
                        "validacao_fontes": fontes,
                        "tentativas_pesquisa": tentativas_pesquisa,
                        "erros_pesquisa": erros_pesquisa[:12],
                        "reprocessamento_em": agora.isoformat(),
                        "publicacao_bloqueada": True,
                    }
                    limitacoes = list(registro.get("limitacoes") or []) + fontes["problemas"]
                    salvo = _atualizar_registro(
                        repo, registro, agora=agora, evidencias=evidencias,
                        verificacao=verificacao, classificacao="evidencia_insuficiente",
                        limitacoes=list(dict.fromkeys(limitacoes)), status="erro_verificacao",
                    )
                    repo.commit()
                    resultado["reprocessados"].append({
                        "id": salvo, "status": "erro_verificacao",
                        "resultado": "bloqueado_por_fontes",
                        "problemas": fontes["problemas"],
                        "tentativas_pesquisa": tentativas_pesquisa,
                    })
                    continue

                avaliacao = avaliar_tendencia(
                    str(registro.get("topic") or ""), sinais, historico=[]
                )
                if not avaliacao.approved_for_editorial:
                    verificacao = {
                        **verificacao_base,
                        "fontes_anteriores": fontes_anteriores,
                        "estado": "erro",
                        "aprovada": False,
                        "erro": "sinal_sem_base_editorial_suficiente",
                        "validacao_fontes": fontes,
                        "reprocessamento_em": agora.isoformat(),
                        "publicacao_bloqueada": True,
                    }
                    salvo = _atualizar_registro(
                        repo, registro, agora=agora, evidencias=evidencias,
                        verificacao=verificacao, classificacao=avaliacao.classification,
                        limitacoes=list(dict.fromkeys(
                            list(registro.get("limitacoes") or []) + avaliacao.limitations
                        )), status="erro_verificacao",
                    )
                    repo.commit()
                    resultado["reprocessados"].append({
                        "id": salvo, "status": "erro_verificacao",
                        "resultado": "bloqueado_por_classificacao",
                    })
                    continue

                artigo = _gerar_atualizacao(
                    str(registro.get("topic") or ""), sinais, avaliacao, novas
                )
                itens_visuais = artigo.get("itens_visuais") or []
                try:
                    if not itens_visuais:
                        raise RadarImageError("item_visual_obrigatorio_ausente")
                    imagens = buscar_imagens_radar(itens_visuais)
                    if len(imagens) != len(itens_visuais):
                        raise RadarImageError("quantidade_de_imagens_incompleta")
                except RadarImageError as exc:
                    verificacao = {
                        **verificacao_base,
                        "fontes_anteriores": fontes_anteriores,
                        "estado": "erro",
                        "aprovada": False,
                        "estado_visual": "reprovado",
                        "erro_visual": str(exc),
                        "itens_visuais_tentados": artigo.get("itens_visuais") or [],
                        "reprocessamento_em": agora.isoformat(),
                        "publicacao_bloqueada": True,
                    }
                    salvo = _atualizar_registro(
                        repo, registro, agora=agora, evidencias=evidencias,
                        verificacao=verificacao, status="erro_verificacao",
                        limitacoes=list(dict.fromkeys(
                            list(registro.get("limitacoes") or []) + [str(exc)]
                        )),
                    )
                    repo.commit()
                    resultado["reprocessados"].append({
                        "id": salvo, "status": "erro_verificacao",
                        "resultado": "publicacao_bloqueada_por_imagem",
                        "motivo": str(exc),
                    })
                    continue
                anexos_visuais = [{
                    "tipo": "imagem_item_visual",
                    "titulo": imagem["produto"],
                    "produto": imagem["produto"],
                    "nome": imagem.get("nome") or imagem["produto"],
                    "consulta": imagem.get("consulta"),
                    "imagem_url": imagem["imagem_url"],
                    "imagem_alt": imagem["imagem_alt"],
                    "imagem_fonte": imagem["imagem_fonte"],
                    "imagem_autor": imagem["imagem_autor"],
                    "imagem_credito_url": imagem["imagem_credito_url"],
                    "imagem_licenca": imagem["imagem_licenca"],
                    "imagem_licenca_url": imagem["imagem_licenca_url"],
                    "imagem_largura": imagem.get("imagem_largura"),
                    "imagem_altura": imagem.get("imagem_altura"),
                } for imagem in imagens]
                novas = _mesclar_evidencias(evidencias, anexos_visuais)
                evidencias_para_falha = novas
                artigo["evidencias"] = novas
                referencia_revisao = " ".join([
                    str(artigo.get("titulo") or ""),
                    str(artigo.get("resumo") or ""),
                    str(artigo.get("descricao") or ""),
                    str(artigo.get("conteudo_markdown") or ""),
                ])
                evidencias_prompt = compactar_evidencias_para_prompt(
                    novas, referencia_revisao
                )
                artigo_para_revisao = dict(artigo)
                artigo_para_revisao["evidencias"] = evidencias_prompt
                briefing_prompt = {
                    "evidencias": evidencias_prompt,
                    "estado_pesquisa": "ok",
                }
                artigo_para_revisao["briefing"] = briefing_prompt
                revisado = revisor.revisar_artigo(
                    artigo_para_revisao, briefing=briefing_prompt
                )
                verificacao = revisado.get("verificacao_factual") or {}
                verificacao = {
                    **verificacao,
                    "fontes_anteriores": fontes_anteriores,
                }
                artigo["titulo"] = revisado.get("titulo") or artigo.get("titulo", "")
                artigo["resumo"] = revisado.get("resumo") or artigo.get("resumo", "")
                corpo = (
                    revisado.get("conteudo_markdown")
                    or artigo.get("conteudo_markdown")
                    or artigo.get("descricao")
                    or ""
                )
                # Manter a extração integral no banco; somente o contexto enviado ao LLM é reduzido.
                evidencias_finais = _mesclar_evidencias(evidencias, novas)
                fontes_finais = avaliar_fontes_independentes(evidencias_finais)

                if verificacao.get("estado") != "ok" or not verificacao.get("aprovada", False) or not fontes_finais["aprovada"]:
                    verificacao = {
                        **verificacao,
                        "estado": "erro" if verificacao.get("estado") != "ok" or not fontes_finais["aprovada"] else "ok",
                        "aprovada": False,
                        "erro": "verificacao_factual_ou_fontes_reprovadas",
                        "validacao_fontes": fontes_finais,
                        "reprocessamento_em": agora.isoformat(),
                        "publicacao_bloqueada": True,
                    }
                    salvo = _atualizar_registro(
                        repo, registro, agora=agora, evidencias=evidencias_finais,
                        verificacao=verificacao,
                        limitacoes=list(dict.fromkeys(
                            list(registro.get("limitacoes") or []) + fontes_finais["problemas"]
                        )), status="erro_verificacao",
                    )
                    repo.commit()
                    resultado["reprocessados"].append({
                        "id": salvo, "status": "erro_verificacao",
                        "resultado": "bloqueado_por_verificacao",
                    })
                    continue

                try:
                    qualidade = exigir_qualidade_editorial(
                        "radar", artigo.get("titulo", ""), artigo.get("resumo", ""),
                        corpo, evidencias_finais,
                    )
                except ValueError as exc:
                    motivo = str(exc)
                    verificacao = {
                        **verificacao,
                        "estado": "ok",
                        "aprovada": False,
                        "estado_editorial": "reprovado",
                        "erro_editorial": motivo,
                        "validacao_fontes": fontes_finais,
                        "reprocessamento_em": agora.isoformat(),
                        "publicacao_bloqueada": True,
                    }
                    salvo = _atualizar_registro(
                        repo, registro, agora=agora, evidencias=evidencias_finais,
                        verificacao=verificacao,
                        limitacoes=list(dict.fromkeys(
                            list(registro.get("limitacoes") or []) + [motivo]
                        )), status="rejeitado",
                    )
                    repo.commit()
                    resultado["reprocessados"].append({
                        "id": salvo, "status": "rejeitado",
                        "resultado": "bloqueado_por_qualidade_editorial",
                        "motivo": motivo,
                    })
                    continue

                verificacao = {
                    **verificacao,
                    "estado": "ok",
                    "aprovada": True,
                    "publicacao_bloqueada": False,
                    "estado_editorial": "aprovado",
                    "qualidade_editorial": qualidade,
                    "validacao_fontes": fontes_finais,
                    "reprocessamento_em": agora.isoformat(),
                    "publicacao_bloqueada": False,
                }
                salvo = _atualizar_registro(
                    repo, registro, agora=agora, evidencias=evidencias_finais,
                    verificacao=verificacao, classificacao=avaliacao.classification,
                    titulo=artigo.get("titulo"), resumo=artigo.get("resumo"),
                    descricao=corpo, limitacoes=avaliacao.limitations,
                    indicadores=avaliacao.dimensions, status="aprovado",
                )
                repo.commit()
                resultado["reprocessados"].append({
                    "id": salvo, "status": "aprovado",
                    "resultado": "publicado_no_digitaltech",
                })
            except Exception as exc:
                repo.rollback()
                try:
                    verificacao_erro = {
                        **verificacao_base,
                        "fontes_anteriores": fontes_anteriores,
                        "estado": "erro",
                        "aprovada": False,
                        "erro_reprocessamento": type(exc).__name__,
                        "detalhe_reprocessamento": str(exc)[:240],
                        "reprocessamento_em": agora.isoformat(),
                        "publicacao_bloqueada": True,
                    }
                    _atualizar_registro(
                        repo, registro, agora=agora,
                        evidencias=evidencias_para_falha,
                        verificacao=verificacao_erro,
                        status="erro_verificacao",
                    )
                    repo.commit()
                except Exception:
                    repo.rollback()
                resultado["erros"].append({
                    "id": update_id,
                    "erro": type(exc).__name__,
                    "mensagem": str(exc)[:240],
                })

        return resultado
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Reprocessa e publica automaticamente registros Radar aprovados nas validações.")
    parser.add_argument("--ids", default="2,4,5,6,8", help="IDs de radar_updates separados por vírgula.")
    args = parser.parse_args()
    ids = [int(item.strip()) for item in args.ids.split(",") if item.strip()]
    if not ids:
        raise SystemExit("Informe ao menos um ID.")
    print(json.dumps(reprocessar_rascunhos(ids), ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
