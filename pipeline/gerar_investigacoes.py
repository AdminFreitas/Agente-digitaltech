"""Pipeline autônomo de Investigação Digital.

Reutiliza pesquisa, revisão factual, qualidade editorial, SEO, capas e publicação
já existentes. A publicação só ocorre quando todas as validações são aprovadas.
"""
from __future__ import annotations

import hashlib
import re
import tldextract
from contextlib import contextmanager
from datetime import datetime, timezone
from urllib.parse import urlsplit

from config.database import SessionLocal
from agents import editor, pesquisador, publisher, revisor, seo
from editorial.quality_gate import (
    anexar_fontes_consultadas,
    exigir_qualidade_editorial,
    encontrar_pauta_repetida,
)
from repositories.artigo_repository import ArtigoRepository
from services.capa_original_service import criar_capa_artigo
from services.image_audit import registrar_evento_imagem
from agents.idioma import validar_texto_pt_br


SUBCATEGORIAS = {
    "submundo-digital": "Submundo Digital",
    "arquivos-ocultos": "Arquivos Ocultos",
    "teorias-sob-investigacao": "Teorias sob Investigação",
    "laboratorio-hacker": "Laboratório Hacker",
    "fronteiras-da-tecnologia": "Fronteiras da Tecnologia",
}
NIVEIS_CONFIABILIDADE = {"alta", "media", "baixa", "nao_verificada"}
_EXTRATOR_DOMINIO = tldextract.TLDExtract(suffix_list_urls=(), include_psl_private_domains=True)
DOMINIOS_PRIMARIOS = {
    "nist.gov", "cisa.gov", "cve.org", "mitre.org", "arxiv.org",
    "docs.python.org", "developer.mozilla.org", "github.com",
    "learn.microsoft.com", "docs.microsoft.com", "cloud.google.com",
    "aws.amazon.com", "developers.cloudflare.com",
}
DOMINIOS_SECUNDARIOS = {
    "reuters.com", "apnews.com", "bbc.com", "arstechnica.com",
    "theverge.com", "techcrunch.com", "wired.com", "nature.com",
    "science.org", "theregister.com",
}
DOMINIOS_BAIXA_CONFIABILIDADE = {
    "reddit.com", "medium.com", "substack.com", "x.com",
    "twitter.com", "facebook.com", "tiktok.com",
}


@contextmanager
def _sessao_curta():
    if SessionLocal is None:
        raise RuntimeError("banco_de_dados_nao_configurado")
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _dominio(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower().rstrip(".")
    return host[4:] if host.startswith("www.") else host


def _dominio_registravel(url: str) -> str:
    """Retorna o domínio registrável usando a Public Suffix List empacotada.

    A lista é local (sem download em tempo de execução); se o sufixo não for
    reconhecido, usa o host completo de forma conservadora.
    """
    host = _dominio(url)
    partes = _EXTRATOR_DOMINIO(host)
    if not partes.domain or not partes.suffix:
        return host
    return f"{partes.domain}.{partes.suffix}"


def classificar_confiabilidade(url: str) -> dict:
    """Classificação determinística por tipo de domínio; não equivale a prova factual."""
    host = _dominio(url)
    if not host:
        return {"nivel": "nao_verificada", "justificativa": "dominio_ausente"}
    if host.endswith((".gov", ".gov.br", ".edu", ".edu.br", ".int", ".mil")):
        return {"nivel": "alta", "justificativa": "dominio_institucional"}
    if host in DOMINIOS_PRIMARIOS or any(host.endswith("." + item) for item in DOMINIOS_PRIMARIOS):
        return {"nivel": "alta", "justificativa": "documentacao_ou_fonte_primaria_reconhecida"}
    if host in DOMINIOS_SECUNDARIOS or any(host.endswith("." + item) for item in DOMINIOS_SECUNDARIOS):
        return {"nivel": "media", "justificativa": "veiculo_ou_publicacao_secundaria_reconhecida"}
    if host in DOMINIOS_BAIXA_CONFIABILIDADE or any(host.endswith("." + item) for item in DOMINIOS_BAIXA_CONFIABILIDADE):
        return {"nivel": "baixa", "justificativa": "plataforma_de_conteudo_de_usuario"}
    return {"nivel": "nao_verificada", "justificativa": "dominio_sem_classificacao_confiavel"}


def normalizar_evidencias(evidencias: list[dict]) -> tuple[list[dict], list[dict]]:
    """Produz metadados rastreáveis sem persistir cópias integrais das páginas."""
    fontes, registros = [], []
    vistos = set()
    agora = datetime.now(timezone.utc).isoformat()
    for item in evidencias:
        if not isinstance(item, dict) or not item.get("fonte_extraida") or not item.get("conteudo_fonte"):
            continue
        url = str(item.get("url_canonica_fonte") or item.get("url") or "").strip()
        if not url.startswith("https://") or _dominio(url) == "" or url in vistos:
            continue
        vistos.add(url)
        confiabilidade = classificar_confiabilidade(url)
        titulo = str(item.get("titulo_fonte") or item.get("titulo") or "").strip()[:300]
        nome_fonte = str(item.get("site_fonte") or _dominio(url)).strip()[:160]
        conteudo = str(item.get("conteudo_fonte") or "")
        data_fonte = str(item.get("data_fonte") or "").strip()[:80] or None
        tipo = (
            "fonte_primaria" if confiabilidade["nivel"] == "alta"
            else "fonte_secundaria" if confiabilidade["nivel"] == "media"
            else "fonte_nao_classificada"
        )
        fontes.append({
            "titulo": titulo or nome_fonte,
            "url": url,
            "fonte": nome_fonte,
            "data": data_fonte,
            "tipo": tipo,
            "confiabilidade": confiabilidade,
        })
        registros.append({
            "titulo": titulo or nome_fonte,
            "url": url,
            "tipo": tipo,
            "descricao": f"Conteúdo extraído de {nome_fonte}.",
            "trecho": re.sub(r"\s+", " ", conteudo).strip()[:400],
            "hash": hashlib.sha256(conteudo.encode("utf-8")).hexdigest(),
            "coletada_em": agora,
            "extrator": str(item.get("extrator") or "trafilatura"),
            "confiabilidade": confiabilidade,
        })
    return fontes, registros


def validar_corroboracao(fontes: list[dict]) -> dict:
    """Exige fontes independentes e combinação de fonte primária + secundária."""
    dominios = {_dominio_registravel(item.get("url", "")) for item in fontes if item.get("url")}
    niveis = [item.get("confiabilidade", {}).get("nivel") for item in fontes]
    primarias = niveis.count("alta")
    secundarias = niveis.count("media")
    problemas = []
    if len(dominios) < 2:
        problemas.append("menos_de_duas_fontes_independentes")
    if primarias < 1:
        problemas.append("sem_fonte_primaria_classificada")
    if secundarias < 1:
        problemas.append("sem_corroboração_secundaria_independente")
    return {
        "aprovada": not problemas,
        "fontes": len(fontes),
        "dominios_independentes": len(dominios),
        "fontes_primarias": primarias,
        "fontes_secundarias": secundarias,
        "problemas": problemas,
    }


def inferir_subcategoria(tema: str) -> str | None:
    """Classificador conservador; temas ambíguos não recebem categoria por palpite."""
    texto = str(tema or "").lower()
    regras = {
        "submundo-digital": ("dark web", "darknet", "ransomware", "botnet", "malware", "mercado clandestino", "submundo digital"),
        "arquivos-ocultos": ("arquivo histórico", "documento oculto", "registro público", "documentos vazados", "arquivo digital", "acervo"),
        "teorias-sob-investigacao": ("teoria", "alegação", "hipótese", "conspiração", "rumor", "sob investigação"),
        "laboratorio-hacker": ("pentest", "teste de invasão", "osint", "vulnerabilidade", "segurança ofensiva", "laboratório hacker"),
        "fronteiras-da-tecnologia": ("computação quântica", "robótica", "biotecnologia", "tecnologia emergente", "inteligência artificial", "fronteiras da tecnologia"),
    }
    encontrados = [slug for slug, termos in regras.items() if any(termo in texto for termo in termos)]
    return encontrados[0] if len(encontrados) == 1 else None


def gerar_e_processar_investigacao(
    tema: str,
    subcategoria_slug: str | None = None,
    publicar_imediatamente: bool = False,
) -> dict:
    """Pesquisa, valida, persiste e opcionalmente publica uma investigação."""
    if not isinstance(tema, str) or len(tema.strip()) < 20:
        raise ValueError("tema_investigativo_insuficiente")
    slug_categoria = subcategoria_slug or inferir_subcategoria(tema)
    if slug_categoria not in SUBCATEGORIAS:
        raise ValueError("subcategoria_investigativa_ausente_ou_ambigua")

    with _sessao_curta() as db:
        repo = ArtigoRepository(db)
        categoria = repo.buscar_subcategoria_investigacao(slug_categoria)
        if not categoria:
            raise ValueError(f"subcategoria_investigativa_nao_cadastrada:{slug_categoria}")
        titulos = repo.listar_titulos_recentes(limite=150)
    pauta_repetida = encontrar_pauta_repetida(tema, titulos)
    if pauta_repetida:
        raise ValueError(f"pauta_investigativa_repetida:{pauta_repetida[:160]}")

    briefing = pesquisador.pesquisar_tema(tema, f"Investigação Digital — {categoria['nome']}")
    if briefing.get("estado_pesquisa") != "ok":
        raise RuntimeError(
            f"pesquisa_investigativa_insuficiente:{briefing.get('estado_pesquisa')}:"
            f"{';'.join(briefing.get('problemas', []))}"
        )

    fontes, evidencias = normalizar_evidencias(briefing.get("evidencias") or [])
    corroboracao = validar_corroboracao(fontes)
    if not corroboracao["aprovada"]:
        raise RuntimeError("corroboracao_investigativa_reprovada:" + ",".join(corroboracao["problemas"]))

    artigo = editor.gerar_artigo_base(tema, categoria["nome"], briefing=briefing)
    artigo = revisor.revisar_artigo(artigo, briefing=briefing)
    verificacao = artigo.get("verificacao_factual", {})
    if verificacao.get("estado") != "ok" or not verificacao.get("aprovada", False):
        raise RuntimeError(f"verificacao_factual_investigativa_reprovada:{verificacao.get('erro') or 'afirmacoes_sem_suporte'}")

    qualidade = exigir_qualidade_editorial(
        "artigo",
        artigo.get("titulo", ""),
        artigo.get("excerpt", ""),
        artigo.get("conteudo_markdown", ""),
        briefing.get("evidencias", []),
    )
    artigo["conteudo_markdown"] = anexar_fontes_consultadas(
        artigo.get("conteudo_markdown", ""), briefing.get("evidencias", [])
    )

    imagem = criar_capa_artigo(
        slug=artigo["slug"],
        titulo=artigo["titulo"],
        tema=tema,
        categoria="Investigação Digital",
    )
    if not imagem or not imagem.get("imagem_url") or not imagem.get("imagem_alt"):
        registrar_evento_imagem("capa_investigacao_bloqueada", artigo["slug"], "erro", {})
        raise RuntimeError("capa_investigativa_nao_validada")
    with _sessao_curta() as db:
        if ArtigoRepository(db).imagem_ja_utilizada(imagem["imagem_url"]):
            registrar_evento_imagem("capa_investigacao_duplicada", artigo["slug"], "erro", {"imagem_url": imagem["imagem_url"]})
            raise RuntimeError("capa_investigativa_duplicada")

    artigo = seo.otimizar_seo(artigo, imagem=imagem)
    verificacao_final = revisor.verificar_artigo(artigo)
    if verificacao_final.get("estado") != "ok" or not verificacao_final.get("aprovada", False):
        raise RuntimeError(f"verificacao_final_investigativa_reprovada:{verificacao_final.get('erro') or 'afirmacoes_sem_suporte'}")

    for campo, rotulo in (
        ("titulo", "título da investigação"),
        ("excerpt", "resumo da investigação"),
        ("conteudo_markdown", "conteúdo da investigação"),
    ):
        validar_texto_pt_br(artigo.get(campo, ""), campo=rotulo)

    with _sessao_curta() as db:
        resultado = ArtigoRepository(db).salvar_investigacao(
            slug=artigo["slug"],
            titulo=artigo["titulo"],
            categoria_id=categoria["id"],
            resumo=artigo["excerpt"],
            conteudo_markdown=artigo["conteudo_markdown"],
            subtitulo=artigo.get("subtitulo"),
            fontes=fontes,
            evidencias=evidencias,
            editoria_destaque=bool(artigo.get("editoria_destaque", False)),
            imagem_url=imagem["imagem_url"],
            imagem_alt=imagem["imagem_alt"],
            imagem_autor=imagem.get("imagem_autor"),
            imagem_link=imagem.get("imagem_link"),
            imagem_fonte=imagem.get("imagem_fonte"),
            imagem_query=imagem.get("imagem_query"),
            meta_title=artigo.get("titulo_seo"),
            meta_description=artigo.get("meta_description") or artigo.get("excerpt"),
        )

    if publicar_imediatamente and resultado["status"] != "publicado":
        with _sessao_curta() as db:
            publicacao = publisher.publicar(db, resultado["id"])
        resultado.update(publicacao)

    return {
        "id": resultado["id"],
        "slug": artigo["slug"],
        "titulo": artigo["titulo"],
        "categoria": categoria["nome"],
        "status": resultado.get("status", "rascunho"),
        "validacao_editorial": qualidade,
        "corroboracao": corroboracao,
        "publicacao": resultado if resultado.get("status") == "publicado" else None,
    }

def selecionar_subcategoria_rotativa(dia_semana: int) -> str:
    """Distribui as cinco editorias em rotação determinística de segunda a sexta."""
    if not isinstance(dia_semana, int):
        raise TypeError("dia_semana_deve_ser_inteiro")
    slugs = tuple(SUBCATEGORIAS)
    return slugs[dia_semana % len(slugs)]


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Gera e publica uma pauta de Investigação Digital com validação editorial."
    )
    parser.add_argument("--subcategoria", choices=tuple(SUBCATEGORIAS))
    parser.add_argument("--tema", help="Tema específico; se omitido, o pesquisador sugere uma pauta.")
    parser.add_argument(
        "--publicar",
        action="store_true",
        help="Publica somente após todas as validações factuais, editoriais e de imagem.",
    )
    args = parser.parse_args()

    subcategoria_slug = args.subcategoria or selecionar_subcategoria_rotativa(
        datetime.now(timezone.utc).weekday()
    )
    if args.tema:
        tema = args.tema.strip()
    else:
        with _sessao_curta() as db:
            temas_recentes = ArtigoRepository(db).listar_titulos_recentes(limite=150)
        tema = pesquisador.sugerir_tema(
            f"Investigação Digital — {SUBCATEGORIAS[subcategoria_slug]}",
            temas_recentes=temas_recentes,
        )

    resultado = gerar_e_processar_investigacao(
        tema=tema,
        subcategoria_slug=subcategoria_slug,
        publicar_imediatamente=args.publicar,
    )
    print(resultado, flush=True)
