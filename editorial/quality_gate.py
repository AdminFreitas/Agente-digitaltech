"""Barreiras determinísticas de qualidade editorial antes de persistir/publicar."""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from urllib.parse import urlparse


def _normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", str(texto or "").lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", texto).strip()


def _tokens(texto: str) -> set[str]:
    stop = {"para", "com", "sem", "uma", "uns", "das", "dos", "que", "como", "sobre", "entre", "por", "mais", "menos", "the", "and", "for", "with"}
    return {t for t in _normalizar(texto).split() if len(t) > 2 and t not in stop}


def similaridade_assunto(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    jaccard = len(ta & tb) / len(ta | tb) if ta and tb else 0.0
    cobertura = len(ta & tb) / min(len(ta), len(tb)) if ta and tb else 0.0
    sequencia = SequenceMatcher(None, _normalizar(a), _normalizar(b)).ratio()
    return max(jaccard, cobertura * 0.92, sequencia * 0.85)


def encontrar_pauta_repetida(tema: str, titulos_existentes: list[str], limite: float = 0.68) -> str | None:
    """Retorna o título semelhante mais próximo; não usa LLM nem cria conteúdo."""
    tema_tokens = _tokens(tema)
    if len(tema_tokens) < 3:
        return None
    melhor, score_melhor = None, 0.0
    for titulo in titulos_existentes:
        score = similaridade_assunto(tema, titulo)
        if score > score_melhor:
            melhor, score_melhor = titulo, score
    return melhor if score_melhor >= limite else None


def _texto_sem_codigo(markdown: str) -> str:
    return re.sub(r"```.*?```|~~~.*?~~~", " ", str(markdown or ""), flags=re.S)


def _fontes_validas(evidencias: list[dict] | None) -> tuple[int, int]:
    urls = set()
    dominios = set()
    for item in evidencias or []:
        if not isinstance(item, dict) or not item.get("fonte_extraida") or not item.get("conteudo_fonte"):
            continue
        url = item.get("url") or item.get("url_canonica_fonte")
        if not isinstance(url, str) or not url.startswith(("https://", "http://")):
            continue
        urls.add(url)
        host = (urlparse(url).hostname or "").lower()
        if host.startswith("www."):
            host = host[4:]
        if host:
            dominios.add(host)
    return len(urls), len(dominios)


def avaliar_qualidade_editorial(tipo: str, titulo: str, resumo: str, corpo: str, evidencias: list[dict] | None = None) -> dict:
    """Avalia suficiência, desenvolvimento, repetição e rastreabilidade."""
    tipo = tipo.lower().strip()
    texto = _texto_sem_codigo(corpo)
    palavras = re.findall(r"\b[\wÀ-ÿ'-]+\b", texto)
    paragrafos = []
    for bloco in re.split(r"\n\s*\n", texto):
        # Remove cabeçalhos sem descartar o texto que eventualmente esteja
        # no mesmo bloco (Markdown válido não exige linha em branco após H2).
        paragrafo = re.sub(r"(?m)^\s*#{1,6}\s+.*$", "", bloco).strip()
        if len(re.findall(r"\b[\wÀ-ÿ'-]+\b", paragrafo)) >= 18:
            paragrafos.append(paragrafo)
    secoes = len(re.findall(r"(?m)^##?\s+\S", corpo or ""))
    fontes, dominios = _fontes_validas(evidencias)
    normalizados = [_normalizar(p) for p in paragrafos]
    repetidos = 0
    for i, atual in enumerate(normalizados):
        if any(similaridade_assunto(atual, anterior) >= 0.88 for anterior in normalizados[:i]):
            repetidos += 1

    sinais_praticos = {
        "exemplo": bool(re.search(r"\b(exemplo|na prática|caso de uso|cenário)\b", texto, re.I)),
        "passos": bool(re.search(r"\b(passos?|etapas?|tutorial|configure|configurar|implementar)\b", texto, re.I)),
        "comparacao": bool(re.search(r"\b(comparação|comparar|diferença|vantagens|desvantagens|alternativa)\b", texto, re.I)),
        "aplicacao": bool(re.search(r"\b(aplicação|aplicações|quando usar|como usar|utilizar|uso real)\b", texto, re.I)),
        "limitacoes": bool(re.search(r"\b(limitações|limitação|riscos|cuidados|restrições|trade-off)\b", texto, re.I)),
        "codigo_ou_tabela": bool(re.search(r"(?m)^\s*(```|\|.+\|)\s*$", corpo or "")),
    }
    problemas = []
    if not titulo or len(titulo.strip()) < 12:
        problemas.append("titulo_sem_especificidade")
    if not resumo or len(resumo.strip()) < 35:
        problemas.append("resumo_insuficiente")
    if fontes < 1:
        problemas.append("sem_evidencia_fonte_rastreavel")

    if tipo == "artigo":
        if len(palavras) < 350:
            problemas.append("artigo_superficial_menos_de_350_palavras")
        if secoes < 2:
            problemas.append("artigo_sem_desenvolvimento_em_secoes")
        if len(paragrafos) < 4:
            problemas.append("artigo_com_poucos_paragrafos_desenvolvidos")
        if sum(sinais_praticos.values()) < 2:
            problemas.append("artigo_sem_exemplos_aplicacoes_comparacoes_ou_limitacoes")
    elif tipo == "noticia":
        if len(palavras) < 80:
            problemas.append("noticia_sem_contexto_minimo")
        if len(paragrafos) < 2:
            problemas.append("noticia_sem_contextualizacao_em_paragrafos")
        if not any(sinais_praticos[k] for k in ("aplicacao", "limitacoes")) and not re.search(r"\b(impacto|afeta|importa|contexto|consequência|consequencias)\b", texto, re.I):
            problemas.append("noticia_sem_contexto_ou_impacto")
    elif tipo == "radar":
        if len(palavras) < 70:
            problemas.append("radar_superficial")
        if len(paragrafos) < 2:
            problemas.append("radar_sem_contexto")
    else:
        raise ValueError(f"Tipo editorial desconhecido: {tipo}")

    if paragrafos and repetidos / len(paragrafos) > 0.25:
        problemas.append("repeticao_excessiva_de_paragrafos")

    return {
        "aprovada": not problemas,
        "tipo": tipo,
        "palavras": len(palavras),
        "secoes": secoes,
        "paragrafos_desenvolvidos": len(paragrafos),
        "fontes": fontes,
        "dominios_independentes": dominios,
        "sinais_praticos": [k for k, v in sinais_praticos.items() if v],
        "paragrafos_repetidos": repetidos,
        "problemas": problemas,
    }



def anexar_fontes_consultadas(markdown: str, evidencias: list[dict] | None = None) -> str:
    """Registra no próprio conteúdo as fontes efetivamente extraídas e usadas."""
    texto = str(markdown or "").strip()
    if not texto or re.search(r"(?im)^#{1,3}\s+fontes consultadas\s*$", texto):
        return texto
    fontes = []
    vistos = set()
    for item in evidencias or []:
        if not isinstance(item, dict) or not item.get("fonte_extraida") or not item.get("conteudo_fonte"):
            continue
        url = item.get("url") or item.get("url_canonica_fonte")
        if not isinstance(url, str) or not url.startswith(("https://", "http://")) or url in vistos:
            continue
        vistos.add(url)
        rotulo = (
            item.get("titulo_fonte")
            or item.get("site_fonte")
            or (urlparse(url).hostname or "Fonte consultada")
        )
        rotulo = re.sub(r"[\r\n\[\]]+", " ", str(rotulo)).strip()[:140] or "Fonte consultada"
        data = item.get("data_fonte")
        sufixo = f" — {data}" if data else ""
        fontes.append(f"- [{rotulo}]({url}){sufixo}")
    if not fontes:
        return texto
    return texto + "\n\n## Fontes consultadas\n\n" + "\n".join(fontes)

def exigir_qualidade_editorial(tipo: str, titulo: str, resumo: str, corpo: str, evidencias: list[dict] | None = None) -> dict:
    """Avalia e registra pontos de melhoria; qualidade editorial não veta a publicação."""
    resultado = avaliar_qualidade_editorial(tipo, titulo, resumo, corpo, evidencias)
    if not resultado["aprovada"]:
        motivos = ", ".join(resultado["problemas"])
        print(
            f"[Editorial] AVISO DE QUALIDADE | tipo={tipo} | título={titulo[:160]} | "
            f"palavras={resultado['palavras']} | pontos={motivos}. "
            "O resultado é registrado para melhoria e não interrompe a publicação.",
            flush=True,
        )
    else:
        print(
            f"[Editorial] Qualidade editorial dentro dos critérios | tipo={tipo} | "
            f"palavras={resultado['palavras']}.",
            flush=True,
        )
    return resultado
