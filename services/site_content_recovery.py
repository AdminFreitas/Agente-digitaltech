"""Reconcilia artigos já publicados no Neon com os arquivos do blog no GitHub.

Não altera status nem conteúdo do Neon. Só recria o Markdown ausente para
registros que já estão publicados e possuem os campos editoriais obrigatórios.
"""
from datetime import date, datetime

from sqlalchemy import text

from config.database import SessionLocal
from repositories.artigo_repository import ArtigoRepository
from services import github_service


def garantir_artigo_publicado_no_site(artigo_id: int) -> dict:
    """Garante content/artigos/{slug}.md para um artigo publicado no Neon."""
    if not isinstance(artigo_id, int) or artigo_id <= 0:
        raise ValueError("artigo_id deve ser um inteiro positivo.")
    if SessionLocal is None:
        raise RuntimeError("DATABASE_URL não configurado.")
    if not github_service.DIGITALTECH_GITHUB_TOKEN:
        raise RuntimeError("DIGITALTECH_GITHUB_TOKEN não configurado.")

    db = SessionLocal()
    try:
        repo = ArtigoRepository(db)
        artigo_db = repo.buscar_por_id(artigo_id)
        if artigo_db is None:
            raise ValueError(f"Artigo {artigo_id} não encontrado no Neon.")
        if getattr(artigo_db, "status", None) != "publicado":
            raise ValueError(f"Artigo {artigo_id} não está marcado como publicado.")

        slug = str(getattr(artigo_db, "slug", "") or "").strip()
        titulo = str(getattr(artigo_db, "titulo", "") or "").strip()
        conteudo_md = str(getattr(artigo_db, "conteudo_md", "") or "").strip()
        imagem_url = str(getattr(artigo_db, "imagem_url", "") or "").strip()
        if not slug or not titulo or not conteudo_md:
            raise ValueError(
                f"Artigo {artigo_id} incompleto; não será sincronizado para o blog."
            )
        if not imagem_url:
            raise ValueError(
                f"Artigo {artigo_id} sem capa validada; política editorial preservada."
            )

        categoria = repo.buscar_categoria_nome(artigo_db.categoria_id) or "Tecnologia"
        data_publicacao = getattr(artigo_db, "data_publicacao", None)
        if isinstance(data_publicacao, datetime):
            data_publicacao = data_publicacao.date()
        data_publicacao = (
            data_publicacao.isoformat()
            if isinstance(data_publicacao, date)
            else str(data_publicacao)[:10] if data_publicacao else date.today().isoformat()
        )
        artigo = {
            "titulo": titulo,
            "slug": slug,
            "categoria": categoria,
            "excerpt": getattr(artigo_db, "resumo", "") or "",
            "conteudo_markdown": conteudo_md,
            "readTime": getattr(artigo_db, "tempo_leitura", None),
            "data": data_publicacao,
        }

        for campo in (
            "titulo_seo", "meta_description", "tags", "og_titulo",
            "fonte_original", "imagem_alt", "imagem_fonte", "imagem_query",
            "imagem_autor", "imagem_link", "keyword_principal",
            "keywords_secundarias", "og_description", "intencao_busca",
            "entidades", "perguntas_respondidas",
        ):
            if hasattr(artigo_db, campo):
                artigo[campo] = getattr(artigo_db, campo)

        meta_title = getattr(artigo_db, "meta_title", None)
        if meta_title:
            artigo["titulo_seo"] = meta_title

        imagem = {
            "imagem_url": imagem_url,
            "imagem_fonte": getattr(artigo_db, "imagem_fonte", "") or "",
            "imagem_query": getattr(artigo_db, "imagem_query", "") or "",
            "imagem_alt": getattr(artigo_db, "imagem_alt", None) or titulo,
            "imagem_autor": getattr(artigo_db, "imagem_autor", "") or "",
            "imagem_link": getattr(artigo_db, "imagem_link", "") or "",
        }
    finally:
        db.close()

    if github_service.artigo_existe(slug):
        return {"artigo_id": artigo_id, "slug": slug, "status": "ja_existia"}

    from agents.publisher import publicar_no_github

    resultado = publicar_no_github(artigo, imagem)
    return {
        "artigo_id": artigo_id,
        "slug": slug,
        "status": "sincronizado",
        "github_url": resultado["github_url"],
        "blog_url": resultado["blog_url"],
    }


def sincronizar_artigos_publicados_recentes(limite: int = 20, dias: int = 14) -> list[dict]:
    """Reconcilia artigos publicados no Neon com o blog, sem depender das redes sociais.

    A função é somente leitura no Neon. A única escrita possível é recriar no
    repositório do site um Markdown ausente para um artigo já publicado.
    """
    if SessionLocal is None:
        raise RuntimeError("DATABASE_URL não configurado.")
    if not github_service.DIGITALTECH_GITHUB_TOKEN:
        raise RuntimeError("DIGITALTECH_GITHUB_TOKEN não configurado.")
    try:
        limite = max(1, min(int(limite), 50))
        dias = max(1, min(int(dias), 30))
    except (TypeError, ValueError) as erro:
        raise ValueError("limite e dias devem ser inteiros positivos.") from erro

    db = SessionLocal()
    try:
        artigos = db.execute(text("""
            SELECT id
            FROM public.artigos
            WHERE status = 'publicado'
              AND criado_em >= NOW() - (:dias * INTERVAL '1 day')
            ORDER BY COALESCE(data_publicacao, criado_em) DESC, id DESC
            LIMIT :limite
        """), {"dias": dias, "limite": limite}).mappings().all()
        ids = [int(item["id"]) for item in artigos]
    finally:
        db.close()

    resultados = []
    for artigo_id in ids:
        try:
            resultados.append(garantir_artigo_publicado_no_site(artigo_id))
        except Exception as erro:
            resultados.append({
                "artigo_id": artigo_id,
                "status": "falha",
                "erro": str(erro)[:500],
            })
    return resultados
