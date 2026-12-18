"""Plano B deterministico: escolhe a oferta por pontuacao de palavras-chave.

Roda sem IA, sem internet e sem custo. Garante que a publicacao diaria
nunca trave se o Ollama estiver offline ou lento.
"""

from __future__ import annotations

import re
import unicodedata

from .modelos import OfertaCatalogo

PESO_TITULO = 3
PESO_CORPO = 1
SCORE_MINIMO = 2
OFERTA_GENERICA = "servico_geral_dev"


def normalizar(texto: str) -> str:
    """Remove HTML, acentos e caixa alta para comparar palavras."""
    sem_html = re.sub(r"<[^>]+>", " ", texto)
    sem_espacos = re.sub(r"\s+", " ", sem_html).strip()
    decomposto = unicodedata.normalize("NFKD", sem_espacos)
    return decomposto.encode("ascii", "ignore").decode("ascii").lower()


def _pontuar(oferta: OfertaCatalogo, titulo: str, corpo: str) -> tuple[int, list[str]]:
    score = 0
    achadas: list[str] = []
    for kw in oferta.keywords:
        kw_norm = normalizar(kw)
        if not kw_norm:
            continue
        # (?<!\w)...(?!\w): palavra inteira ("sql" nao casa dentro de "mysql")
        padrao = rf"(?<!\w){re.escape(kw_norm)}(?!\w)"
        if re.search(padrao, titulo):
            score += PESO_TITULO
            achadas.append(kw)
        elif re.search(padrao, corpo):
            score += PESO_CORPO
            achadas.append(kw)
    return score, achadas


def escolher_por_palavras(
    titulo: str, conteudo: str, ofertas: list[OfertaCatalogo]
) -> tuple[OfertaCatalogo | None, str]:
    """Retorna (oferta ou None, justificativa)."""
    titulo_n, corpo_n = normalizar(titulo), normalizar(conteudo)

    ranking: list[tuple[int, int, OfertaCatalogo, list[str]]] = []
    for oferta in ofertas:
        score, achadas = _pontuar(oferta, titulo_n, corpo_n)
        # Desempate: oferta especifica ganha da generica
        especifica = 0 if oferta.id == OFERTA_GENERICA else 1
        ranking.append((score, especifica, oferta, achadas))

    if not ranking:
        return None, "Catalogo vazio."

    score, _, melhor, achadas = max(ranking, key=lambda r: (r[0], r[1]))
    if score < SCORE_MINIMO:
        return None, f"Nenhuma oferta atingiu o score minimo (max={score})."
    return melhor, f"Fallback por keywords (score={score}; termos={', '.join(achadas[:4])})."
