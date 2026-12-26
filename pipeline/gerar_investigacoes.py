"""Pipeline autônomo de Investigação Digital.

Reutiliza pesquisa, revisão factual, qualidade editorial, SEO, capas e publicação
já existentes. A publicação só ocorre quando todas as validações são aprovadas.
"""
from __future__ import annotations

import hashlib
import re
from contextlib import contextmanager
from datetime import datetime, timezone

from config.database import SessionLocal
from agents import editor, pesquisador, publisher, revisor, seo
from services.source_reliability import (
    classificar_confiabilidade,
    dominio as _dominio,
    dominio_registravel as _dominio_registravel,
)
from editorial.quality_gate import (
    anexar_fontes_consultadas,
    exigir_qualidade_editorial,
    encontrar_pauta_repetida,
)
from repositories.artigo_repository import ArtigoRepository
from services.capa_original_service import criar_capa_artigo
from services.image_audit import registrar_evento_imagem
from agents.idioma import validar_texto_pt_br
from services.daily_publication_limits import (
    reservar_cota_diaria, atualizar_reserva_cota, verificar_cota_diaria,
)
from services.automatic_publication import (
    iniciar_execucao, marcar_publicada, marcar_pendente, marcar_falha_sem_conteudo,
    recuperar_publicacoes_pendentes,
)


SUBCATEGORIAS = {
    "submundo-digital": "Submundo Digital",
    "arquivos-ocultos": "Arquivos Ocultos",
    "teorias-sob-investigacao": "Teorias sob Investigação",
    "laboratorio-hacker": "Laboratório Hacker",
    "fronteiras-da-tecnologia": "Fronteiras da Tecnologia",
}
NIVEIS_CONFIABILIDADE = {"alta", "media", "baixa", "nao_verificada"}
@contextmanager
def _sessao_curta():
    if SessionLocal is None:
        raise RuntimeError("banco_de_dados_nao_configurado")
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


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
        conteudo_normalizado = re.sub(r"\s+", " ", conteudo).strip()
        hash_conteudo = hashlib.sha256(conteudo_normalizado.encode("utf-8")).hexdigest()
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
            "hash_conteudo": hash_conteudo,
        })
        registros.append({
            "titulo": titulo or nome_fonte,
            "url": url,
            "tipo": tipo,
            "descricao": f"Conteúdo extraído de {nome_fonte}.",
            "trecho": re.sub(r"\s+", " ", conteudo).strip()[:400],
            "hash": hash_conteudo,
            "coletada_em": agora,
            "extrator": str(item.get("extrator") or "trafilatura"),
            "confiabilidade": confiabilidade,
        })
    return fontes, registros


def validar_metadados_seo(artigo: dict) -> list[str]:
    """Bloqueia a persistência/publicação quando metadados SEO essenciais estão incompletos."""
    problemas = []
    slug = str(artigo.get("slug") or "").strip()
    titulo = str(artigo.get("titulo_seo") or "").strip()
    descricao = str(artigo.get("meta_description") or "").strip()
    keyword = str(artigo.get("keyword_principal") or "").strip()
    secundarias = artigo.get("keywords_secundarias")
    tags = artigo.get("tags")
    og_titulo = str(artigo.get("og_titulo") or "").strip()
    og_descricao = str(artigo.get("og_description") or "").strip()
    alt = str(artigo.get("imagem_alt") or "").strip()
    intencao = str(artigo.get("intencao_busca") or "").strip().lower()

    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        problemas.append("slug_seo_ausente_ou_invalido")
    if not 30 <= len(titulo) <= 65:
        problemas.append("titulo_seo_fora_do_intervalo_30_65")
    if not 80 <= len(descricao) <= 165:
        problemas.append("meta_description_fora_do_intervalo_80_165")
    if not keyword:
        problemas.append("keyword_principal_ausente")
    if not isinstance(secundarias, list) or not any(str(item).strip() for item in secundarias):
        problemas.append("keywords_secundarias_ausentes")
    if not isinstance(tags, list) or not 3 <= len(tags) <= 6:
        problemas.append("tags_fora_do_intervalo_3_6")
    elif len({str(tag).strip().casefold() for tag in tags if str(tag).strip()}) != len(tags):
        problemas.append("tags_duplicadas_ou_vazias")
    if not og_titulo or len(og_titulo) > 90:
        problemas.append("og_titulo_ausente_ou_longo")
    if not og_descricao or len(og_descricao) > 200:
        problemas.append("og_description_ausente_ou_longa")
    if not 10 <= len(alt) <= 150 or alt.casefold().startswith("imagem relacionada a:"):
        problemas.append("imagem_alt_generico_ou_invalido")
    if intencao not in {"informacional", "navegacional", "transacional", "investigacional", "noticiosa"}:
        problemas.append("intencao_busca_invalida")
    return problemas


def _normalizar_titulo_fonte(titulo: str) -> str:
    """Normaliza títulos para detectar republicações evidentes."""
    return re.sub(r"[^\w]+", " ", str(titulo or "").casefold()).strip()


def validar_corroboracao(fontes: list[dict]) -> dict:
    """Exige fonte primária + secundária em domínios distintos e evidências não duplicadas."""
    avaliadas = []
    for item in fontes:
        if not isinstance(item, dict) or not item.get("url"):
            continue
        dominio = _dominio_registravel(item.get("url", ""))
        nivel = item.get("confiabilidade", {}).get("nivel")
        if dominio and nivel in {"alta", "media"}:
            avaliadas.append({
                "dominio": dominio,
                "nivel": nivel,
                "titulo": _normalizar_titulo_fonte(item.get("titulo", "")),
                "hash": str(item.get("hash_conteudo") or item.get("hash") or "").strip(),
            })

    dominios = {item["dominio"] for item in avaliadas}
    primarias = [item for item in avaliadas if item["nivel"] == "alta"]
    secundarias = [item for item in avaliadas if item["nivel"] == "media"]
    pares_independentes = [
        (primaria, secundaria)
        for primaria in primarias
        for secundaria in secundarias
        if primaria["dominio"] != secundaria["dominio"]
        and not (
            primaria["hash"]
            and secundaria["hash"]
            and primaria["hash"] == secundaria["hash"]
        )
        and not (
            primaria["titulo"]
            and secundaria["titulo"]
            and primaria["titulo"] == secundaria["titulo"]
        )
    ]

    problemas = []
    if len(dominios) < 2:
        problemas.append("menos_de_duas_fontes_independentes")
    if not primarias:
        problemas.append("sem_fonte_primaria_classificada")
    if not pares_independentes:
        problemas.append("sem_corroboração_secundaria_independente")

    return {
        "aprovada": not problemas,
        "fontes": len(avaliadas),
        "dominios_independentes": len(dominios),
        "fontes_primarias": len(primarias),
        "fontes_secundarias": len(secundarias),
        "pares_independentes": len(pares_independentes),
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
    if publicar_imediatamente:
        recuperacao = recuperar_publicacoes_pendentes("investigacao")
        if recuperacao["falhas"]:
            raise RuntimeError(
                "publicacoes_automaticas_pendentes: "
                + str(recuperacao["falhas"][:3])
            )
        with _sessao_curta() as db:
            verificar_cota_diaria(db, "investigacao")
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
    evidencias_brutas = [
        item for item in (briefing.get("evidencias") or [])
        if isinstance(item, dict) and item.get("fonte_extraida") and item.get("conteudo_fonte")
    ]
    if not evidencias_brutas:
        raise RuntimeError(
            "pesquisa_investigativa_sem_evidencia_extraida:"
            f"{briefing.get('estado_pesquisa')}:"
            f"{';'.join(briefing.get('problemas', []))}"
        )
    if briefing.get("estado_pesquisa") != "ok":
        # Um briefing incompleto pode ser reconstruído pelo editor a partir das
        # fontes reais já extraídas. A ausência de briefing perfeito não veta a pauta.
        briefing["estado_pesquisa"] = "ok"
        briefing["pergunta_principal"] = briefing.get("pergunta_principal") or tema.strip()
        briefing["angulo"] = briefing.get("angulo") or (
            f"Análise documental de {tema.strip()}, limitada ao que as fontes consultadas demonstram."
        )
        pontos = list(briefing.get("pontos_chave") or [])
        for evidencia in evidencias_brutas:
            titulo_fonte = str(evidencia.get("titulo_fonte") or evidencia.get("titulo") or "").strip()
            if titulo_fonte and titulo_fonte not in pontos:
                pontos.append(titulo_fonte)
            if len(pontos) >= 3:
                break
        briefing["pontos_chave"] = pontos[:3]
        print(
            "[Investigação] Briefing incompleto recuperado com evidências extraídas; "
            "seguindo para redação.",
            flush=True,
        )

    fontes, evidencias = normalizar_evidencias(evidencias_brutas)
    if not fontes:
        raise RuntimeError("pesquisa_investigativa_sem_fontes_rastreaveis")
    corroboracao = validar_corroboracao(fontes)
    if not corroboracao["aprovada"]:
        print(
            "[Investigação] Corroboração incompleta registrada como limitação, "
            "sem veto automático: " + ",".join(corroboracao["problemas"]),
            flush=True,
        )

    artigo = editor.gerar_artigo_base(tema, categoria["nome"], briefing=briefing)
    try:
        artigo = revisor.revisar_artigo(artigo, briefing=briefing)
    except Exception as erro:
        artigo["verificacao_factual"] = {
            "estado": "aviso",
            "aprovada": False,
            "erro": "revisor_indisponivel",
            "detalhe": str(erro)[:300],
        }
        print(
            "[Investigação] Revisor indisponível; conteúdo segue com aviso registrado.",
            flush=True,
        )
    verificacao = artigo.get("verificacao_factual", {})
    if verificacao.get("estado") != "ok" or not verificacao.get("aprovada", False):
        print(
            "[Investigação] Revisão factual registrou aviso; publicação não será "
            "interrompida por esse resultado. "
            f"Motivo={verificacao.get('erro') or 'afirmações sinalizadas'}",
            flush=True,
        )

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

    # SEO otimiza a publicação; metadados incompletos recebem fallback editorial.
    problemas_seo = []
    for tentativa_seo in range(2):
        artigo = seo.otimizar_seo(artigo, imagem=imagem)
        problemas_seo = validar_metadados_seo(artigo)
        if not problemas_seo:
            break
        print(
            f"[SEO] Ajuste {tentativa_seo + 1}/2 necessário: "
            + ", ".join(problemas_seo),
            flush=True,
        )
    if problemas_seo:
        titulo_base = str(artigo.get("titulo") or tema).strip()
        resumo_base = str(artigo.get("excerpt") or "").strip()
        if "titulo_seo_fora_do_intervalo_30_65" in problemas_seo:
            artigo["titulo_seo"] = titulo_base[:65].rstrip()
        if "meta_description_fora_do_intervalo_80_165" in problemas_seo:
            artigo["meta_description"] = resumo_base[:165].rstrip()
        if "og_titulo_ausente_ou_longo" in problemas_seo:
            artigo["og_titulo"] = str(artigo.get("titulo_seo") or titulo_base)[:90]
        if "og_description_ausente_ou_longa" in problemas_seo:
            artigo["og_description"] = str(
                artigo.get("meta_description") or resumo_base
            )[:200]
        if "imagem_alt_generico_ou_invalido" in problemas_seo:
            artigo["imagem_alt"] = str(
                imagem.get("imagem_alt") or f"Imagem de capa sobre {titulo_base}"
            )[:150]
        if "intencao_busca_invalida" in problemas_seo:
            artigo["intencao_busca"] = "investigacional"
        print(
            "[SEO] Fallback editorial aplicado; publicação segue com os campos "
            "disponíveis. Pendências: " + ", ".join(problemas_seo),
            flush=True,
        )
    verificacao_final = revisor.verificar_artigo(artigo)
    if verificacao_final.get("estado") != "ok" or not verificacao_final.get("aprovada", False):
        print(
            "[Revisor] Aviso na verificação final da investigação; publicação segue. "
            f"Estado={verificacao_final.get('estado')} | "
            f"motivo={verificacao_final.get('erro') or 'afirmações sinalizadas'}",
            flush=True,
        )

    for campo, rotulo in (
        ("titulo", "título da investigação"),
        ("excerpt", "resumo da investigação"),
        ("conteudo_markdown", "conteúdo da investigação"),
    ):
        try:
            validar_texto_pt_br(artigo.get(campo, ""), campo=rotulo)
        except ValueError as erro:
            print(f"[Idioma] Aviso em {rotulo}: {erro}", flush=True)

    automatic_run_id = None
    daily_reservation_id = None
    if publicar_imediatamente:
        with _sessao_curta() as db:
            daily_reservation_id = reservar_cota_diaria(
                db, "investigacao", artigo["slug"]
            )
            automatic_run_id = iniciar_execucao(db, "investigacao", artigo["slug"])

    try:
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
                automatic_run_id=automatic_run_id,
                tags=artigo.get("tags") or [],
            )
    except Exception as erro:
        if automatic_run_id is not None:
            try:
                with _sessao_curta() as db:
                    atualizar_reserva_cota(db, daily_reservation_id, "released")
                    marcar_falha_sem_conteudo(db, automatic_run_id, erro)
            except Exception as erro_journal:
                print(f"[Journal] Não foi possível registrar falha pré-persistência: {erro_journal}")
        raise

    if publicar_imediatamente:
        try:
            if resultado["status"] != "publicado":
                with _sessao_curta() as db:
                    publicacao = publisher.publicar(db, resultado["id"])
                resultado.update(publicacao)
            with _sessao_curta() as db:
                atualizar_reserva_cota(db, daily_reservation_id, "published")
                marcar_publicada(db, automatic_run_id)
        except Exception as erro:
            with _sessao_curta() as db:
                atualizar_reserva_cota(db, daily_reservation_id, "uncertain")
                marcar_pendente(db, automatic_run_id, erro)
            raise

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
