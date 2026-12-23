"""Validação editorial de idioma para conteúdo público do DigitalTech.

A análise considera somente texto editorial. Código, URLs, citações,
links de fontes e seções bibliográficas não são classificados como prosa.
Termos técnicos isolados não caracterizam um parágrafo em inglês.
"""
from __future__ import annotations

import re
import unicodedata


_MARCADORES_INGLES = {
    "about", "after", "again", "all", "also", "am", "an", "and",
    "any", "are", "at", "be", "because", "before", "between",
    "both", "but", "by", "can", "could", "did", "does", "each",
    "either", "else", "every", "few", "for", "from", "further", "had",
    "has", "have", "he", "her", "here", "hers", "him", "his", "how",
    "if", "into", "is", "it", "its", "just", "less", "many",
    "may", "me", "might", "more", "most", "must", "my", "neither",
    "nor", "not", "of", "off", "on", "once", "only", "or",
    "other", "our", "ours", "out", "over", "own", "same", "she",
    "should", "since", "so", "some", "such", "than", "that", "the",
    "their", "theirs", "them", "then", "there", "these", "they",
    "this", "those", "through", "too", "under", "until", "up",
    "us", "very", "was", "we", "were", "what", "when", "where",
    "which", "while", "who", "whom", "why", "will", "with", "would",
    "you", "your", "yours", "step", "steps", "fails", "failed",
    "failure", "abort", "works", "working", "ensure", "ensures",
}

_RE_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
_RE_INLINE_CODE = re.compile(r"`[^`]*`")
_RE_URL = re.compile(r"https?://[^\s)>]+", re.IGNORECASE)
_RE_MD_LINK = re.compile(r"!?\[([^\]]*)\]\((<[^>]+>|[^)]*)\)")
_RE_MD_REFERENCE = re.compile(r"^\s{0,3}\[[^]]+\]:\s*\S+")
_RE_HTML_TAG = re.compile(r"<[^>]+>")
_RE_TOKEN = re.compile(r"[a-zA-ZÀ-ÿ]+(?:-[a-zA-ZÀ-ÿ]+)*")
_RE_HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
_SECOES_REFERENCIAS = {
    "bibliografia", "bibliografias", "fontes", "fontes consultadas",
    "referencia", "referencias", "referencias bibliograficas",
    "referencias e fontes", "sources", "references", "further reading",
    "works cited",
}


def _normalizar_rotulo_secao(rotulo: str) -> str:
    texto = unicodedata.normalize("NFKD", rotulo.lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", texto).strip()


def _preservar_rotulo_link(match: re.Match[str]) -> str:\n    """Preserva texto de links internos; remove apenas rótulos de links externos."""\n    destino = match.group(2).strip().strip("<>")\n    return " " if destino.lower().startswith(("http://", "https://", "//")) else match.group(1)\n\n\ndef _linhas_editoriais(texto: str) -> list[tuple[int, str]]:
    """Retorna linhas editoriais, preservando a numeração original."""
    linhas_editoriais: list[tuple[int, str]] = []
    cerca_ativa: str | None = None
    nivel_referencias: int | None = None

    for numero, original in enumerate((texto or "").splitlines(), start=1):
        linha = original
        marcador = _RE_FENCE.match(linha)

        if cerca_ativa:
            if marcador and marcador.group(1)[0] == cerca_ativa[0] and len(marcador.group(1)) >= len(cerca_ativa):
                cerca_ativa = None
            continue
        if marcador:
            cerca_ativa = marcador.group(1)
            continue

        heading = _RE_HEADING.match(linha)
        if nivel_referencias is not None:
            if heading and len(heading.group(1)) <= nivel_referencias:
                nivel_referencias = None
            else:
                continue

        if heading and _normalizar_rotulo_secao(heading.group(2)) in _SECOES_REFERENCIAS:
            nivel_referencias = len(heading.group(1))
            continue

        # Citações em bloco e definições de referências Markdown não são prosa autoral.
        if re.match(r"^\s{0,3}>", linha) or _RE_MD_REFERENCE.match(linha):
            continue

        # O rótulo de um link externo pode ser o título original de uma fonte.
        linha = _RE_MD_LINK.sub(_preservar_rotulo_link, linha)
        linha = _RE_INLINE_CODE.sub(" ", linha)
        linha = _RE_URL.sub(" ", linha)
        linha = _RE_HTML_TAG.sub(" ", linha)
        linhas_editoriais.append((numero, linha))

    return linhas_editoriais


def _texto_natural(texto: str) -> str:
    """Compatibilidade: texto editorial sem código, links ou referências."""
    return "\n".join(linha for _, linha in _linhas_editoriais(texto))


def trechos_suspeitos_de_ingles(texto: str) -> list[str]:
    """Retorna linhas editoriais com sinais lexicais fortes de inglês."""
    suspeitos = []
    for numero, linha in _linhas_editoriais(texto):
        tokens = [
            unicodedata.normalize("NFKD", token).encode("ascii", "ignore")
            .decode("ascii").lower()
            for token in _RE_TOKEN.findall(linha)
        ]
        if len(tokens) < 4:
            continue
        marcadores = sum(token in _MARCADORES_INGLES for token in tokens)
        proporcao = marcadores / len(tokens)
        if marcadores >= 2 and (proporcao >= 0.18 or marcadores >= 3):
            suspeitos.append(f"linha {numero}: {linha.strip()}")
    return suspeitos


def validar_texto_pt_br(texto: str, campo: str = "conteúdo") -> None:
    """Interrompe a publicação e registra os trechos editoriais suspeitos."""
    suspeitos = trechos_suspeitos_de_ingles(texto)
    if suspeitos:
        amostra = " | ".join(suspeitos[:3])
        print(
            f"[Idioma] REPROVADO | campo={campo} | trechos={amostra}",
            flush=True,
        )
        raise ValueError(
            f"{campo} contém trecho(s) possivelmente em inglês: {amostra}. "
            "Revise ou traduza para português do Brasil antes de publicar."
        )
