"""Reprocessa registros Radar e publica automaticamente os aprovados nas validações."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

# Permite executar este arquivo diretamente em GitHub Actions e localmente.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config.database import SessionLocal
from pipeline.gerar_radar import _extrair_evidencias, _gerar_atualizacao
from radar.analysis import avaliar_tendencia
from radar.evidence import avaliar_fontes_independentes, compactar_evidencias_para_prompt, enriquecer_classificacao_evidencias
from radar.models import RadarSignal, RadarUpdate
from radar.repository import RadarRepository
from radar.sources import RadarCollector
from agents import revisor
from agents.pesquisador import _descobrir_e_extrair_fontes, _papel_fonte_por_url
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
            papel_anterior = str(item.get("source_role") or item.get("papel_fonte") or "").strip().lower()
            papel_atual = _papel_fonte_por_url(url)
            # Reclassifica registros antigos quando a lista de domínios confiáveis
            # evolui; preserva papéis explícitos quando o domínio segue desconhecido.
            papel = papel_atual if papel_anterior in {"", "unclassified", "nao_verificada"} else papel_anterior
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




def _consulta_pesquisa_registro(registro: dict[str, Any]) -> str:
    """Combina o título específico com a categoria, sem deixar o tema genérico dominar."""
    titulo = str(registro.get("title") or "").strip()
    tema = str(registro.get("topic") or "").strip()
    partes = [parte for parte in (titulo, tema) if parte]
    return " ".join(dict.fromkeys(partes))


def _verificacao_base_reprocessamento(registro: dict[str, Any]) -> dict[str, Any]:
    """Remove resultados antigos para que o novo ciclo registre somente a validação atual."""
    verificacao = dict(registro.get("verificacao_factual") or {})
    campos_transitorios = (
        "estado", "aprovada", "erro", "erro_visual", "estado_visual",
        "erro_editorial", "estado_editorial", "erro_reprocessamento",
        "detalhe_reprocessamento", "imagens", "validacao_fontes",
        "tentativas_pesquisa", "erros_pesquisa", "diagnosticos_imagens",
        "publicacao_bloqueada", "qualidade_editorial", "afirmacoes", "claims", "fontes",
        "fontes_validas", "fontes_independentes", "fontes_primarias",
        "fontes_consultadas", "fontes_reprovadas", "evidencias",
        "sources", "source_urls", "resumo_verificacao", "justificativa",
        "validacao_factual",
    )
    for campo in campos_transitorios:
        verificacao.pop(campo, None)
    return verificacao


def _remover_anexos_visuais_antigos(evidencias: list[dict]) -> list[dict]:
    """Descarta imagens de execuções anteriores para exigir validação atual."""
    return [
        item for item in evidencias or []
        if not (isinstance(item, dict) and item.get("tipo") == "imagem_item_visual")
    ]



def _reclassificar_evidencias_registradas(evidencias: list[dict]) -> list[dict]:
    """Atualiza papéis antigos não classificados conforme a lista atual de fontes confiáveis."""
    resultado = []
    for item in evidencias or []:
        if not isinstance(item, dict):
            continue
        atualizado = dict(item)
        if atualizado.get("tipo") == "imagem_item_visual":
            resultado.append(atualizado)
            continue
        papel_anterior = str(
            atualizado.get("source_role") or atualizado.get("papel_fonte") or ""
        ).strip().lower()
        if papel_anterior in {"", "unclassified", "nao_verificada"}:
            url = atualizado.get("url_canonica_fonte") or atualizado.get("url")
            papel_atual = _papel_fonte_por_url(str(url or ""))
            if papel_atual not in {"", "unclassified", "nao_verificada"}:
                atualizado["source_role"] = papel_atual
                atualizado["papel_fonte"] = papel_atual
        resultado.append(atualizado)
    return resultado


def _pesquisar_fontes_com_retry(
    tema: str,
    evidencias_iniciais: list[dict],
    max_tentativas: int = 3,
) -> tuple[list[dict], dict[str, Any], list[str], int]:
    """Repete pesquisa e extração quando a evidência não cumpre o mínimo editorial."""
    evidencias = enriquecer_classificacao_evidencias(_reclassificar_evidencias_registradas(evidencias_iniciais))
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
            evidencias = enriquecer_classificacao_evidencias(
                _reclassificar_evidencias_registradas(
                    _mesclar_evidencias(evidencias, adicionais)
                )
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
        # A consulta retorna dicts independentes da sessão. Encerra a transação
        # de leitura antes das chamadas externas/LLM para não ficar idle in transaction.
        db.commit()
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
                evidencias_para_falha = _remover_anexos_visuais_antigos(
                    registro.get("evidencias") or []
                )
                sinais = _sinais_das_fontes_registradas(registro, agora)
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
                evidencias_para_falha = evidencias_iniciais
                evidencias, fontes, erros_pesquisa, tentativas_pesquisa = (
                    _pesquisar_fontes_com_retry(
                        _consulta_pesquisa_registro(registro),
                        evidencias_iniciais,
                        max_tentativas=3,
                    )
                )
                evidencias_para_falha = evidencias

                if not fontes["aprovada"]:
                    verificacao = {
                        **_verificacao_base_reprocessamento(registro),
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
                        **_verificacao_base_reprocessamento(registro),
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
                    imagens = buscar_imagens_radar(itens_visuais, evidencias_fontes=evidencias)
                    if len(imagens) != len(itens_visuais):
                        raise RadarImageError("quantidade_de_imagens_incompleta")
                except RadarImageError as exc:
                    verificacao = {
                        **_verificacao_base_reprocessamento(registro),
                        "estado": "erro",
                        "aprovada": False,
                        "estado_visual": "reprovado",
                        "erro": "imagem_nao_aprovada",
                        "erro_visual": str(exc),
                        "diagnosticos_imagens": list(getattr(exc, "diagnosticos", []) or []),
                        "itens_visuais_tentados": artigo.get("itens_visuais") or [],
                        "validacao_fontes": fontes,
                        "tentativas_pesquisa": tentativas_pesquisa,
                        "erros_pesquisa": erros_pesquisa[:12],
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
                    "imagem_validacao_status": imagem.get("imagem_validacao_status", "aprovada"),
                    "imagem_validacao_motivo": imagem.get("imagem_validacao_motivo"),
                    "imagem_diagnosticos_alternativas": imagem.get("imagem_diagnosticos_alternativas") or [],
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
                        "erro": "qualidade_editorial_reprovada",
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
                        **_verificacao_base_reprocessamento(registro),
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
