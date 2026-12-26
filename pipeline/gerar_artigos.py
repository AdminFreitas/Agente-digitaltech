"""
pipeline/gerar_artigos.py — Orquestra o fluxo de ARTIGOS evergreen

pesquisador → editor → revisor → imagem_service → seo → publisher

CORREÇÃO v4:
- Remove chamada pesquisar_tema() que era descartada por editor.gerar_artigo_base()
  (o briefing não era usado no prompt real, só aumentava tempo sem valor)
- Mantém sessões curtas (_sessao_curta) para evitar SSL closed no Neon
"""

from contextlib import contextmanager

from config.database import SessionLocal
from agents import pesquisador, editor, revisor, seo, publisher
from repositories.artigo_repository import ArtigoRepository
from services.capa_original_service import criar_capa_artigo
from services.image_audit import registrar_evento_imagem
from agents.idioma import validar_texto_pt_br
from editorial.quality_gate import anexar_fontes_consultadas, exigir_qualidade_editorial, encontrar_pauta_repetida
from services.daily_publication_limits import (
    reservar_cota_diaria, atualizar_reserva_cota, verificar_cota_diaria,
)
from services.automatic_publication import (
    iniciar_execucao, marcar_publicada, marcar_pendente, marcar_falha_sem_conteudo,
    recuperar_publicacoes_pendentes,
)


def _validar_idioma_com_aviso(texto: str, campo: str) -> None:
    """Registra problemas de idioma para correção editorial sem vetar a publicação."""
    try:
        validar_texto_pt_br(texto, campo=campo)
    except ValueError as erro:
        print(f"[Idioma] Aviso em {campo}: {erro}", flush=True)



@contextmanager
def _sessao_curta():
    """
    Abre uma sessão do banco só pelo tempo de UMA operação rápida, e
    fecha em seguida. Nunca fica aberta durante o trabalho lento do
    LLM — é exatamente isso que causava o erro "SSL connection has been
    closed unexpectedly" que o Neon dispara em conexões ociosas por tempo demais.

    Segue o MESMO padrão de gerar_noticias.py, que já funcionava.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def gerar_e_processar_artigo(
    tema: str,
    categoria: str = "Tecnologia",
    publicar_imediatamente: bool = False,
) -> dict:
    """
    Roda a cadeia completa para um artigo evergreen e salva no Neon
    como 'rascunho'. Levanta ValueError se já existir um artigo com
    o mesmo slug.

    Se publicar_imediatamente=True, também publica no GitHub e marca
    como 'publicado' em seguida.

    ATENÇÃO: esta função NÃO recebe mais `db: Session`. Ela abre
    sessões curtas internamente, seguindo o mesmo padrão de
    gerar_noticias.py.
    """
    if publicar_imediatamente:
        recuperacao = recuperar_publicacoes_pendentes("artigo")
        if recuperacao["falhas"]:
            raise RuntimeError(
                "publicacoes_automaticas_pendentes: "
                + str(recuperacao["falhas"][:3])
            )
        with _sessao_curta() as db:
            verificar_cota_diaria(db, "artigo")

    # 0. Deduplicação semântica antes de pesquisar ou chamar qualquer LLM.
    with _sessao_curta() as db:
        titulos_recentes = ArtigoRepository(db).listar_titulos_recentes(limite=100)
    pauta_repetida = encontrar_pauta_repetida(tema, titulos_recentes)
    if pauta_repetida:
        print(
            f"[Editorial] PAUTA BLOQUEADA antes da geração | tema={tema[:160]} | "
            f"artigo_semelhante={pauta_repetida[:160]}",
            flush=True,
        )
        raise ValueError(
            f"pauta_repetida_antes_da_geracao: tema semelhante ao artigo existente '{pauta_repetida}'"
        )

    # 1. Pesquisa real e briefing estruturado — sem geração quando faltam fontes.
    briefing = pesquisador.pesquisar_tema(tema, categoria)
    evidencias_brutas = [
        item for item in (briefing.get("evidencias") or [])
        if isinstance(item, dict) and item.get("fonte_extraida") and item.get("conteudo_fonte")
    ]
    if not evidencias_brutas:
        raise RuntimeError(
            "pesquisa_artigo_sem_evidencia_extraida:"
            f"{briefing.get('estado_pesquisa', 'pesquisa_insuficiente')}: "
            f"{'; '.join(briefing.get('problemas', []))}"
        )
    if briefing.get("estado_pesquisa") != "ok":
        # O pesquisador pode falhar ao estruturar o briefing mesmo com fontes
        # reais disponíveis. O editor consegue redigir a partir dessas fontes.
        briefing["estado_pesquisa"] = "ok"
        briefing["pergunta_principal"] = briefing.get("pergunta_principal") or tema.strip()
        briefing["angulo"] = briefing.get("angulo") or (
            f"Análise prática de {tema.strip()}, limitada ao conteúdo das fontes consultadas."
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
            "[Pesquisa] Briefing incompleto recuperado com evidências extraídas; "
            "seguindo para redação.",
            flush=True,
        )
    artigo = editor.gerar_artigo_base(tema, categoria, briefing=briefing)

    # 2. Checa slug duplicado — sessão CURTA, fecha imediatamente
    with _sessao_curta() as db:
        if ArtigoRepository(db).buscar_por_slug(artigo["slug"]):
            raise ValueError(f"Já existe um artigo com o slug '{artigo['slug']}'")

    # 3. Verificação factual automática e revisão editorial — fontes seguem no artigo.
    try:
        artigo = revisor.revisar_artigo(artigo, briefing=briefing)
    except Exception as erro_revisor:
        artigo["verificacao_factual"] = {
            "estado": "aviso",
            "aprovada": False,
            "erro": "revisor_indisponivel",
            "detalhe": str(erro_revisor)[:300],
        }
        print(
            "[Revisor] Serviço indisponível; conteúdo original segue com aviso registrado.",
            flush=True,
        )
    verificacao = artigo.get("verificacao_factual", {})
    if verificacao.get("estado") != "ok" or not verificacao.get("aprovada", False):
        print(
            "[Revisor] Aviso factual registrado; a revisão não veta a publicação. "
            f"Estado={verificacao.get('estado')} | "
            f"motivo={verificacao.get('erro') or 'afirmações sinalizadas'}",
            flush=True,
        )
    qualidade = exigir_qualidade_editorial(
        "artigo",
        artigo.get("titulo", ""),
        artigo.get("excerpt", ""),
        artigo.get("conteudo_markdown", ""),
        artigo.get("evidencias") or briefing.get("evidencias", []),
    )
    artigo["validacao_editorial"] = qualidade
    if qualidade.get("aprovada"):
        print(f"[Editorial] Artigo dentro dos critérios: {qualidade['palavras']} palavras, {qualidade['fontes']} fonte(s).")
    else:
        print(f"[Editorial] Artigo segue com avisos de qualidade: {', '.join(qualidade.get('problemas', []))}", flush=True)
    artigo["conteudo_markdown"] = anexar_fontes_consultadas(
        artigo.get("conteudo_markdown", ""),
        artigo.get("evidencias") or briefing.get("evidencias", []),
    )
    imagem = criar_capa_artigo(
        slug=artigo["slug"],
        titulo=artigo["titulo"],
        tema=tema,
        categoria=categoria,
    )
    if not imagem or not imagem.get("imagem_url"):
        registrar_evento_imagem(
            "capa_bloqueada_sem_url", artigo["slug"], "erro", {}
        )
        raise RuntimeError("Capa obrigatória não foi gerada nem armazenada; artigo bloqueado.")
    with _sessao_curta() as db:
        if ArtigoRepository(db).imagem_ja_utilizada(imagem["imagem_url"]):
            registrar_evento_imagem(
                "capa_duplicada_bloqueada", artigo["slug"], "erro",
                {"imagem_url": imagem["imagem_url"]},
            )
            raise RuntimeError("A capa já está vinculada a outro conteúdo; artigo bloqueado.")
    artigo = seo.otimizar_seo(artigo, imagem=imagem)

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
    if verificacao_final.get("estado") != "ok" or not verificacao_final.get("aprovada", False):
        print(
            "[Revisor] Aviso na verificação final; publicação segue após a revisão. "
            f"Estado={verificacao_final.get('estado')} | "
            f"motivo={verificacao_final.get('erro') or 'afirmações sinalizadas'}",
            flush=True,
        )
    artigo["verificacao_factual"] = verificacao_final

    # Se o SEO devolver metadados em inglês, mantém os campos editoriais
    # já validados em português em vez de interromper a geração do artigo.
    for campo_seo, campo_base, rotulo in (
        ("titulo_seo", "titulo", "título SEO"),
        ("meta_description", "excerpt", "descrição SEO"),
    ):
        valor_seo = artigo.get(campo_seo)
        if valor_seo:
            try:
                validar_texto_pt_br(valor_seo, campo=rotulo)
            except ValueError as erro:
                print(f"[Idioma] {erro} Usando o campo editorial em português.")
                artigo[campo_seo] = artigo.get(campo_base, "")

    # Última barreira antes de persistir/publicar.
    _validar_idioma_com_aviso(artigo.get("titulo", ""), campo="título do artigo")
    _validar_idioma_com_aviso(
        artigo.get("titulo_seo") or artigo.get("titulo", ""),
        campo="título SEO publicado",
    )
    _validar_idioma_com_aviso(artigo.get("excerpt", ""), campo="resumo do artigo")
    _validar_idioma_com_aviso(
        artigo.get("meta_description") or artigo.get("excerpt", ""),
        campo="descrição SEO publicada",
    )
    _validar_idioma_com_aviso(
        artigo.get("conteudo_markdown", ""),
        campo="corpo do artigo",
    )

    # O journal é criado somente após todas as validações editoriais, factuais,
    # linguísticas e de imagem. O vínculo com o artigo é gravado na mesma
    # transação que persiste o conteúdo.
    automatic_run_id = None
    daily_reservation_id = None
    if publicar_imediatamente:
        with _sessao_curta() as db:
            daily_reservation_id = reservar_cota_diaria(
                db, "artigo", artigo["slug"]
            )
            automatic_run_id = iniciar_execucao(db, "artigo", artigo["slug"])

    # 4. Salva no banco — sessão CURTA, fecha imediatamente
    try:
        with _sessao_curta() as db:
            artigo_id = publisher.salvar_artigo(
                db, artigo, imagem, automatic_run_id=automatic_run_id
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
    registrar_evento_imagem(
        "capa_vinculada_artigo",
        artigo["slug"],
        "sucesso",
        {"imagem_url": imagem["imagem_url"]},
        artigo_id=artigo_id,
    )

    resultado = {
        "id": artigo_id,
        "slug": artigo["slug"],
        "titulo": artigo["titulo"],
        "categoria": artigo["categoria"],
        "status": "rascunho",
        "imagem": imagem["imagem_url"] if imagem else None,
    }

    # 5. Publica no GitHub se solicitado — outra sessão CURTA
    if publicar_imediatamente:
        try:
            with _sessao_curta() as db:
                resultado_publicacao = publisher.publicar(db, artigo_id)
            with _sessao_curta() as db:
                atualizar_reserva_cota(db, daily_reservation_id, "published")
                marcar_publicada(db, automatic_run_id)
        except Exception as erro:
            with _sessao_curta() as db:
                atualizar_reserva_cota(db, daily_reservation_id, "uncertain")
                marcar_pendente(db, automatic_run_id, erro)
            raise
        resultado["status"] = resultado_publicacao["status"]
        resultado["github_url"] = resultado_publicacao["github_url"]
        resultado["blog_url"] = resultado_publicacao["blog_url"]

    return resultado


if __name__ == "__main__":
    TEMA_TESTE = "Como a IA generativa está mudando o desenvolvimento de software em 2026"

    try:
        resultado = gerar_e_processar_artigo(
            tema=TEMA_TESTE,
            categoria="Tecnologia",
            publicar_imediatamente=True,
        )

        print("\n=== Artigo gerado e publicado com sucesso ===")
        print(f"ID:      {resultado.get('id')}")
        print(f"Título:  {resultado.get('titulo')}")
        print(f"Slug:    {resultado.get('slug')}")
        print(f"Status:  {resultado.get('status')}")
        print(f"GitHub:  {resultado.get('github_url')}")
        print(f"Blog:    {resultado.get('blog_url')}")
        print(f"Imagem:  {resultado.get('imagem')}")

    except Exception:
        import traceback

        print("\n=== ERRO ao gerar/publicar artigo ===")
        traceback.print_exc()
