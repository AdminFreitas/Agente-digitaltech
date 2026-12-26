"""Links internos contextuais para artigos evergreen publicados."""
from __future__ import annotations
import re

def inserir_links_internos(markdown: str, catalogo: list[dict], slug_atual: str = '', limite: int = 3) -> dict:
    """Insere links relativos somente quando o título do destino aparece no texto."""
    texto = str(markdown or '')
    candidatos = []
    for item in catalogo or []:
        if not isinstance(item, dict):
            continue
        slug = str(item.get("slug") or "").strip()
        titulo = str(item.get("titulo") or "").strip()
        if not slug or not titulo or slug == slug_atual:
            continue
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
            continue
        if len(titulo.split()) < 2:
            continue
        candidatos.append((titulo, slug))
    candidatos.sort(key=lambda item: len(item[0]), reverse=True)
    blocos = re.split(r'(\n\s*\n)', texto)
    inseridos = []
    dentro_codigo = False
    for indice, bloco in enumerate(blocos):
        limpo = bloco.lstrip()
        if not bloco.strip() or limpo.startswith('#') or limpo.startswith('## Fontes consultadas'):
            continue
        # Um bloco separado por linhas em branco pode conter as duas cercas
        # (abertura e fechamento). Contar as cercas evita manter o estado ativo.
        cercas = [
            linha for linha in bloco.splitlines()
            if re.match(r"^\s*(?:`{3,}|~{3,})", linha)
        ]
        if cercas:
            if len(cercas) % 2:
                dentro_codigo = not dentro_codigo
            continue
        if dentro_codigo:
            continue
        # Não altera trechos de código inline nem links Markdown já existentes.
        protegidos = []
        def _proteger(match):
            protegidos.append(match.group(0))
            return f"\uE000{len(protegidos) - 1}\uE001"

        texto_seguro = re.sub(r"(?<!\x60)(\x60+)[^\x60]*?\1", _proteger, bloco)
        texto_seguro = re.sub(r"!?(?:\[[^\]]*\])\([^)]*\)", _proteger, texto_seguro)

        for titulo, slug in candidatos:
            if len(inseridos) >= max(0, int(limite)):
                break
            padrao = re.compile(r"(?<![A-Za-z0-9_])(" + re.escape(titulo) + r")(?![A-Za-z0-9_])", re.IGNORECASE)
            if not padrao.search(texto_seguro):
                continue
            novo, quantidade = padrao.subn(lambda m: f"[{m.group(1)}](/artigos/{slug})", texto_seguro, count=1)
            if quantidade:
                for posicao, trecho in enumerate(protegidos):
                    novo = novo.replace(f"\uE000{posicao}\uE001", trecho)
                blocos[indice] = novo
                inseridos.append({"titulo": titulo, "slug": slug, "url": f"/artigos/{slug}"})
                break
    return {"conteudo_markdown": "".join(blocos), "links_inseridos": inseridos, "quantidade": len(inseridos)}
