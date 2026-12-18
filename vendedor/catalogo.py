"""Carregamento do catalogo fechado e construcao segura das URLs de CTA."""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from urllib.parse import parse_qsl, quote, urlencode, urlparse, urlunparse

from .modelos import Destino, OfertaCatalogo

LOGGER = logging.getLogger(__name__)

CATALOGO_PADRAO = Path(__file__).resolve().parent / "ofertas_digitaltech.json"
MAX_MSG_WHATSAPP = 300


def carregar_catalogo(caminho: Path | str | None = None) -> list[OfertaCatalogo]:
    """Le o JSON e devolve so ofertas ativas e seguras.

    Afiliado sem URL https e descartado: nunca publicamos link quebrado
    ou inseguro.
    """
    arquivo = Path(caminho) if caminho else CATALOGO_PADRAO
    dados = json.loads(arquivo.read_text(encoding="utf-8"))

    ativas: list[OfertaCatalogo] = []
    for item in dados:
        oferta = OfertaCatalogo.model_validate(item)
        if not oferta.ativo:
            continue
        if oferta.tipo == "afiliado" and not oferta.url_afiliado.startswith("https://"):
            LOGGER.warning("Afiliado '%s' ignorado: URL https ausente.", oferta.id)
            continue
        ativas.append(oferta)
    return ativas


def _site_base() -> str:
    return os.getenv("SITE_BASE_URL", "https://digitaltech.digital").rstrip("/")


def _numero_whatsapp() -> str:
    """Retorna so digitos (DDI+DDD+numero) ou '' se ausente/invalido."""
    numero = re.sub(r"\D", "", os.getenv("WHATSAPP_DIGITALTECH", ""))
    return numero if 10 <= len(numero) <= 15 else ""


def _url_whatsapp(mensagem: str) -> str:
    numero = _numero_whatsapp()
    if not numero:
        return ""
    return f"https://wa.me/{numero}?text={quote(mensagem, safe='')}"


def _url_formulario(url_base: str, slug: str) -> str:
    if url_base.startswith("/"):
        url_base = f"{_site_base()}{url_base}"
    partes = urlparse(url_base)
    query = dict(parse_qsl(partes.query, keep_blank_values=True))
    query["origem"] = "blog_cta"
    if slug:
        query["artigo"] = slug
    return urlunparse(partes._replace(query=urlencode(query)))


def _mensagem_segura(mensagem_llm: str, oferta: OfertaCatalogo, titulo: str) -> str:
    """Usa a mensagem da IA so se for 'limpa'; senao, cai no texto do catalogo."""
    msg = re.sub(r"[\x00-\x1f]+", " ", mensagem_llm).strip()
    if msg and "http" not in msg.lower():
        return msg[:MAX_MSG_WHATSAPP]

    padrao = oferta.mensagem_whatsapp_padrao.replace("{titulo}", titulo.strip())
    if padrao.strip():
        return padrao[:MAX_MSG_WHATSAPP]
    return f'Ola! Estava lendo "{titulo.strip()}" no DigitalTech e gostaria de um orcamento.'[
        :MAX_MSG_WHATSAPP
    ]


def construir_cta(
    oferta: OfertaCatalogo,
    destino_desejado: Destino,
    titulo: str,
    slug: str,
    mensagem_llm: str = "",
) -> tuple[str, Destino]:
    """Devolve (url, destino_real). A URL SEMPRE vem do catalogo/ambiente,
    nunca do texto livre da IA."""
    if oferta.tipo == "afiliado":
        return oferta.url_afiliado, "link_afiliado"

    quer_whatsapp = destino_desejado == "whatsapp" or not oferta.url_formulario
    if quer_whatsapp:
        url = _url_whatsapp(_mensagem_segura(mensagem_llm, oferta, titulo))
        if url:
            return url, "whatsapp"

    if oferta.url_formulario:
        return _url_formulario(oferta.url_formulario, slug), "formulario_orcamento"

    return "", "nenhum"
