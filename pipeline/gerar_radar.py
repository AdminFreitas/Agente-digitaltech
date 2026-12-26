"""Pipeline independente do Radar Tech: sinais -> análise -> atualização aprovada."""
from __future__ import annotations

import base64
import json
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlsplit

import requests

from config.database import SessionLocal
from agents import pesquisador, revisor
from services.llm_service import gerar_texto_com_metadados
from services.source_extractor import extrair_conteudo_fonte, extrair_og_image_segura
from services.source_reliability import classificar_confiabilidade
from radar.analysis import avaliar_tendencia
from radar.config import RADAR_MAX_UPDATES_PER_RUN
from radar.images import RadarImageError, buscar_imagens_radar
from radar.models import RadarSignal, RadarUpdate
from radar.repository import RadarRepository
from radar.evidence import MIN_EXTRACTED_CHARS, avaliar_fontes_independentes, compactar_evidencias_para_prompt, selecionar_sinais_para_pesquisa
from radar.sources import RadarCollector
from editorial.quality_gate import exigir_qualidade_editorial
from services.daily_publication_limits import (
    LimiteDiarioAtingido, reservar_cota_diaria, atualizar_reserva_cota,
    verificar_cota_diaria,
)



def _reclassificar_evidencias_radar(evidencias: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Reclassifica somente fontes antigas sem papel explícito."""
    resultado = []
    for evidencia in evidencias or []:
        if not isinstance(evidencia, dict):
            continue
        item = dict(evidencia)
        if item.get("tipo") == "imagem_item_visual":
            resultado.append(item)
            continue
        papel = str(item.get("source_role") or item.get("papel_fonte") or "").strip().lower()
        if papel in {"", "unclassified", "nao_verificada"}:
            url = str(item.get("url_canonica_fonte") or item.get("url") or "")
            papel_atual = pesquisador._papel_fonte_por_url(url)
            if papel_atual not in {"", "unclassified", "nao_verificada"}:
                item["source_role"] = papel_atual
                item["papel_fonte"] = papel_atual
        resultado.append(item)
    return resultado


def _mesclar_evidencias_radar(
    existentes: list[dict[str, Any]],
    adicionais: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Une evidências por URL canônica e preserva a extração mais completa."""
    por_url: dict[str, dict[str, Any]] = {}
    for evidencia in [*(existentes or []), *(adicionais or [])]:
        if not isinstance(evidencia, dict) or evidencia.get("tipo") == "imagem_item_visual":
            continue
        url = str(evidencia.get("url_canonica_fonte") or evidencia.get("url") or "").strip()
        partes = urlsplit(url)
        if partes.scheme not in {"http", "https"} or not partes.netloc:
            continue
        chave = f"{partes.scheme.lower()}://{partes.netloc.lower()}{partes.path.rstrip('/')}"
        atual = por_url.get(chave)
        item = dict(evidencia)
        if atual is None:
            por_url[chave] = item
            continue
        if len(str(item.get("conteudo_fonte") or "")) > len(str(atual.get("conteudo_fonte") or "")):
            papel_atual = atual.get("source_role") or atual.get("papel_fonte")
            por_url[chave] = {**atual, **item}
            if papel_atual and not por_url[chave].get("source_role"):
                por_url[chave]["source_role"] = papel_atual
    return list(por_url.values())


def _montar_contexto_pesquisa_sinais(sinais: list[RadarSignal]) -> str:
    """Extrai contexto técnico dos metadados sem reutilizar títulos/IDs de repositório."""
    partes: list[str] = []
    vistos: set[str] = set()

    def adicionar(valor: Any) -> None:
        if isinstance(valor, (list, tuple, set)):
            texto = " ".join(str(item) for item in valor if item is not None)
        elif isinstance(valor, dict):
            texto = " ".join(str(item) for item in valor.values() if item is not None)
        else:
            texto = str(valor or "")
        texto = re.sub(r"https?://\S+", " ", texto)
        texto = re.sub(r"(?<![\w.-])[\w.-]+/[\w.-]+(?![\w.-])", " ", texto)
        texto = re.sub(r"\s+", " ", texto).strip(" -|,;")
        if not texto:
            return
        chave = texto.casefold()
        if chave not in vistos:
            vistos.add(chave)
            partes.append(texto[:280])

    for sinal in sinais or []:
        # Prioriza metadados técnicos estruturados; a descrição fica como
        # contexto complementar. title é excluído porque sinais GitHub usam
        # owner/repo como título.
        raw = getattr(sinal, "raw", {}) or {}
        metrics = getattr(sinal, "metrics", {}) or {}
        metadata = raw.get("metadata", {}) if isinstance(raw, dict) else {}
        metadata = metadata if isinstance(metadata, dict) else {}
        for origem in (metadata, metrics, raw):
            if not isinstance(origem, dict):
                continue
            for campo in (
                "language", "topics", "technologies", "description",
                "readme_excerpt", "content_excerpt",
            ):
                adicionar(origem.get(campo))
        adicionar(getattr(sinal, "summary", ""))

    return " | ".join(partes)[:1600]


def _pesquisar_fontes_com_retry(
    tema: str,
    sinais: list[RadarSignal],
    evidencias_iniciais: list[dict[str, Any]],
    max_tentativas: int = 2,
) -> tuple[list[dict[str, Any]], dict[str, Any], list[str], int]:
    """Busca confirmações adicionais quando a coleta inicial não atende ao gate factual."""
    evidencias = _reclassificar_evidencias_radar(evidencias_iniciais)
    validacao = avaliar_fontes_independentes(evidencias)
    erros: list[str] = []
    tentativas = 0
    contexto_pesquisa = _montar_contexto_pesquisa_sinais(sinais)
    # O tema é a única referência editorial. Títulos de sinais (especialmente
    # owner/repo do GitHub) nunca entram na consulta nem no filtro de relevância.
    consulta = str(tema or "").strip()

    while not validacao["aprovada"] and tentativas < max(1, int(max_tentativas)):
        tentativas += 1
        try:
            adicionais, erros_tentativa = pesquisador._descobrir_e_extrair_fontes(
                consulta,
                max_fontes=6,
                contexto_pesquisa=contexto_pesquisa,
            )
            erros.extend(erros_tentativa or [])
            evidencias = _reclassificar_evidencias_radar(
                _mesclar_evidencias_radar(evidencias, adicionais)
            )
            validacao = avaliar_fontes_independentes(evidencias)
        except Exception as exc:
            erros.append(f"tentativa_{tentativas}:{type(exc).__name__}")
        print(
            "[Radar] Pesquisa complementar de evidências "
            f"tentativa={tentativas}/{max_tentativas}; "
            f"aprovada={validacao['aprovada']}; "
            f"grupos_independentes={validacao.get('total_grupos_independentes', 0)}"
        )
    return evidencias, validacao, erros[:12], tentativas


def executar_radar(
    db=None,
    collector: RadarCollector | None = None,
    repository: RadarRepository | None = None,
    now: datetime | None = None,
    max_updates: int = RADAR_MAX_UPDATES_PER_RUN,
) -> dict[str, Any]:
    """Executa o Radar e aprova para publicação somente conteúdo completo e validado."""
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
        "atualizacoes_editorialmente_aprovadas": 0,
        "atualizacoes_rejeitadas": 0,
        "atualizacoes_sem_imagem": 0,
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
            chaves_historicas = {
                (item.get("source_type"), item.get("external_id") or item.get("source_url"))
                for item in historico
            }
            sinais_novos = [
                sinal for sinal in sinais
                if (
                    getattr(sinal, "source_type", "unknown"),
                    getattr(sinal, "external_id", "") or getattr(sinal, "source_url", ""),
                ) not in chaves_historicas
            ]
            if not sinais_novos:
                resultado["topicos_sem_evidencia"] += 1
                resultado.setdefault("avisos_editoriais", []).append({
                    "topico": topic,
                    "motivo": "nenhuma_evidencia_nova_desde_a_ultima_coleta",
                })
                continue
            # Um sinal novo autoriza reavaliar o tópico, mas a análise usa
            # todos os sinais coletados nesta execução para contar domínios
            # independentes. O histórico deduplicado não é uma série temporal.
            possui_recente = getattr(repo, "possui_atualizacao_recente", None)
            atualizacao_recente = (
                bool(possui_recente(topic, agora - timedelta(hours=24)))
                if callable(possui_recente)
                else False
            )
            avaliacao = avaliar_tendencia(topic, sinais, historico, atualizacao_recente)
            if not avaliacao.approved_for_editorial:
                resultado["topicos_sem_evidencia"] += 1
                continue
            candidatos.append((avaliacao.score, topic, sinais_novos, avaliacao))
        candidatos.sort(key=lambda item: item[0], reverse=True)
        daily_reservation_id = None
        if candidatos and db is not None:
            try:
                verificar_cota_diaria(db, "radar")
                # O preflight só consulta disponibilidade. Libera o advisory
                # lock antes da pesquisa/redação lenta; a reserva final volta
                # a serializar concorrentes antes de persistir a atualização.
                repo.commit()
            except LimiteDiarioAtingido as exc:
                resultado["limite_diario_atingido"] = str(exc)
                resultado.setdefault("avisos_limite", []).append({
                    "categoria": "radar",
                    "motivo": str(exc),
                })
                repo.commit()
                return resultado
        limite_publicacoes = max(0, int(max_updates))
        limite_tentativas = min(len(candidatos), max(1, limite_publicacoes) * 5)
        for _, topic, sinais, avaliacao in candidatos[:limite_tentativas]:
            # Uma pauta sem evidência suficiente não encerra a execução:
            # tenta a próxima candidata até obter o limite de publicações.
            if resultado["atualizacoes_aprovadas"] >= limite_publicacoes:
                break
            evidencias = _extrair_evidencias(sinais)
            evidencias, validacao_fontes, erros_pesquisa, tentativas_pesquisa = (
                _pesquisar_fontes_com_retry(topic, sinais, evidencias)
            )
            if not validacao_fontes["aprovada"]:
                resultado["topicos_sem_evidencia"] += 1
                resultado.setdefault("avisos_fontes", []).append({
                    "topico": topic,
                    "motivos": validacao_fontes["problemas"],
                    "dominios": validacao_fontes["dominios"],
                    "tentativas_pesquisa": tentativas_pesquisa,
                    "erros_pesquisa": erros_pesquisa,
                })
                continue
            try:
                artigo = _gerar_atualizacao(topic, sinais, avaliacao, evidencias)
            except ValueError as exc:
                resultado["atualizacoes_rejeitadas"] += 1
                resultado.setdefault("avisos_editoriais", []).append({
                    "topico": topic,
                    "motivo": str(exc),
                })
                continue
            # A classificação e as limitações são determinadas pelo avaliador,
            # nunca pelo texto livre retornado pelo modelo.
            artigo["classificacao"] = avaliacao.classification
            artigo["justificativa_editorial"] = avaliacao.rationale
            artigo["limitacoes"] = list(avaliacao.limitations)

            if artigo.get("aviso_visual"):
                resultado.setdefault("avisos_imagens", []).append({
                    "topico": topic,
                    "motivo": artigo["aviso_visual"],
                })

            itens_visuais = artigo.get("itens_visuais") or []
            if not itens_visuais:
                imagens = []
                resultado["atualizacoes_sem_imagem"] += 1
                if not artigo.get("aviso_visual"):
                    resultado.setdefault("avisos_imagens", []).append({
                        "topico": topic,
                        "motivo": "nenhum_item_visual_especifico_disponivel",
                    })
            else:
                try:
                    imagens = buscar_imagens_radar(itens_visuais)
                    if len(imagens) != len(itens_visuais):
                        raise RadarImageError("quantidade_de_imagens_incompleta")
                except RadarImageError as exc:
                    imagens = []
                    resultado["atualizacoes_sem_imagem"] += 1
                    resultado.setdefault("avisos_imagens", []).append({
                        "topico": topic,
                        "motivo": str(exc),
                    })

            imagem_pronta = (
                bool(artigo.get("itens_visuais"))
                and len(imagens) == len(artigo["itens_visuais"])
            )
            evidencias.extend({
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
            } for imagem in imagens)
            artigo["evidencias"] = evidencias
            artigo["briefing"] = {"evidencias": evidencias, "estado_pesquisa": "ok"}
            artigo["imagem_pronta"] = imagem_pronta

            # Imagem válida é requisito de publicação do Radar. Não aprovar
            # nem expor no portal uma atualização sem imagem específica validada.
            if not imagem_pronta:
                resultado["atualizacoes_rejeitadas"] += 1
                motivo_visual = artigo.get("aviso_visual") or "imagem_especifica_ausente_ou_incompleta"
                artigo["status"] = "rejeitado"
                artigo["justificativa_editorial"] = (
                    f"Publicação bloqueada: imagem obrigatória não validada ({motivo_visual})."
                )
                artigo["verificacao_factual"] = {
                    "estado": "erro",
                    "aprovada": False,
                    "estado_visual": "reprovado",
                    "erro_visual": motivo_visual,
                    "itens_visuais_tentados": artigo.get("itens_visuais") or [],
                    "publicacao_bloqueada": True,
                }
                update_id = repo.salvar_atualizacao(
                    _montar_modelo_update(artigo, topic, avaliacao, agora)
                )
                resultado["ids"].append(update_id)
                continue

            evidencias_completas = list(artigo.get("evidencias") or [])
            referencia_revisao = " ".join([
                str(artigo.get("titulo") or ""),
                str(artigo.get("resumo") or ""),
                str(artigo.get("descricao") or ""),
                str(artigo.get("conteudo_markdown") or ""),
            ])
            evidencias_prompt = compactar_evidencias_para_prompt(
                evidencias_completas, referencia_revisao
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
            verificacao = revisado.get("verificacao_factual", {})
            # O conteúdo efetivamente revisado é o que será validado e persistido.
            artigo["titulo"] = revisado.get("titulo") or artigo.get("titulo", "")
            artigo["conteudo_markdown"] = (
                revisado.get("conteudo_markdown")
                or artigo.get("conteudo_markdown")
                or artigo.get("descricao", "")
            )
            artigo["descricao"] = artigo["conteudo_markdown"]
            # Persistir as fontes completas; apenas os trechos enviados ao LLM são compactados.
            artigo["evidencias"] = evidencias_completas
            artigo["verificacao_factual"] = verificacao
            validacao_fontes_final = avaliar_fontes_independentes(artigo["evidencias"])
            if not validacao_fontes_final["aprovada"]:
                resultado["atualizacoes_rejeitadas"] += 1
                motivo_fontes = "fontes_independentes_insuficientes_apos_revisao"
                resultado.setdefault("avisos_fontes", []).append({
                    "topico": topic,
                    "motivos": validacao_fontes_final["problemas"],
                    "etapa": "revisao_final",
                })
                artigo["status"] = "erro_verificacao"
                artigo["verificacao_factual"] = {
                    **verificacao,
                    "estado": "erro",
                    "aprovada": False,
                    "erro": motivo_fontes,
                    "validacao_fontes": validacao_fontes_final,
                }
                update_id = repo.salvar_atualizacao(_montar_modelo_update(artigo, topic, avaliacao, agora))
                resultado["ids"].append(update_id)
                continue

            if verificacao.get("estado") != "ok" or not verificacao.get("aprovada", False):
                resultado["atualizacoes_rejeitadas"] += 1
                artigo["status"] = "erro_verificacao" if verificacao.get("estado") != "ok" else "rejeitado"
                artigo["verificacao_factual"] = {
                    **verificacao,
                    "estado_editorial": "nao_avaliado",
                }
            else:
                try:
                    qualidade = exigir_qualidade_editorial(
                        "radar",
                        artigo.get("titulo", ""),
                        artigo.get("resumo", ""),
                        artigo.get("conteudo_markdown", ""),
                        artigo.get("evidencias", []),
                    )
                except ValueError as erro_editorial:
                    motivo = str(erro_editorial)
                    resultado["atualizacoes_rejeitadas"] += 1
                    resultado.setdefault("avisos_editoriais", []).append({
                        "topico": topic,
                        "motivo": motivo,
                    })
                    artigo["status"] = "rejeitado"
                    artigo["justificativa_editorial"] = (
                        f"Reprovado na validação editorial após revisão: {motivo}"
                    )
                    artigo["limitacoes"] = list(artigo.get("limitacoes") or []) + [motivo]
                    artigo["verificacao_factual"] = {
                        **verificacao,
                        "estado_editorial": "reprovado",
                        "erro_editorial": motivo,
                    }
                else:
                    # Aprovação editorial e prontidão visual são estados distintos.
                    resultado["atualizacoes_aprovadas"] += 1
                    resultado["atualizacoes_editorialmente_aprovadas"] += 1
                    artigo["status"] = "aprovado"
                    artigo["verificacao_factual"] = {
                        **verificacao,
                        "estado_editorial": "aprovado",
                        "qualidade_editorial": qualidade,
                        "validacao_fontes": validacao_fontes_final,
                        "estado_visual": "pronto" if imagem_pronta else "pendente_imagem",
                        "motivo_visual": None if imagem_pronta else "imagem_especifica_ausente_ou_incompleta",
                    }

            if artigo.get("status") == "aprovado" and imagem_pronta and db is not None:
                try:
                    if daily_reservation_id is None:
                        daily_reservation_id = reservar_cota_diaria(
                            db, "radar", f"{topic}:{agora.isoformat()}"
                        )
                except LimiteDiarioAtingido as exc:
                    resultado["limite_diario_atingido"] = str(exc)
                    resultado.setdefault("avisos_limite", []).append({
                        "categoria": "radar",
                        "motivo": str(exc),
                    })
                    break

            update_id = repo.salvar_atualizacao(_montar_modelo_update(artigo, topic, avaliacao, agora))
            resultado["ids"].append(update_id)
            if daily_reservation_id is not None:
                atualizar_reserva_cota(db, daily_reservation_id, "published")
                # O teto do Radar é global: no máximo uma atualização por dia,
                # mesmo quando a coleta contém vários tópicos aprovados.
                break
        repo.commit()
        return resultado
    except Exception:
        repo.rollback()
        raise
    finally:
        if owns_db:
            db.close()


def _extrair_evidencia_github(url: str) -> dict[str, Any] | None:
    """Extrai metadados e README diretamente da API pública do GitHub."""
    try:
        parsed = urlsplit(str(url or ""))
    except ValueError:
        return None
    partes = [parte for parte in parsed.path.strip("/").split("/") if parte]
    if parsed.hostname != "github.com" or len(partes) < 2:
        return None
    owner, repo = partes[0], partes[1].removesuffix(".git")
    if not owner or not repo:
        return None

    endpoint = f"https://api.github.com/repos/{owner}/{repo}"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "DigitalTechRadar/1.0",
    }
    resposta_repo = requests.get(endpoint, headers=headers, timeout=15)
    resposta_repo.raise_for_status()
    metadados = resposta_repo.json()

    resposta_readme = requests.get(
        f"{endpoint}/readme",
        headers=headers,
        timeout=15,
    )
    resposta_readme.raise_for_status()
    readme = resposta_readme.json()
    conteudo_codificado = str(readme.get("content") or "")
    if readme.get("encoding") == "base64":
        conteudo_readme = base64.b64decode(conteudo_codificado).decode(
            "utf-8", errors="replace"
        )
    else:
        conteudo_readme = conteudo_codificado

    if len(conteudo_readme.strip()) < MIN_EXTRACTED_CHARS:
        return None

    campos = [
        f"Repositório: {metadados.get('full_name') or owner + '/' + repo}",
        f"Descrição oficial: {metadados.get('description') or 'Não informada'}",
        f"Linguagem principal: {metadados.get('language') or 'Não informada'}",
        f"Tópicos oficiais: {', '.join(metadados.get('topics') or [])}",
        f"Data de criação: {metadados.get('created_at') or 'Não informada'}",
        f"Última atualização: {metadados.get('updated_at') or 'Não informada'}",
        f"Estrelas observadas na API: {metadados.get('stargazers_count')}",
        f"Forks observados na API: {metadados.get('forks_count')}",
        "README oficial:",
        conteudo_readme,
    ]
    conteudo = "\n".join(campos).strip()
    if len(conteudo) < MIN_EXTRACTED_CHARS:
        return None
    return {
        "fonte_extraida": True,
        "conteudo_fonte": conteudo[:30000],
        "url_canonica_fonte": str(metadados.get("html_url") or url),
        "source_role": "primaria",
    }


def _extrair_evidencias(sinais: list[RadarSignal]) -> list[dict[str, Any]]:
    """Extrai fontes de domínios distintos, priorizando a origem primária."""
    evidencias = []
    for sinal in selecionar_sinais_para_pesquisa(sinais):
        extraido = None
        if str(sinal.source_type or "").lower() == "github":
            try:
                extraido = _extrair_evidencia_github(sinal.source_url)
            except Exception:
                extraido = None
        if not extraido:
            try:
                extraido = extrair_conteudo_fonte(sinal.source_url)
            except Exception:
                continue
        if not extraido.get("fonte_extraida") or not extraido.get("conteudo_fonte"):
            continue
        try:
            imagem = extrair_og_image_segura(sinal.source_url)
        except Exception:
            imagem = {}
        papel_fonte = (sinal.raw or {}).get("source_role") or (sinal.raw or {}).get("papel_fonte")
        if not papel_fonte:
            nivel_fonte = classificar_confiabilidade(sinal.source_url).get("nivel")
            papel_fonte = (
                "primary" if nivel_fonte == "alta"
                else "independent" if nivel_fonte == "media"
                else "unclassified"
            )
        evidencias.append({
            "url": sinal.source_url,
            "titulo": sinal.title,
            "resumo": sinal.summary,
            "fonte": sinal.source_name,
            "source_type": sinal.source_type,
            "source_role": papel_fonte,
            "source_name": sinal.source_name,
            "metrics": sinal.metrics,
            **extraido,
            **(imagem if isinstance(imagem, dict) else {}),
        })
    return evidencias


def _extrair_json_resposta(texto: str) -> dict[str, Any]:
    """Extrai um objeto JSON completo respeitando strings e caracteres escapados."""
    bruto = str(texto or "").strip()
    marcador = chr(96) * 3
    if bruto.startswith(marcador):
        bruto = bruto.split("\n", 1)[-1]
        if bruto.endswith(marcador):
            bruto = bruto[:-3]
    inicio = bruto.find("{")
    if inicio < 0:
        raise ValueError("resposta_radar_sem_json")

    profundidade = 0
    dentro_string = False
    escapado = False
    fim = -1
    for indice in range(inicio, len(bruto)):
        caractere = bruto[indice]
        if dentro_string:
            if escapado:
                escapado = False
            elif caractere == "\\":
                escapado = True
            elif caractere == '"':
                dentro_string = False
            continue
        if caractere == '"':
            dentro_string = True
        elif caractere == "{":
            profundidade += 1
        elif caractere == "}":
            profundidade -= 1
            if profundidade == 0:
                fim = indice
                break
    if fim < 0:
        raise ValueError("resposta_radar_json_incompleto")
    dados = json.loads(bruto[inicio:fim + 1])
    if not isinstance(dados, dict):
        raise ValueError("resposta_radar_formato_invalido")
    return dados



def _item_visual_valido(nome: str, consulta: str, corpo: str) -> bool:
    """Rejeita nomes de repositório e consultas sem um alvo visual específico."""
    nome = str(nome or "").strip()
    consulta = str(consulta or "").strip()
    if not nome or not consulta or nome.casefold() not in str(corpo or "").casefold():
        return False
    nome_normalizado = re.sub(r"\s+", " ", nome.casefold()).strip()
    consulta_normalizada = re.sub(r"\s+", " ", consulta.casefold()).strip()
    if nome_normalizado == consulta_normalizada or "/" in nome or "\\" in nome:
        return False
    tokens_nome = re.findall(r"[a-z0-9]+", nome.casefold())
    tokens_consulta = set(re.findall(r"[a-z0-9]+", consulta.casefold()))
    if not 1 <= len(tokens_nome) <= 3:
        return False
    termos_repositorio = {"repo", "repository", "github", "playground", "project", "projeto", "slug"}
    if any(token in termos_repositorio for token in tokens_nome):
        return False
    if nome_normalizado in {"ai", "generative ai", "artificial intelligence", "technology", "software"}:
        return False
    if not all(token in tokens_consulta for token in tokens_nome):
        return False
    descritores_visuais = {
        "logo", "logotipo", "interface", "screenshot", "captura", "dashboard",
        "painel", "placa", "board", "chip", "hardware", "produto", "product",
        "device", "app", "aplicativo", "diagrama", "diagram", "arquitetura",
        "architecture", "terminal", "foto", "photo", "photograph", "imagem",
        "image", "framework", "library", "biblioteca", "modelo", "model",
        "sensor", "tela", "screen", "robot", "robotica",
    }
    return bool(tokens_consulta & descritores_visuais)


def _gerar_atualizacao(topic, sinais, avaliacao, evidencias) -> dict[str, Any]:
    evidencias_prompt = compactar_evidencias_para_prompt(evidencias, str(topic))
    prompt = f"""Você é editor do Radar Tech do DigitalTech. Escreva uma atualização curta em português brasileiro.
Explique o sinal, por que merece atenção e limite claramente o que os dados não permitem afirmar.
Não invente números, crescimento, fontes ou URLs. Use apenas as evidências fornecidas.
Responda somente JSON válido com exatamente estas chaves:
{{
  "titulo": "título",
  "resumo": "resumo curto",
  "corpo_markdown": "texto completo em Markdown",
  "itens_visuais": [{{"nome": "nome exato do produto ou assunto", "consulta": "consulta específica para localizar a imagem correspondente"}}]
}}
IMAGEM É OBRIGATÓRIA PARA PUBLICAÇÃO NO SITE:
- Retorne exatamente um item_visual principal, diretamente relacionado ao assunto central da atualização.
- O nome do item deve aparecer literalmente no corpo_markdown e ter de 1 a 3 termos.
- A consulta deve ser diferente do nome e conter um descritor visual específico: logo, interface screenshot, dashboard, development board, chip, hardware, product photo ou architecture diagram.
- Para projetos/repositórios de software, NÃO use nome do repositório, proprietário, slug ou "playground". Escolha a tecnologia, framework, produto, dispositivo ou interface real explicitamente citada nas evidências. Exemplo: nome "NestJS"; consulta "NestJS framework logo".
- Para hardware, prefira o modelo exato da placa/dispositivo. Exemplo: nome "ESP32"; consulta "ESP32 development board photo".
- Para aplicativos, prefira o nome do produto e a interface real. Exemplo: nome "GlowGuide AI"; consulta "GlowGuide AI app interface screenshot".
- Não use "IA", "tecnologia" ou outro conceito amplo como único nome visual.
- Não invente imagens, autores, licenças ou fontes. Não use consultas genéricas ou imagens decorativas.
- Se não houver imagem específica adequada, descreva um item visual alternativo realmente representativo do assunto; nunca declare que a imagem existe. O código fará a busca e validará a correspondência e a licença.
- Uma atualização sem imagem válida não pode ser aprovada nem publicada.
Tema: {topic}
Classificação: {avaliacao.classification}
Justificativa: {avaliacao.rationale}
Limitações: {', '.join(avaliacao.limitations) or 'nenhuma'}
Evidências: {evidencias_prompt}
"""
    dados = None
    erros_formato = []
    provedores_excluidos: set[str] = set()
    aviso_visual_final = None
    for tentativa in range(3):
        resultado = None
        try:
            resultado = gerar_texto_com_metadados(
                prompt,
                provedores_excluidos=provedores_excluidos,
            )
            candidato = _extrair_json_resposta(resultado["texto"])
            titulo_teste = str(candidato.get("titulo") or "").strip()
            resumo_teste = str(candidato.get("resumo") or "").strip()
            corpo_teste = str(candidato.get("corpo_markdown") or "").strip()
            if not titulo_teste or not resumo_teste or not corpo_teste:
                raise ValueError("resposta_radar_sem_campos_editoriais_obrigatorios")
            itens_teste = candidato.get("itens_visuais")
            itens_teste_validos = []
            if isinstance(itens_teste, list):
                for item_teste in itens_teste:
                    item_teste = item_teste if isinstance(item_teste, dict) else {}
                    if _item_visual_valido(
                        item_teste.get("nome"), item_teste.get("consulta"), corpo_teste
                    ):
                        itens_teste_validos.append({
                            "nome": str(item_teste.get("nome")).strip(),
                            "consulta": str(item_teste.get("consulta")).strip(),
                        })
            if itens_teste_validos:
                candidato["itens_visuais"] = itens_teste_validos[:1]
                if len(itens_teste_validos) > 1:
                    candidato["aviso_visual"] = "itens_visuais_excedentes_ignorados"
                dados = candidato
                break
            aviso_visual_final = (
                "item_visual_invalido_ignorado"
                if isinstance(itens_teste, list) and itens_teste
                else "itens_visuais_ausentes_ou_invalidos"
            )
            erros_formato.append(aviso_visual_final)
            if tentativa < 2:
                prompt += (
                    "\n\nRECUPERAÇÃO VISUAL: o item visual anterior não foi específico ou verificável. "
                    "Não use nome de repositório, proprietário, slug, playground ou conceito abstrato. "
                    "Escolha uma tecnologia, produto, dispositivo ou interface explicitamente citada "
                    "no corpo e nas evidências. O nome deve ter 1 a 3 termos, aparecer literalmente "
                    "no corpo e a consulta deve ser diferente do nome, conter o nome completo e "
                    "um descritor visual específico (logo, interface screenshot, dashboard, "
                    "development board, chip ou product photo). Retorne exatamente um item visual."
                )
                continue
            dados = candidato
            break
        except (ValueError, json.JSONDecodeError) as exc:
            erros_formato.append(str(exc))
            if resultado and resultado.get("provedor"):
                provedores_excluidos.add(str(resultado["provedor"]).lower())
            if tentativa < 2:
                prompt += (
                    "\n\nRECUPERAÇÃO DE FORMATO: a resposta anterior não cumpriu o schema. "
                    "Retorne novamente um único objeto JSON válido com titulo, resumo, "
                    "corpo_markdown e itens_visuais. Use somente as evidências fornecidas. "
                    "Não invente fatos, fontes, números ou URLs."
                )
    if dados is None:
        raise ValueError("resposta_radar_invalida_apos_recuperacao:" + ";".join(erros_formato))
    titulo = str(dados.get("titulo") or "").strip()
    resumo = str(dados.get("resumo") or "").strip()
    corpo = str(dados.get("corpo_markdown") or "").strip()
    itens = dados.get("itens_visuais")
    aviso_visual = dados.get("aviso_visual") or aviso_visual_final
    itens_validos = []
    if not isinstance(itens, list):
        aviso_visual = "itens_visuais_ausentes_ou_invalidos"
    else:
        for item in itens:
            nome = str(item.get("nome") or "").strip() if isinstance(item, dict) else ""
            consulta = str(item.get("consulta") or "").strip() if isinstance(item, dict) else ""
            if _item_visual_valido(nome, consulta, corpo):
                itens_validos.append({"nome": nome, "consulta": consulta})
            else:
                aviso_visual = "item_visual_invalido_ignorado"
    if len(itens_validos) > 1:
        aviso_visual = "itens_visuais_excedentes_ignorados"
    itens = itens_validos[:1]
    if not titulo or not resumo or not corpo:
        raise ValueError("resposta_radar_sem_campos_editoriais_obrigatorios")
    return {
        "titulo": titulo,
        "resumo": resumo[:120],
        "descricao": corpo,
        "itens_visuais": itens,
        "aviso_visual": aviso_visual,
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
