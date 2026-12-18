"""Ponto de entrada do Agente Vendedor: selecionar_oferta()."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import URLError

from . import llm
from .catalogo import carregar_catalogo, construir_cta
from .modelos import OfertaArtigo, OfertaCatalogo, Origem
from .palavras_chave import escolher_por_palavras

LOGGER = logging.getLogger(__name__)

# Erros que acionam o plano B (Ollama off, timeout, JSON invalido, ID falso...)
ERROS_RECUPERAVEIS = (URLError, TimeoutError, OSError, ValueError, KeyError)


def _cortar(texto: str, limite: int) -> str:
    texto = texto.strip()
    if len(texto) <= limite:
        return texto
    return texto[: limite - 1].rstrip() + "…"


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sem_oferta(slug: str, motivo: str, origem: Origem = "nenhum") -> dict[str, Any]:
    return OfertaArtigo(
        oferta_id="nenhum", tipo="nenhum", categoria="sem_oferta",
        titulo_cta="", texto_cta="", texto_botao="", cta_url="",
        destino="nenhum", aviso_afiliado=False, origem_decisao=origem,
        slug_artigo=slug, justificativa=_cortar(motivo, 240), gerado_em=_agora(),
    ).model_dump(mode="json")


def _montar(
    oferta: OfertaCatalogo, titulo: str, slug: str, origem: Origem,
    justificativa: str, destino: str = "", titulo_cta: str = "",
    texto_cta: str = "", texto_botao: str = "", mensagem: str = "",
) -> dict[str, Any]:
    url, destino_real = construir_cta(
        oferta, destino or oferta.destino_padrao, titulo, slug, mensagem  # type: ignore[arg-type]
    )
    if not url:
        return _sem_oferta(slug, f"Oferta '{oferta.id}' sem destino valido (.env?).", origem)
    return OfertaArtigo(
        oferta_id=oferta.id, tipo=oferta.tipo, categoria=oferta.categoria,
        titulo_cta=_cortar(titulo_cta, 75) or oferta.titulo_padrao,
        texto_cta=_cortar(texto_cta, 160) or oferta.texto_padrao,
        texto_botao=_cortar(texto_botao, 35) or oferta.texto_botao_padrao,
        cta_url=url, destino=destino_real,
        aviso_afiliado=oferta.tipo == "afiliado",
        origem_decisao=origem, slug_artigo=slug,
        justificativa=_cortar(justificativa, 240), gerado_em=_agora(),
    ).model_dump(mode="json")


def selecionar_oferta(
    titulo: str,
    conteudo: str,
    slug: str = "",
    *,
    usar_llm: bool = True,
    caminho_catalogo: Path | str | None = None,
    ofertas: list[OfertaCatalogo] | None = None,
) -> dict[str, Any]:
    """Escolhe a oferta do artigo e devolve um dict pronto para a coluna JSONB.

    `ofertas` permite reutilizar o catalogo ja carregado (ex.: no backfill).
    """
    if ofertas is None:
        ofertas = carregar_catalogo(caminho_catalogo)
    if not ofertas:
        return _sem_oferta(slug, "Catalogo sem ofertas ativas.")

    mapa = {o.id: o for o in ofertas}

    if usar_llm:
        try:
            decisao = llm.chamar_ollama(titulo, conteudo, ofertas)
            if decisao.oferta_id == "nenhum":
                return _sem_oferta(
                    slug, decisao.justificativa or "Sem aderencia comercial.", "llm_ollama"
                )
            if decisao.oferta_id not in mapa:
                raise ValueError(f"ID fora do catalogo: {decisao.oferta_id!r}")
            return _montar(
                mapa[decisao.oferta_id], titulo, slug, "llm_ollama",
                decisao.justificativa or "Escolhido pelo modelo local.",
                destino=decisao.destino_preferido,
                titulo_cta=decisao.titulo_cta, texto_cta=decisao.texto_cta,
                texto_botao=decisao.texto_botao, mensagem=decisao.mensagem_whatsapp,
            )
        except ERROS_RECUPERAVEIS as erro:
            LOGGER.warning("Ollama falhou (%s). Usando fallback por keywords.", erro)

    oferta, motivo = escolher_por_palavras(titulo, conteudo, ofertas)
    if oferta is None:
        return _sem_oferta(slug, motivo, "fallback_keywords")
    return _montar(oferta, titulo, slug, "fallback_keywords", motivo)
