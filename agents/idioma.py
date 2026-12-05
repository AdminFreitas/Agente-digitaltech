"""Validação editorial de idioma para conteúdo público do DigitalTech.

A verificação ignora código, URLs e texto técnico inline. Termos como
commit, pre-commit, lint e Git Hooks não são tratados como inglês por si só.
"""
from __future__ import annotations

import re
import unicodedata


_MARCADORES_INGLES = {
    "about", "after", "again", "all", "also", "am", "an", "and",
    "any", "are", "as", "at", "be", "because", "before", "between",
    "both", "but", "by", "can", "could", "did", "do", "does", "each",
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

_RE_CODIGO_FENCED = re.compile(r"(?s)(?:\x60{3,}|~{3,}).*?(?:\x60{3,}|~{3,})")
_RE_CODIGO_INLINE = re.compile(r"\x60[^\x60]*\x60")
_RE_URL = re.compile(r"https?://\S+", re.IGNORECASE)
_RE_TOKEN = re.compile(r"[a-zA-ZÀ-ÿ]+(?:-[a-zA-ZÀ-ÿ]+)*")


def _texto_natural(texto: str) -> str:
    texto = _RE_CODIGO_FENCED.sub(" ", texto or "")
    texto = _RE_CODIGO_INLINE.sub(" ", texto)
    texto = _RE_URL.sub(" ", texto)
    texto = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", texto)
    texto = re.sub(r"<[^>]+>", " ", texto)
    return texto


def trechos_suspeitos_de_ingles(texto: str) -> list[str]:
    """Retorna linhas com sinais lexicais fortes de inglês."""
    suspeitos = []
    for linha in _texto_natural(texto).splitlines():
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
            suspeitos.append(linha.strip())
    return suspeitos


def validar_texto_pt_br(texto: str, campo: str = "conteúdo") -> None:
    """Interrompe a publicação se encontrar uma linha provavelmente em inglês."""
    suspeitos = trechos_suspeitos_de_ingles(texto)
    if suspeitos:
        amostra = " | ".join(suspeitos[:3])
        raise ValueError(
            f"{campo} contém trecho(s) possivelmente em inglês: {amostra}. "
            "Revise ou traduza para português do Brasil antes de publicar."
        )
