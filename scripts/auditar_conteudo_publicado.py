"""Auditoria somente de leitura dos conteúdos já publicados no DigitalTech."""
from __future__ import annotations

import json
import os
import re
import unicodedata
from datetime import datetime, timezone

from sqlalchemy import create_engine, text

from editorial.quality_gate import avaliar_qualidade_editorial


def _palavras(texto: str) -> int:
    return len(re.findall(r"\b[\wÀ-ÿ'-]+\b", texto or ""))


def _paragrafos(texto: str) -> list[str]:
    resultado = []
    for bloco in re.split(r"\n\s*\n", texto or ""):
        bloco = re.sub(r"(?m)^\s*#{1,6}\s+.*$", "", bloco).strip()
        if _palavras(bloco) >= 18:
            resultado.append(bloco)
    return resultado


def _links(texto: str) -> list[str]:
    return list(dict.fromkeys(re.findall(r"\[[^\]]+\]\((https?://[^)\s]+)\)", texto or "")))


def auditar_texto(tipo: str, registro: dict) -> dict:
    titulo = str(registro.get("titulo") or "")
    resumo = str(registro.get("resumo") or "")
    corpo = str(registro.get("conteudo_md") or registro.get("descricao") or "")
    problemas = []
    palavras = _palavras(corpo)
    paragrafos = _paragrafos(corpo)
    secoes = len(re.findall(r"(?m)^##\s+\S", corpo))
    secao_fontes = re.search(
        r"(?ims)^##[[:space:]]+fontes consultadas[[:space:]]*\n(.*?)(?=^##[[:space:]]|\Z)",
        corpo,
    )
    links = _links(secao_fontes.group(1)) if secao_fontes else []

    if len(titulo.strip()) < 12:
        problemas.append("titulo_sem_especificidade")
    if len(resumo.strip()) < 35:
        problemas.append("resumo_insuficiente")

    if tipo == "artigo":
        if palavras < 350:
            problemas.append("artigo_superficial_menos_de_350_palavras")
        if secoes < 2:
            problemas.append("artigo_sem_desenvolvimento_em_secoes")
        if len(paragrafos) < 4:
            problemas.append("artigo_com_poucos_paragrafos_desenvolvidos")
        praticos = [
            r"\b(exemplo|na prática|caso de uso|cenário)\b",
            r"\b(passos?|etapas?|tutorial|configurar|implementar)\b",
            r"\b(comparação|comparar|diferença|vantagens|desvantagens)\b",
            r"\b(aplicação|aplicações|quando usar|como usar|uso real)\b",
            r"\b(limitações|riscos|cuidados|restrições)\b",
        ]
        if sum(bool(re.search(p, corpo, re.I)) for p in praticos) < 2:
            problemas.append("artigo_sem_contribuicao_pratica_identificavel")
        if not links:
            problemas.append("artigo_sem_fontes_consultadas_no_conteudo")
    elif tipo == "noticia":
        if palavras < 80:
            problemas.append("noticia_sem_contexto_minimo")
        if len(paragrafos) < 2:
            problemas.append("noticia_sem_contextualizacao")
        if not re.search(r"\b(impacto|afeta|importa|contexto|consequência|consequencias)\b", corpo, re.I):
            problemas.append("noticia_sem_contexto_ou_impacto")
        if not links and not registro.get("url_fonte"):
            problemas.append("noticia_sem_fonte_registrada")
    elif tipo == "radar":
        evidencias = registro.get("evidencias") or []
        qualidade = avaliar_qualidade_editorial(
            "radar", titulo, resumo, corpo, evidencias if isinstance(evidencias, list) else []
        )
        problemas.extend(qualidade["problemas"])

    imagem_url = registro.get("imagem_url")
    if imagem_url:
        if not registro.get("imagem_alt"):
            problemas.append("imagem_sem_alt")
        if not registro.get("imagem_fonte"):
            problemas.append("imagem_sem_origem_registrada")
        autor = str(registro.get("imagem_autor") or "").strip().casefold()
        if autor in {"", "fonte original", "desconhecido", "autor não informado"}:
            problemas.append("imagem_sem_autor_ou_atribuicao")
        if not registro.get("imagem_link"):
            problemas.append("imagem_sem_link_de_credito")
        fonte = str(registro.get("imagem_fonte") or "")
        if not re.search(r"licen[cç]a|license|creative commons|cc0|public domain", fonte, re.I):
            problemas.append("imagem_sem_licenca_registrada")
        alt = str(registro.get("imagem_alt") or "").strip().casefold()
        if alt in {"imagem", "imagem de tecnologia", "imagem da notícia original", "photo", "image"}:
            problemas.append("imagem_alt_generico")

    return {
        "tipo": tipo,
        "id": registro.get("id"),
        "titulo": titulo[:180],
        "palavras": palavras,
        "secoes": secoes,
        "paragrafos_desenvolvidos": len(paragrafos),
        "links_de_fontes": len(links),
        "imagem": bool(imagem_url),
        "imagem_url": imagem_url,
        "problemas": list(dict.fromkeys(problemas)),
    }


def marcar_duplicidades(registros: list[dict]) -> dict:
    """Identifica títulos duplicados por tipo e imagens reutilizadas entre conteúdos."""
    titulos: dict[tuple[str, str], list[dict]] = {}
    imagens: dict[str, list[dict]] = {}
    for item in registros:
        titulo = unicodedata.normalize("NFKD", str(item.get("titulo") or "").casefold())
        titulo = "".join(c for c in titulo if not unicodedata.combining(c))
        titulo = " ".join(titulo.split())
        if titulo:
            titulos.setdefault((item["tipo"], titulo), []).append(item)
        url = item.get("imagem_url")
        if url:
            imagens.setdefault(url, []).append(item)

    duplicados_titulo = []
    for (tipo, titulo), itens in titulos.items():
        if len(itens) < 2:
            continue
        ids = [item["id"] for item in itens]
        duplicados_titulo.append({"tipo": tipo, "titulo": itens[0]["titulo"], "ids": ids})
        for item in itens:
            item["problemas"].append("titulo_duplicado")

    imagens_reutilizadas = []
    for url, itens in imagens.items():
        if len(itens) < 2:
            continue
        ids = [{"tipo": item["tipo"], "id": item["id"]} for item in itens]
        imagens_reutilizadas.append({"url": url, "registros": ids})
        for item in itens:
            item["problemas"].append("imagem_reutilizada")

    return {
        "titulos_duplicados": duplicados_titulo,
        "imagens_reutilizadas": imagens_reutilizadas,
    }


def executar_auditoria(database_url: str) -> dict:
    engine = create_engine(database_url, pool_pre_ping=True, connect_args={"connect_timeout": 15})
    resultados = []
    try:
        with engine.connect() as conn:
            conn.execute(text("SET TRANSACTION READ ONLY"))
            for tipo, consulta in (
                ("artigo", """
                    SELECT id, titulo, resumo, conteudo_md, imagem_url,
                           imagem_alt, imagem_fonte, imagem_autor, imagem_link
                    FROM public.artigos WHERE status = 'publicado'
                    ORDER BY id
                """),
                ("noticia", """
                    SELECT id, titulo, resumo, conteudo_md, url_fonte, imagem_url,
                           imagem_alt, imagem_fonte, imagem_autor, imagem_link
                    FROM public.noticias WHERE status = 'publicado'
                    ORDER BY id
                """),
                ("radar", """
                    SELECT id, title AS titulo, resumo, descricao, evidencias,
                           status, NULL::text AS imagem_url,
                           NULL::text AS imagem_alt, NULL::text AS imagem_fonte,
                           NULL::text AS imagem_autor, NULL::text AS imagem_link
                    FROM public.radar_updates WHERE status = 'aprovado'
                    ORDER BY id
                """),
            ):
                for row in conn.execute(text(consulta)).mappings():
                    resultados.append(auditar_texto(tipo, dict(row)))
    finally:
        engine.dispose()

    duplicidades = marcar_duplicidades(resultados)
    com_problemas = [item for item in resultados if item["problemas"]]
    por_tipo = {}
    for tipo in ("artigo", "noticia", "radar"):
        itens = [item for item in resultados if item["tipo"] == tipo]
        por_tipo[tipo] = {
            "auditados": len(itens),
            "com_problemas": sum(bool(item["problemas"]) for item in itens),
        }
    return {
        "gerado_em": datetime.now(timezone.utc).isoformat(),
        "modo": "somente_leitura",
        "total_auditado": len(resultados),
        "total_com_problemas": len(com_problemas),
        "por_tipo": por_tipo,
        "duplicidades": duplicidades,
        "registros": resultados,
    }


if __name__ == "__main__":
    url = os.getenv("DATABASE_URL")
    if not url:
        raise SystemExit("DATABASE_URL não configurada.")
    relatorio = executar_auditoria(url)
    destino = os.getenv("AUDIT_OUTPUT", "auditoria-conteudo-publicado.json")
    with open(destino, "w", encoding="utf-8") as arquivo:
        json.dump(relatorio, arquivo, ensure_ascii=False, indent=2)
    print(json.dumps({
        "total_auditado": relatorio["total_auditado"],
        "total_com_problemas": relatorio["total_com_problemas"],
        "por_tipo": relatorio["por_tipo"],
        "arquivo": destino,
    }, ensure_ascii=False, indent=2))
