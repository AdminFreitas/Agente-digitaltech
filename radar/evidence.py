"""Validação determinística de independência e seleção de fontes do Radar Tech."""
from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
from typing import Any
from urllib.parse import urlsplit

try:
    import tldextract
except ImportError:  # mantém o módulo importável em ambientes mínimos
    tldextract = None

MAX_RESEARCH_SOURCES = 8
MIN_EXTRACTED_CHARS = 80
MAX_PROMPT_SOURCE_CHARS = 700

_STOPWORDS_PROMPT = {
    "para", "com", "que", "uma", "por", "dos", "das", "the", "and", "with",
    "from", "this", "that", "about", "into", "use", "using", "when", "will",
    "your", "their", "does", "not", "are", "was", "has", "have", "can",
    "all", "our", "also", "more", "than", "over", "under", "through",
}


def compactar_evidencias_para_prompt(
    evidencias: list[dict[str, Any]],
    texto_referencia: str = "",
    limite_por_fonte: int = MAX_PROMPT_SOURCE_CHARS,
) -> list[dict[str, Any]]:
    """Reduz o texto enviado ao LLM sem alterar as evidências completas persistidas."""
    limite = max(300, int(limite_por_fonte))
    termos_referencia = {
        termo for termo in re.findall(r"[a-z0-9À-ÿ][a-z0-9À-ÿ._+-]{2,}", str(texto_referencia).casefold())
        if len(termo) > 3 and termo not in _STOPWORDS_PROMPT
    }
    compactadas: list[dict[str, Any]] = []
    for evidencia in evidencias or []:
        if not isinstance(evidencia, dict):
            continue
        item = dict(evidencia)
        conteudo = str(item.get("conteudo_fonte") or "")
        if not conteudo or len(conteudo) <= limite:
            compactadas.append(item)
            continue

        sentencas = [
            trecho.strip()
            for trecho in re.split(r"(?<=[.!?])\s+|\n+", conteudo)
            if trecho.strip()
        ]
        # Mantém a primeira sentença como contexto quando ela cabe inteira.
        # Para cada sentença relevante, tenta preservar também as vizinhas:
        # ressalvas, negações e explicações frequentemente aparecem logo ao lado.
        selecionadas = {0} if sentencas and len(sentencas[0]) <= limite else set()
        pontuadas = []
        for indice, sentenca in enumerate(sentencas):
            termos = {
                termo for termo in re.findall(r"[a-z0-9À-ÿ][a-z0-9À-ÿ._+-]{2,}", sentenca.casefold())
                if len(termo) > 3 and termo not in _STOPWORDS_PROMPT
            }
            pontuacao = len(termos & termos_referencia)
            if pontuacao:
                pontuadas.append((pontuacao, indice))

        for _, indice in sorted(pontuadas, key=lambda par: (-par[0], par[1])):
            grupo = {indice}
            if indice > 0:
                grupo.add(indice - 1)
            if indice + 1 < len(sentencas):
                grupo.add(indice + 1)
            candidato = "\n".join(sentencas[i] for i in sorted(selecionadas | grupo))
            if len(candidato) <= limite:
                selecionadas.update(grupo)
                continue

            # Não descarte a sentença mais relevante apenas porque suas
            # vizinhas não cabem juntas. Priorize o núcleo e acrescente
            # contexto adjacente individualmente enquanto houver orçamento.
            candidato_nucleo = "\n".join(
                sentencas[i] for i in sorted(selecionadas | {indice})
            )
            if len(candidato_nucleo) > limite:
                continue
            selecionadas.add(indice)
            for vizinha in (indice - 1, indice + 1):
                if vizinha < 0 or vizinha >= len(sentencas) or vizinha in selecionadas:
                    continue
                candidato_vizinho = "\n".join(
                    sentencas[i] for i in sorted(selecionadas | {vizinha})
                )
                if len(candidato_vizinho) <= limite:
                    selecionadas.add(vizinha)

        trecho = "\n".join(sentencas[i] for i in sorted(selecionadas))
        if not trecho:
            trecho = conteudo[:limite]
        trecho_prompt = trecho[:limite]
        item["conteudo_fonte"] = trecho_prompt
        item["conteudo_truncado_para_prompt"] = len(trecho) > limite or len(trecho_prompt) < len(conteudo)
        item["conteudo_compactado_para_prompt"] = True
        item["conteudo_fonte_caracteres_original"] = len(conteudo)
        item["conteudo_fonte_caracteres_prompt"] = len(trecho_prompt)
        compactadas.append(item)
    return compactadas

# Plataformas de discussão, redes sociais e distribuidores de comunicados não
# contam como confirmação editorial independente por si só.
_DOMINIOS_NAO_INDEPENDENTES = {
    "github.com", "github.io", "gitlab.com", "bitbucket.org",
    "reddit.com", "redd.it", "news.ycombinator.com", "ycombinator.com",
    "google.com", "accounts.google.com", "news.google.com",
    "medium.com", "substack.com", "pypi.org", "npmjs.com", "rubygems.org", "crates.io", "linkedin.com", "facebook.com",
    "instagram.com", "x.com", "twitter.com", "youtube.com", "youtu.be",
    "tiktok.com", "discord.com", "t.me",
}
_DOMINIOS_SINDICADOS = {
    "prnewswire.com", "businesswire.com", "globenewswire.com",
    "accesswire.com", "einpresswire.com", "prweb.com", "newsfilecorp.com",
    "cision.com", "issuewire.com",
}


def dominio_registravel(url: str) -> str:
    """Retorna o domínio registrável; subdomínios não viram fontes distintas."""
    try:
        host = (urlsplit(str(url or "")).hostname or "").strip(".").lower()
    except ValueError:
        return ""
    if not host:
        return ""
    if host.startswith("www."):
        host = host[4:]
    if tldextract is not None:
        extraido = tldextract.TLDExtract(suffix_list_urls=())(host)
        dominio = getattr(extraido, "top_domain_under_public_suffix", "") or ""
        if dominio:
            return dominio.lower()
    partes = host.split(".")
    return ".".join(partes[-2:]) if len(partes) >= 2 else host


_GRUPOS_PROPRIETARIOS_PADRAO = {
    "github.com": "github",
    "github.blog": "github",
    "google.com": "google",
    "projectzero.google": "google",
    "blog.google": "google",
    "googleblog.com": "google",
    "microsoft.com": "microsoft",
    "amazon.com": "amazon",
    "cloudflare.com": "cloudflare",
    "nestjs.com": "nestjs",
    "qdrant.tech": "qdrant",
    "qdrant.io": "qdrant",
    "elementary.io": "elementary",
    "thoughtworks.com": "thoughtworks",
    "anmolkabra.com": "anmolkabra",
    "wired.com": "conde-nast",
    "arstechnica.com": "conde-nast",
    "theverge.com": "vox-media",
    "vox.com": "vox-media",
    "techcrunch.com": "yahoo",
    "yahoo.com": "yahoo",
    "tomshardware.com": "future",
    "techradar.com": "future",
}


def _mapa_grupos_proprietarios() -> dict[str, str]:
    """Agrupa domínios conhecidos e permite complementação por configuração."""
    resultado = {
        dominio_registravel(f"https://{dominio}"): grupo
        for dominio, grupo in _GRUPOS_PROPRIETARIOS_PADRAO.items()
    }
    bruto = os.getenv("RADAR_SOURCE_OWNER_GROUPS", "").strip()
    if not bruto:
        return resultado
    try:
        dados = json.loads(bruto)
    except json.JSONDecodeError as exc:
        raise ValueError("radar_source_owner_groups_json_invalido") from exc
    if not isinstance(dados, dict):
        raise ValueError("radar_source_owner_groups_formato_invalido")
    for dominio, grupo in dados.items():
        chave = dominio_registravel(f"https://{dominio}")
        valor = str(grupo or "").strip().casefold()
        if chave and valor:
            resultado[chave] = valor
    return resultado


def _url_e_host(evidencia: dict[str, Any]) -> tuple[str, str, str]:
    url = evidencia.get("url_canonica_fonte") or evidencia.get("url")
    if not isinstance(url, str):
        return "", "", ""
    try:
        parsed = urlsplit(url.strip())
    except ValueError:
        return "", "", ""
    if parsed.scheme.lower() not in {"https", "http"} or not parsed.hostname:
        return "", "", ""
    host = parsed.hostname.lower().rstrip(".")
    return url.strip(), host, dominio_registravel(url)


def _normalizar_autor(valor: Any) -> str:
    """Normaliza autoria para impedir que variações de espaços criem autores distintos."""
    texto = unicodedata.normalize("NFKC", str(valor or "")).casefold()
    return re.sub(r"\s+", " ", texto).strip()


def _papel_fonte(evidencia: dict[str, Any], host: str) -> str:
    papel = str(evidencia.get("source_role") or evidencia.get("papel_fonte") or "").strip().lower()
    if papel in {"primary", "primaria", "fonte_primaria"}:
        return "primaria"
    if papel in {"independent", "independente", "fonte_independente"}:
        return "independente"
    # Um papel explícito desconhecido não pode cair no fallback permissivo de RSS.
    if papel:
        return ""
    tipo = str(evidencia.get("source_type") or "").strip().lower()
    if tipo == "github" and host == "github.com":
        return "primaria"
    # RSS, agregadores e fóruns não são confirmação independente por padrão.
    # O coletor deve atribuir explicitamente o papel após classificar o domínio.
    return ""


def avaliar_fontes_independentes(evidencias: list[dict[str, Any]] | None) -> dict[str, Any]:
    """Exige fonte primária extraída e confirmação externa em domínio independente.

    A independência é aferida por domínio registrável e por grupos de propriedade
    configurados. Domínios distintos não provam, isoladamente, proprietários distintos.
    """
    grupos = _mapa_grupos_proprietarios()
    por_dominio: dict[str, dict[str, Any]] = {}
    fontes_invalidas = 0
    fingerprints: set[str] = set()
    titulos_autores: set[tuple[str, str]] = set()

    for evidencia in evidencias or []:
        if not isinstance(evidencia, dict):
            fontes_invalidas += 1
            continue
        # Imagens editoriais são anexos visuais, não fontes factuais.
        if evidencia.get("tipo") == "imagem_item_visual":
            continue
        conteudo = evidencia.get("conteudo_fonte")
        if not evidencia.get("fonte_extraida") or not isinstance(conteudo, str):
            fontes_invalidas += 1
            continue
        if len(conteudo.strip()) < MIN_EXTRACTED_CHARS:
            fontes_invalidas += 1
            continue
        titulo_pagina = str(evidencia.get("titulo_fonte") or evidencia.get("titulo") or "").casefold().strip()
        titulo_bloqueado = (
            titulo_pagina in {"sign in", "login", "access denied", "page not found", "not found"}
            or any(marcador in titulo_pagina for marcador in (
                "verify you are human", "checking your browser", "captcha",
                "acesso negado", "página não encontrada",
            ))
        )
        if titulo_bloqueado:
            fontes_invalidas += 1
            continue
        url, host, dominio = _url_e_host(evidencia)
        if not url or not dominio:
            fontes_invalidas += 1
            continue
        if dominio in _DOMINIOS_SINDICADOS or host in _DOMINIOS_SINDICADOS:
            fontes_invalidas += 1
            continue
        papel = _papel_fonte(evidencia, host)
        if not papel:
            fontes_invalidas += 1
            continue

        # Republicações idênticas não contam como confirmação independente,
        # mesmo quando aparecem em domínios diferentes.
        titulo = re.sub(r"\s+", " ", str(evidencia.get("titulo_fonte") or evidencia.get("titulo") or "").casefold()).strip()
        autor = _normalizar_autor(evidencia.get("autor_fonte") or evidencia.get("autor"))
        corpo = re.sub(r"\W+", " ", conteudo.casefold(), flags=re.UNICODE).strip()
        fingerprint = hashlib.sha256(corpo[:6000].encode("utf-8")).hexdigest() if corpo else ""
        chave_titulo_autor = (titulo, autor) if titulo and autor else None
        duplicada = bool(fingerprint and fingerprint in fingerprints)
        duplicada = duplicada or bool(chave_titulo_autor and chave_titulo_autor in titulos_autores)
        if duplicada:
            fontes_invalidas += 1
            continue
        if fingerprint:
            fingerprints.add(fingerprint)
        if chave_titulo_autor:
            titulos_autores.add(chave_titulo_autor)

        atual = por_dominio.get(dominio)
        if atual is None:
            por_dominio[dominio] = {
                "dominio": dominio,
                "url": url,
                "papeis": {papel},
                "grupo_proprietario": grupos.get(dominio, dominio),
                "source_type": evidencia.get("source_type"),
                "autores": {autor} if autor else set(),
                "fontes_autoria": [{"url": url, "autor": autor}],
            }
        else:
            atual["papeis"].add(papel)
            if autor:
                atual["autores"].add(autor)
            atual.setdefault("fontes_autoria", []).append({"url": url, "autor": autor})

    primarias = [item for item in por_dominio.values() if "primaria" in item["papeis"]]
    independentes = [item for item in por_dominio.values() if "independente" in item["papeis"]]
    grupos_primarios = {item["grupo_proprietario"] for item in primarias}
    autores_primarios = {
        autor for item in primarias for autor in item.get("autores", set())
    }
    # Exclui apenas o artigo assinado pelo autor da fonte primária. Um artigo
    # elegível do mesmo domínio continua válido, mesmo que outro artigo desse
    # veículo tenha autoria coincidente.
    independentes_validas = []
    for item in independentes:
        fontes_autoria = item.get("fontes_autoria") or [
            {"url": item["url"], "autor": autor} for autor in item.get("autores", set())
        ] or [{"url": item["url"], "autor": ""}]
        fontes_elegiveis = [
            fonte for fonte in fontes_autoria
            if not fonte.get("autor") or fonte["autor"] not in autores_primarios
        ]
        autores_elegiveis = {
            fonte["autor"] for fonte in fontes_elegiveis if fonte.get("autor")
        }
        if (
            item["grupo_proprietario"] in grupos_primarios
            or item["dominio"] in _DOMINIOS_NAO_INDEPENDENTES
            or not fontes_elegiveis
        ):
            continue
        # O domínio continua contando como um único grupo, mas sua URL
        # representativa deve ser um artigo cuja autoria seja elegível.
        item["url"] = fontes_elegiveis[0]["url"]
        item["autores_independentes_validos"] = autores_elegiveis
        independentes_validas.append(item)

    # Fontes da mesma organização ou do mesmo autor pertencem ao mesmo grupo
    # e não podem ser contadas como confirmações independentes separadas.
    pais: dict[str, str] = {}

    def encontrar(chave: str) -> str:
        pais.setdefault(chave, chave)
        if pais[chave] != chave:
            pais[chave] = encontrar(pais[chave])
        return pais[chave]

    def unir(a: str, b: str) -> None:
        raiz_a, raiz_b = encontrar(a), encontrar(b)
        if raiz_a != raiz_b:
            pais[raiz_b] = raiz_a

    for item in independentes_validas:
        chave_dominio = f"dominio:{item['dominio']}"
        unir(chave_dominio, f"grupo:{item['grupo_proprietario']}")
        for autor in item.get("autores_independentes_validos", set()):
            unir(chave_dominio, f"autor:{autor}")

    grupos_independentes = {
        encontrar(f"dominio:{item['dominio']}")
        for item in independentes_validas
    }
    total_grupos_independentes = len(grupos_independentes)
    aprovada = bool(primarias) and total_grupos_independentes >= 2

    problemas = []
    if not primarias:
        problemas.append("fonte_primaria_extraida_ausente")
    if not independentes:
        problemas.append("fonte_independente_extraida_ausente")
    elif total_grupos_independentes < 2:
        problemas.append("fontes_independentes_insuficientes")
        if (
            any(item["grupo_proprietario"] in grupos_primarios for item in independentes)
            or len({item["grupo_proprietario"] for item in independentes_validas}) < len(independentes_validas)
        ):
            problemas.append("fontes_compartilham_dominio_ou_grupo_proprietario")
        autores_independentes = [
            autor for item in independentes_validas
            for autor in item.get("autores_independentes_validos", set())
        ]
        if (
            len(set(autores_independentes)) < len(autores_independentes)
            or any(item.get("autores", set()) & autores_primarios for item in independentes)
        ):
            problemas.append("fontes_compartilham_autor")
    if fontes_invalidas:
        problemas.append("fontes_invalidas_ou_sem_extracao_adequada")
    return {
        "aprovada": aprovada,
        "fontes_primarias": [item["url"] for item in primarias],
        "fontes_independentes": [item["url"] for item in independentes],
        "fontes_independentes_validas": [item["url"] for item in independentes_validas],
        "total_grupos_independentes": total_grupos_independentes,
        "dominios": sorted(por_dominio),
        "total_dominios": len(por_dominio),
        "fontes_invalidas": fontes_invalidas,
        "problemas": problemas,
        "limitacao": "exige_uma_fonte_primaria_e_dois_grupos_independentes_por_organizacao_e_autoria",
    }



def selecionar_sinais_para_pesquisa(sinais: list[Any], limite: int = MAX_RESEARCH_SOURCES) -> list[Any]:
    """Prioriza a origem primária e seleciona no máximo uma URL por domínio."""
    prioridade = {"github": 0, "rss": 1, "hackernews": 2, "last30days": 3}
    ordenados = sorted(
        sinais or [],
        key=lambda item: prioridade.get(str(getattr(item, "source_type", "")).lower(), 3),
    )
    selecionados = []
    dominios = set()
    urls = set()
    for sinal in ordenados:
        url = str(getattr(sinal, "source_url", "") or "")
        dominio = dominio_registravel(url)
        if not dominio or dominio in dominios or url in urls:
            continue
        try:
            host = (urlsplit(url).hostname or "").lower()
        except ValueError:
            continue
        if dominio in _DOMINIOS_NAO_INDEPENDENTES and str(getattr(sinal, "source_type", "")).lower() != "github":
            continue
        dominios.add(dominio)
        urls.add(url)
        selecionados.append(sinal)
        if len(selecionados) >= max(1, int(limite)):
            break
    return selecionados
