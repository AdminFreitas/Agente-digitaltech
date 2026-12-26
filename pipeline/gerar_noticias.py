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

Imagem: obrigatória. A notícia só pode ser persistida e publicada depois
que uma capa editorial for gerada ou encontrada, armazenada no repositório
do portal e confirmada como imagem pública acessível.
"""

import os
import re
from contextlib import contextmanager

from config.database import SessionLocal
from agents import pesquisador, editor, revisor, seo
from agents.editor_chefe import EditorChefe
from repositories.noticia_repository import NoticiaRepository
from services.github_service import publicar_noticia
from services.capa_original_service import criar_capa_artigo
from services.source_extractor import extrair_conteudo_fonte
from agents.idioma import validar_texto_pt_br
from editorial.discovery import carregar_topicos_last30days, priorizar_pauta_com_tendencias
from editorial.quality_gate import anexar_fontes_consultadas, exigir_qualidade_editorial
from services.daily_publication_limits import (
    reservar_cota_diaria, atualizar_reserva_cota, verificar_cota_diaria,
)
from services.automatic_publication import (
    iniciar_execucao, marcar_publicada, marcar_pendente, marcar_falha_sem_conteudo,
    recuperar_publicacoes_pendentes,
)


class SemNoticiaNova(ValueError):
    """Condição esperada: não há notícia nova para publicar nesta execução."""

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


def gerar_e_processar_noticia(
    categoria: str = "Tecnologia",
    max_tentativas: int = 3,
    publicar_imediatamente: bool = False,
    tema: str | None = None,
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
    if publicar_imediatamente:
        recuperacao = recuperar_publicacoes_pendentes("noticia")
        if recuperacao["falhas"]:
            raise RuntimeError(
                "publicacoes_automaticas_pendentes: "
                + str(recuperacao["falhas"][:3])
            )
        with _sessao_curta() as db:
            verificar_cota_diaria(db, "noticia")

    # O EditorChefe precisa comparar um conjunto amplo antes de limitar as tentativas.
    # O limite padrão do pesquisador (8) cortava candidatos por recência antes
    # de aplicar o score editorial de confiabilidade, corroboração e completude.
    candidatos_brutos = pesquisador.pesquisar_noticias(max_itens=None)
    if not candidatos_brutos:
        raise SemNoticiaNova("Nenhuma notícia encontrada nos feeds RSS configurados")

    # Quando o CRM informa uma pauta, não ignorar silenciosamente o tema:
    # restringir os candidatos aos itens cujo título, resumo ou URL o mencionem.
    if tema and tema.strip():
        termos = [t.casefold() for t in re.findall(r"[\w-]{3,}", tema) if t.casefold() not in {"sobre", "para", "com", "uma", "dos", "das"}]
        consulta_url = tema.strip().casefold()
        filtrados = []
        for candidato in candidatos_brutos:
            if isinstance(candidato, dict):
                campos_candidato = (
                    candidato.get("titulo", ""),
                    candidato.get("resumo", ""),
                    candidato.get("link", ""),
                    candidato.get("fonte", ""),
                )
            else:
                campos_candidato = (
                    getattr(candidato, "titulo", ""),
                    getattr(candidato, "resumo", ""),
                    getattr(candidato, "link", ""),
                    getattr(candidato, "fonte", ""),
                )
            texto_item = " ".join(
                str(valor or "") for valor in campos_candidato
            ).casefold()
            if consulta_url.startswith(("http://", "https://")):
                if consulta_url in texto_item:
                    filtrados.append(candidato)
            elif termos and any(termo in texto_item for termo in termos):
                filtrados.append(candidato)
        candidatos_brutos = filtrados
        if not candidatos_brutos:
            raise SemNoticiaNova(f"Nenhuma notícia dos feeds RSS corresponde à pauta informada: {tema}")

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
    falhas_factuais = []
    falhas_geracao = []
    falhas_editoriais = []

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
        urls_relacionadas = list(dict.fromkeys(
            str(url or "").strip()
            for url in getattr(item, "links_relacionados", [])
            if str(url or "").strip().startswith(("https://", "http://"))
            and str(url or "").strip() != item.link
        ))
        for url_relacionada in urls_relacionadas[:3]:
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
        try:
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
        except Exception as erro:
            detalhe = _sanitizar_detalhe_verificacao(
                f"{type(erro).__name__}: {erro}"
            )
            falhas_geracao.append(f"{item.titulo[:120]}: {detalhe}")
            print(
                "[Noticias] Falha na geração desta pauta; tentando a próxima. "
                f"detalhe={detalhe}",
                flush=True,
            )
            continue

        with _sessao_curta() as db:
            ja_existe = NoticiaRepository(db).buscar_por_slug(candidato_artigo["slug"])

        if ja_existe:
            print(f"[Pipeline] '{item.titulo}' já publicada (slug duplicado), tentando a próxima da pauta.")
            continue

        # A validação factual acontece ainda dentro da seleção da pauta.
        # Uma notícia reprovada não é persistida: o pipeline tenta o próximo item.
        try:
            candidato_artigo = revisor.revisar_artigo(candidato_artigo)
        except Exception as erro:
            detalhe = _sanitizar_detalhe_verificacao(erro)
            falhas_factuais.append(detalhe)
            print(
                f"[Noticias] Pauta reprovada durante a revisão factual; "
                f"tentando próxima pauta. detalhe={detalhe}",
                flush=True,
            )
            continue

        verificacao = candidato_artigo.get("verificacao_factual", {})
        if verificacao.get("estado") != "ok" or not verificacao.get("aprovada", False):
            motivo = (
                verificacao.get("erro")
                or verificacao.get("detalhe")
                or "afirmações sem sustentação nas evidências"
            )
            detalhe = _sanitizar_detalhe_verificacao(motivo)
            falhas_factuais.append(detalhe)
            print(
                f"[Noticias] Pauta reprovada na verificação factual; "
                f"armazenamento bloqueado e próxima pauta será tentada. "
                f"detalhe={detalhe}",
                flush=True,
            )
            continue

        try:
            qualidade_candidata = exigir_qualidade_editorial(
                "noticia",
                candidato_artigo.get("titulo", ""),
                candidato_artigo.get("excerpt", ""),
                candidato_artigo.get("conteudo_markdown", ""),
                candidato_artigo.get("evidencias", []),
            )
        except Exception as erro:
            detalhe = _sanitizar_detalhe_verificacao(
                f"{type(erro).__name__}: {erro}"
            )
            falhas_editoriais.append(f"{item.titulo[:120]}: {detalhe}")
            print(
                "[Noticias] Pauta reprovada na qualidade editorial; "
                f"tentando a próxima. detalhe={detalhe}",
                flush=True,
            )
            continue

        candidato_artigo["validacao_editorial"] = qualidade_candidata
        artigo = candidato_artigo
        item_escolhido = item
        break

    if artigo is None:
        if falhas_factuais:
            raise RuntimeError(
                "Nenhuma das pautas tentadas passou na validação factual; "
                "armazenamento bloqueado. Última reprovação: "
                + falhas_factuais[-1]
            )
        if falhas_geracao:
            raise RuntimeError(
                "Nenhuma das pautas tentadas pôde ser gerada; "
                "nenhum conteúdo foi persistido. Última falha: "
                + falhas_geracao[-1]
            )
        if falhas_editoriais:
            raise RuntimeError(
                "Nenhuma das pautas tentadas passou na qualidade editorial; "
                "nenhum conteúdo foi persistido. Última falha: "
                + falhas_editoriais[-1]
            )
        raise SemNoticiaNova("Todos os itens tentados da pauta já foram publicados antes")
    qualidade = artigo.get("validacao_editorial", {})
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
    if verificacao_final.get("estado") == "ok" and not verificacao_final.get("aprovada", False):
        # O SEO pode reformular título/descrição depois da revisão do corpo.
        # Remove apenas frases reprovadas e revalida o conjunto completo.
        alterou = False
        for campo in ("conteudo_markdown", "excerpt", "titulo_seo", "meta_description"):
            valor = artigo.get(campo)
            if not isinstance(valor, str) or not valor.strip():
                continue
            limpo = revisor._remover_afirmacoes_nao_suportadas(valor, verificacao_final)
            if limpo != valor:
                artigo[campo] = limpo
                alterou = True
        if not str(artigo.get("titulo_seo") or "").strip():
            artigo["titulo_seo"] = artigo.get("titulo", "")
        if not str(artigo.get("meta_description") or "").strip():
            artigo["meta_description"] = artigo.get("excerpt", "")
        if alterou:
            artigo_para_verificacao_final = dict(artigo)
            artigo_para_verificacao_final["titulo"] = "\n".join(
                valor for valor in (artigo.get("titulo", ""), artigo.get("titulo_seo", "")) if valor
            )
            artigo_para_verificacao_final["excerpt"] = "\n".join(
                valor for valor in (artigo.get("excerpt", ""), artigo.get("meta_description", "")) if valor
            )
            verificacao_final = revisor.verificar_artigo(artigo_para_verificacao_final)
            print("[Factual] Metadados/corpo ajustados removendo apenas afirmações não sustentadas; revalidação executada.")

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

    # A capa é obrigatória para notícias. O serviço cria uma arte editorial
    # original local e, se essa geração falhar, tenta uma imagem licenciada;
    # em ambos os casos armazena e valida a URL pública.
    try:
        dados_imagem = criar_capa_artigo(
            slug=artigo["slug"],
            titulo=artigo.get("titulo_seo") or artigo["titulo"],
            tema=item_escolhido.titulo,
            categoria=categoria,
        )
    except Exception as erro:
        detalhe = _sanitizar_detalhe_verificacao(erro, limite=300)
        raise RuntimeError(
            f"capa_obrigatoria_indisponivel: notícia '{artigo['slug']}' "
            f"bloqueada antes da persistência/publicação ({detalhe})."
        ) from erro

    campos_imagem_obrigatorios = (
        "imagem_url", "imagem_alt", "imagem_fonte"
    )
    campos_imagem_ausentes = [
        campo for campo in campos_imagem_obrigatorios
        if not isinstance(dados_imagem.get(campo), str)
        or not dados_imagem[campo].strip()
    ]
    if campos_imagem_ausentes:
        raise RuntimeError(
            "capa_obrigatoria_invalida: metadados ausentes: "
            + ", ".join(campos_imagem_ausentes)
        )

    rss_guid = getattr(item_escolhido, "rss_guid", None)

    automatic_run_id = None
    daily_reservation_id = None
    if publicar_imediatamente:
        with _sessao_curta() as db:
            daily_reservation_id = reservar_cota_diaria(
                db, "noticia", artigo["slug"]
            )
            automatic_run_id = iniciar_execucao(db, "noticia", artigo["slug"])

    # Metadados do provedor permanecem opcionais no contrato do editor.
    provedor_llm = artigo.get("provedor_llm")
    modelo_llm = artigo.get("modelo_llm")
    tempo_geracao_ms = artigo.get("tempo_geracao_ms")

    try:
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
                automatic_run_id=automatic_run_id,
                **dados_imagem,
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

    # Publica no GitHub DEPOIS de fechar a sessão do banco. O journal
    # permite retomar a partir do registro persistido caso qualquer etapa
    # entre GitHub e Neon falhe.
    if publicar_imediatamente:
        try:
            with _sessao_curta() as db:
                NoticiaRepository(db).validar_imagem_para_publicacao(noticia_id)

            resultado_github = publicar_noticia(
                slug=artigo["slug"],
                conteudo_markdown=artigo["conteudo_markdown"],
                titulo=artigo.get("titulo_seo") or artigo["titulo"],
            )

            with _sessao_curta() as db:
                NoticiaRepository(db).publicar(noticia_id)
                atualizar_reserva_cota(db, daily_reservation_id, "published")
                marcar_publicada(db, automatic_run_id)
            resultado["status"] = "publicado"
        except Exception as erro:
            try:
                with _sessao_curta() as db:
                    atualizar_reserva_cota(db, daily_reservation_id, "uncertain")
                    marcar_pendente(db, automatic_run_id, erro)
            except Exception as erro_journal:
                print(f"[Pipeline] Não foi possível atualizar o journal: {erro_journal}")
            print(f"[Pipeline] FALHA ao publicar notícia no GitHub/Neon: {erro}")
            raise RuntimeError(
                f"Falha ao publicar notícia '{artigo['slug']}': {erro}"
            ) from erro

    return resultado


if __name__ == "__main__":
    resultado = gerar_e_processar_noticia()
    print(f"Notícia salva: {resultado}")
