"""Adaptação editorial determinística das atualizações do Radar por rede."""
from __future__ import annotations

import re
from typing import Any


def _texto(update: dict[str, Any]) -> str:
    return " ".join(
        str(update.get(campo) or "").strip()
        for campo in ("title", "resumo", "descricao")
        if str(update.get(campo) or "").strip()
    )


def _hashtags(update: dict[str, Any]) -> str:
    palavras = re.findall(r"[A-Za-zÀ-ÿ0-9]+", str(update.get("topic") or ""))
    tags = ["#RadarTech", "#Tecnologia"]
    for palavra in palavras[:3]:
        tag = "#" + palavra
        if tag.lower() not in {item.lower() for item in tags}:
            tags.append(tag)
    return " ".join(tags)


def adaptar_atualizacao(update: dict[str, Any], plataforma: str) -> dict[str, Any]:
    """Cria o texto de cada canal sem alterar a atualização factual original."""
    titulo = str(update.get("title") or "").strip()
    resumo = str(update.get("resumo") or "").strip()
    classificacao = str(update.get("classificacao") or "").strip()
    url = str(update.get("url") or "").strip()
    if not titulo or not resumo:
        raise ValueError("Atualização do Radar sem título ou resumo")
    if plataforma == "linkedin":
        texto = f"{titulo}\n\n{resumo}"
        if classificacao:
            texto += f"\n\nClassificação: {classificacao}."
        if url:
            texto += f"\n\nLeia a análise: {url}"
        return {"texto": texto[:3000], "url": url}
    if plataforma == "facebook":
        texto = f"{titulo}\n\n{resumo}"
        if classificacao:
            texto += f"\n\nO Radar classificou este sinal como {classificacao}."
        return {"texto": texto[:63206], "url": url}
    if plataforma == "instagram":
        texto = f"{titulo}\n\n{resumo}\n\n{_hashtags(update)}"
        return {"texto": texto[:2200], "url": url}
    raise ValueError(f"Plataforma não suportada: {plataforma}")
