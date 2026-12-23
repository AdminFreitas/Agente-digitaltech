"""
pipeline/gerar_noticias.py — Orquestra o fluxo de NOTÍCIAS

pesquisador (RSS) → EditorChefe (dedup + score, sem LLM) → pesquisa de
fontes → editor → revisão factual/editorial → validação de qualidade →
registro de fontes → NoticiaRepository.

Reaproveitado tanto pela API (app.py, endpoint POST /noticias/gerar)
quanto por um script de linha de comando (bloco __main__ abaixo).

NÃO recebe `db` de fora. A função abre e fecha sessões CURTAS do banco
só nos momentos que realmente precisa dele (listar títulos existentes,
checar slug duplicado, salvar no final) — nunca durante o trabalho de
LLM (pesquisador → editor → revisor → seo pode levar vários minutos
nesta máquina) nem durante o download da matéria original para extrair
a imagem. Isso evita o erro "SSL connection has been closed
unexpectedly" que o Neon dispara em conexões ociosas por tempo demais.

Imagem: opcional. Não reutiliza fotografia de terceiros sem licença
verificável; a notícia é salva e publicada sem imagem quando necessário.
"""

import os
import re
from contextlib import contextmanager

from config.database import SessionLocal
from agents import pesquisador, editor, revisor, seo
from agents.editor_chefe import EditorChefe
from repositories.noticia_repository import NoticiaRepository
from services.github_service import publicar_noticia
from services.source_extractor import extrair_conteudo_fonte
from agents.idioma import validar_texto_pt_br
from editorial.discovery import carregar_topicos_last30days, priorizar_pauta_com_tendencias
from editorial.quality_gate import anexar_fontes_consultadas, exigir_qualidade_editorial


class SemNoticiaNova(ValueError):
    """Condição esperada: não há notícia nova para publicar nesta execução."""

TIMEOUT_DOWNLOAD_IMAGEM = 10  # segundos
USER_AGENT_DOWNLOAD = "Mozilla/5.0 (compatible; DigitalTechBot/1.0; +https://www.digitaltech.digital/)"

_REGEX_OG_IMAGE = re.compile(
    r'<meta[^>]+(?:property|name)=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
    re.IGNORECASE,
)
_REGEX_OG_IMAGE_INVERTIDO = re.compile(
    r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']og:image["\']',
    re.IGNORECASE,
)
_REGEX_OG_IMAGE_ALT = re.compile(
    r'<meta[^>]+(?:property|name)=["\']og:image:alt["\'][^>]+content=["\']([^"\']+)["\']',
    re.IGNORECASE,
)


@contextmanager
def _sessao_curta():
    """
    Abre uma sessão do banco só pelo tempo de UMA operação rápida, e
    fecha em seguida. Nunca fica aberta durante o trabalho lento do
    LLM — é exatamente isso que causava o SSL connection has been
    closed unexpectedly: a sessão ficava ociosa minutos demais entre
    duas operações de banco, com toda a geração/revisão/SEO no meio.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _sanitizar_detalhe_verificacao(detalhe: object, limite: int = 240) -> str:
    """Reduz detalhes externos a uma linha e mascara credenciais antes do log."""
    if detalhe is None:
        return "sem_detalhe"
    texto = str(detalhe)
    texto = re.sub(r"[\r\n\t\x00-\x1f]+", " ", texto)
    texto = re.sub(
        r"(?i)\b(bearer\s+)[A-Za-z0-9._~+/=-]+",
        r"\1[REDACTED]",
        texto,
    )
    texto = re.sub(
        r"(?i)\b(api[_-]?key|token|password|secret|authorization)(\s*[:=]\s*)[^\s,;]+",
        r"\1\2[REDACTED]",
        texto,
    )
    texto = re.sub(
        r"(https?://[^\s?#]+)\?[^\s#]*",
        r"\1?[REDACTED]",
        texto,
    )
    texto = re.sub(r"\s+", " ", texto).strip()
    if not texto:
        return "sem_detalhe"
    return texto[:limite] + ("…" if len(texto) > limite else "")


def _extrair_imagem_og(url_materia: str) -> dict | None:
    """Não reutiliza imagens editoriais de terceiros sem licença verificável.

    Notícias continuam publicáveis sem imagem. A URL da matéria original
    não constitui, por si só, autorização para republicar sua fotografia.
    """
    if url_materia:
        print("[Imagem] Imagem da fonte jornalística não reutilizada: licença não verificável.")
    return None


def gerar_e_processar_noticia(
    categoria: str = "Tecnologia",
    max_tentativas: int = 3,
    publicar_imediatamente: bool = False,
) -> dict:
    """
    Busca notícias recentes via RSS, usa o EditorChefe pra descartar
    duplicadas (entre os candidatos e contra o que já está salvo em
    `noticias`) e priorizar, e roda a cadeia completa para o item de
    maior prioridade que ainda não tenha sido publicado (checagem por
    slug, feita DEPOIS de gerar o texto — o slug final depende do
    título que o editor.py produz). Tenta até `max_tentativas` itens da
    pauta antes de desistir.

    Levanta ValueError se não houver nenhuma notícia nos feeds, se o
    EditorChefe descartar tudo por duplicidade, ou se todos os
    candidatos tentados já tiverem sido publicados antes.
    """
    candidatos_brutos = pesquisador.pesquisar_noticias()
    if not candidatos_brutos:
        raise SemNoticiaNova("Nenhuma notícia encontrada nos feeds RSS configurados")

    with _sessao_curta() as db:
        titulos_existentes = NoticiaRepository(db).listar_titulos_recentes(limite=100)

    editor_chefe = EditorChefe()
    pauta = editor_chefe.montar_pauta(candidatos_brutos, categoria, titulos_existentes=titulos_existentes)
    try:
        sinais_recentes = carregar_topicos_last30days(os.getenv('NOTICIAS_LAST30DAYS_JSON'))
        pauta = priorizar_pauta_com_tendencias(pauta, sinais_recentes)
        print(f"[Noticias] Last30Days: {len(sinais_recentes)} tópico(s) usados para priorização editorial.")
    except Exception as erro:
        print(f"[Noticias] Last30Days indisponível; mantendo ordenação RSS: {erro}")

    if not pauta:
        raise SemNoticiaNova("Todas as notícias encontradas já foram publicadas ou são duplicadas entre si")

    artigo = None
    item_escolhido = None

    for item in pauta[:max_tentativas]:
        rss_guid = getattr(item, "rss_guid", None)
        # Evita gerar novamente uma notícia cuja URL original já foi
        # processada, mesmo que o LLM produza outro título ou slug.
        with _sessao_curta() as db:
            repo = NoticiaRepository(db)
            noticia_da_fonte = repo.buscar_por_url_fonte(item.link)
            noticia_por_guid = repo.buscar_por_rss_guid(rss_guid) if rss_guid else None

        if noticia_da_fonte or noticia_por_guid:
            print(
                f"[Noticias] Item já processado (url/guid); ignorando '{item.link}'."
            )
            continue

        evidencia = extrair_conteudo_fonte(item.link)
        if not evidencia.get("fonte_extraida") or not evidencia.get("conteudo_fonte"):
            print(
                f"[Noticias] Extração insuficiente para '{item.link}': "
                f"{evidencia.get('erro_extracao', 'erro_desconhecido')}"
            )
            continue
        evidencia = {
            "url": item.link,
            "titulo": item.titulo,
            "resumo": item.resumo,
            "fonte": item.fonte,
            **evidencia,
        }
        evidencias = [evidencia]

        # Quando o EditorChefe agrupou cobertura independente da mesma história,
        # extrai essas URLs antes da redação para permitir confirmação cruzada.
        falhas_fontes_relacionadas = 0
        for url_relacionada in getattr(item, "links_relacionados", [])[:3]:
            url_relacionada = str(url_relacionada or "").strip()
            if not url_relacionada or url_relacionada == item.link:
                continue
            extra = extrair_conteudo_fonte(url_relacionada)
            if extra.get("fonte_extraida") and extra.get("conteudo_fonte"):
                evidencias.append({
                    "url": url_relacionada,
                    "titulo": item.titulo,
                    "resumo": item.resumo,
                    "fonte": "Fonte relacionada",
                    **extra,
                })
            else:
                falhas_fontes_relacionadas += 1
                print(
                    "[Noticias] Fonte relacionada sem extração suficiente: "
                    f"erro={extra.get('erro_extracao', 'desconhecida')}"
                )

        nomes_fontes = [
            str(e.get("site_fonte") or e.get("titulo_fonte") or e.get("fonte") or "fonte")
            .replace("\n", " ")[:80]
            for e in evidencias
        ]
        print(
            f"[Noticias] pauta selecionada | título={item.titulo[:140]} | "
            f"fonte_principal={str(item.fonte)[:80]} | "
            f"evidencias_extraidas={len(evidencias)} | "
            f"fontes_relacionadas_com_falha={falhas_fontes_relacionadas} | "
            f"fontes={'; '.join(nomes_fontes)}",
            flush=True,
        )

        # ↓ chamada lenta ao LLM — nenhuma sessão de banco aberta aqui
        candidato_artigo = editor.gerar_noticia_base(
            {
                "titulo": item.titulo,
                "resumo": item.resumo,
                "fonte": item.fonte,
                "link": item.link,
                "evidencias": evidencias,
            },
            categoria=categoria,
        )

        with _sessao_curta() as db:
            ja_existe = NoticiaRepository(db).buscar_por_slug(candidato_artigo["slug"])

        if ja_existe:
            print(f"[Pipeline] '{item.titulo}' já publicada (slug duplicado), tentando a próxima da pauta.")
            continue

        artigo = candidato_artigo
        item_escolhido = item
        break

    if artigo is None:
        raise SemNoticiaNova("Todos os itens tentados da pauta já foram publicados antes")

    # ↓ verificação inicial, revisão editorial e revalidação factual final — sem sessão de banco aberta
    artigo = revisor.revisar_artigo(artigo)
    verificacao = artigo.get("verificacao_factual", {})
    if verificacao.get("estado") != "ok":
        raise RuntimeError(
            f"Verificação factual indisponível: {verificacao.get('erro', 'erro_desconhecido')}; "
            f"detalhe={_sanitizar_detalhe_verificacao(verificacao.get('detalhe'))}"
        )
    if not verificacao.get("aprovada", False):
        raise RuntimeError("Notícia reprovada na verificação factual; armazenamento bloqueado")
    qualidade = exigir_qualidade_editorial(
        "noticia",
        artigo.get("titulo", ""),
        artigo.get("excerpt", ""),
        artigo.get("conteudo_markdown", ""),
        artigo.get("evidencias", []),
    )
    artigo["validacao_editorial"] = qualidade
    print(f"[Editorial] Notícia aprovada: {qualidade['palavras']} palavras, {qualidade['fontes']} fonte(s).")
    artigo["conteudo_markdown"] = anexar_fontes_consultadas(
        artigo.get("conteudo_markdown", ""),
        artigo.get("evidencias", []),
    )
    artigo = seo.otimizar_seo(artigo)

    # Revalida o conteúdo final, incluindo os metadados SEO que podem ser
    # priorizados pelo site ao persistir título e descrição.
    artigo_para_verificacao_final = dict(artigo)
    artigo_para_verificacao_final["titulo"] = "\n".join(
        valor for valor in (
            artigo.get("titulo", ""),
            artigo.get("titulo_seo", ""),
        ) if valor
    )
    artigo_para_verificacao_final["excerpt"] = "\n".join(
        valor for valor in (
            artigo.get("excerpt", ""),
            artigo.get("meta_description", ""),
        ) if valor
    )
    verificacao_final = revisor.verificar_artigo(artigo_para_verificacao_final)
    if verificacao_final.get("estado") != "ok":
        raise RuntimeError(
            f"verificacao_factual_final_falhou: {verificacao_final.get('erro')}"
        )
    if not verificacao_final.get("aprovada", False):
        raise RuntimeError(
            "verificacao_factual_final_reprovada: conteúdo ou metadados SEO sem suporte"
        )
    artigo["verificacao_factual"] = verificacao_final

    # Se o SEO devolver metadados em inglês, usa os campos editoriais
    # já validados em português para manter a publicação no idioma correto.
    for campo_seo, campo_base, rotulo in (
        ("titulo_seo", "titulo", "título SEO da notícia"),
        ("meta_description", "excerpt", "descrição SEO da notícia"),
    ):
        valor_seo = artigo.get(campo_seo)
        if valor_seo:
            try:
                validar_texto_pt_br(valor_seo, campo=rotulo)
            except ValueError as erro:
                print(f"[Idioma] {erro} Usando o campo editorial em português.")
                artigo[campo_seo] = artigo.get(campo_base, "")

    # Barreira final antes de salvar a notícia ou enviá-la ao site.
    validar_texto_pt_br(artigo.get("titulo", ""), campo="título da notícia")
    validar_texto_pt_br(
        artigo.get("titulo_seo") or artigo.get("titulo", ""),
        campo="título SEO da notícia",
    )
    validar_texto_pt_br(artigo.get("excerpt", ""), campo="resumo da notícia")
    validar_texto_pt_br(
        artigo.get("meta_description") or artigo.get("excerpt", ""),
        campo="descrição SEO da notícia",
    )
    validar_texto_pt_br(
        artigo.get("conteudo_markdown", ""),
        campo="corpo da notícia",
    )

    # ↓ download da matéria original pra extrair a og:image — também
    # sem sessão de banco aberta. Se falhar, dados_imagem fica {} e a
    # notícia é salva normalmente, só sem imagem.
    dados_imagem = _extrair_imagem_og(item_escolhido.link) or {}
    if dados_imagem and not dados_imagem.get("imagem_alt"):
        dados_imagem["imagem_alt"] = artigo.get("titulo_seo") or artigo["titulo"]

    rss_guid = getattr(item_escolhido, "rss_guid", None)

    # Metadados do provedor permanecem opcionais no contrato do editor.
    provedor_llm = artigo.get("provedor_llm")
    modelo_llm = artigo.get("modelo_llm")
    tempo_geracao_ms = artigo.get("tempo_geracao_ms")

    with _sessao_curta() as db:
        repo = NoticiaRepository(db)
        noticia_id = repo.criar(
            slug=artigo["slug"],
            titulo=artigo.get("titulo_seo") or artigo["titulo"],
            categoria=categoria,
            resumo=artigo.get("meta_description") or artigo.get("excerpt", ""),
            conteudo=artigo["conteudo_markdown"],
            fonte=item_escolhido.fonte,
            url_fonte=item_escolhido.link,
            status="rascunho",
            rss_guid=rss_guid,
            provedor_llm=provedor_llm,
            modelo_llm=modelo_llm,
            tempo_geracao_ms=tempo_geracao_ms,
            **dados_imagem,
        )

        resultado = {
            "id": noticia_id,
            "slug": artigo["slug"],
            "titulo": artigo["titulo"],
            "categoria": categoria,
            "status": "rascunho",
            "prioridade": item_escolhido.prioridade,
            "score": item_escolhido.score,
            "fonte_original": item_escolhido.link,
            "imagem_encontrada": bool(dados_imagem),
        }

    # Publica no GitHub DEPOIS de fechar a sessão do banco.
    # A chamada de rede não deve segurar uma conexão do Neon aberta.
    if publicar_imediatamente:
        try:
            resultado_github = publicar_noticia(
                slug=artigo["slug"],
                conteudo_markdown=artigo["conteudo_markdown"],
                titulo=artigo.get("titulo_seo") or artigo["titulo"],
            )
        except Exception as e:
            print(f"[Pipeline] FALHA ao publicar notícia no GitHub: {e}")
            raise RuntimeError(
                f"Falha ao publicar notícia '{artigo['slug']}' no GitHub"
            ) from e
        else:
            # A publicação no GitHub já foi confirmada.
            # Atualiza o status em uma sessão curta e independente;
            # nenhuma sessão fica reutilizada depois de ser fechada.
            with _sessao_curta() as db:
                NoticiaRepository(db).publicar(noticia_id)
            resultado["status"] = "publicado"

    return resultado


if __name__ == "__main__":
    resultado = gerar_e_processar_noticia()
    print(f"Notícia salva: {resultado}")
