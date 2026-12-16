"""Rotas da API Central do DigitalTech, montadas pela aplicação app:app."""
import logging
import re
import unicodedata
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session
from sqlalchemy import text
from pydantic import BaseModel, Field
from config.database import get_admin_db, get_auth_db, SessionLocal
from repositories.artigo_repository import ArtigoRepository
from repositories.noticia_repository import NoticiaRepository
from agents import publisher
from pipeline.gerar_artigos import gerar_e_processar_artigo
from pipeline.gerar_noticias import gerar_e_processar_noticia
logger = logging.getLogger("digitaltech.api")

def slugify(value: str) -> str:
    value = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode("ascii")
    value = value.lower().strip()
    value = re.sub(r"[^a-z0-9\s-]", "", value)
    value = re.sub(r"\s+", "-", value).strip("-")
    return value[:70]

router = APIRouter()

class PainelConteudoCreate(BaseModel):
    tipo: str = Field(default="artigo", pattern="^(artigo|noticia)$")
    titulo: str = Field(..., min_length=1, max_length=300)
    slug: str | None = None
    resumo: str = ""
    conteudo: str = ""
    categoria: str = "Tecnologia"
    tags: list[str] = []
    status: str = "rascunho"
    imagem_url: str | None = None
    meta_title: str | None = None
    meta_description: str | None = None

class PainelConteudoUpdate(BaseModel):
    titulo: str | None = None
    slug: str | None = None
    resumo: str | None = None
    conteudo: str | None = None
    categoria: str | None = None
    status: str | None = None
    imagem_url: str | None = None
    meta_title: str | None = None
    meta_description: str | None = None

class PainelGeracaoArtigo(BaseModel):
    tema: str = Field(..., min_length=3, max_length=200)
    categoria: str = "Tecnologia"
    publicar_imediatamente: bool = False

class PainelGeracaoNoticia(BaseModel):
    categoria: str = "Tecnologia"
    publicar_imediatamente: bool = False


def _painel_status(status: str | None) -> str:
    # O painel chama "revisao" ao estado editorial que o schema chama "rascunho".
    return "revisao" if status == "rascunho" else (status or "rascunho")


def _parse_ref(id: str) -> tuple[str, int]:
    """
    Converte um id do painel ("artigo:5" / "noticia:5") na tupla (tipo, id_numerico).
    Um id puramente numérico (sem prefixo) é tratado como artigo, por
    compatibilidade com links/bookmarks antigos gerados antes desta correção.
    """
    if ":" in str(id):
        tipo, raw = str(id).split(":", 1)
        if tipo in ("artigo", "noticia") and raw.isdigit():
            return tipo, int(raw)
        raise HTTPException(status_code=400, detail="ID de conteúdo inválido")
    if str(id).isdigit():
        return "artigo", int(id)
    raise HTTPException(status_code=400, detail="ID de conteúdo inválido")


def _painel_row(row, tipo: str) -> dict:
    """
    Formata uma linha (de artigos ou de noticias) no formato que o front-end
    espera. Usa .get() em tudo porque as duas tabelas não têm exatamente as
    mesmas colunas disponíveis (ex.: listagem de notícias não traz resumo/
    conteudo/imagem — só o detalhe via buscar_por_id traz).
    """
    data = dict(row._mapping if hasattr(row, "_mapping") else row)
    return {
        "id": f"{tipo}:{data.get('id')}",
        "tipo": tipo,
        "titulo": data.get("titulo") or "",
        "slug": data.get("slug") or "",
        "resumo": data.get("resumo") or "",
        "conteudo": data.get("conteudo_md") or data.get("conteudo") or "",
        "categoria": data.get("categoria") or "Tecnologia",
        "status": _painel_status(data.get("status")),
        "tags": [],
        "autor": "Agente DigitalTech",
        "imagem_url": data.get("imagem_url"),
        "imagem_destaque": data.get("imagem_url"),
        "seo_title": data.get("meta_title"),
        "seo_description": data.get("meta_description"),
        "created_at": data.get("criado_em") or data.get("data_publicacao"),
        "updated_at": data.get("atualizado_em"),
    }


def _painel_query_artigos(db: Session, artigo_id: int | None = None, limite: int = 100):
    sql = """
        SELECT a.id, a.slug, a.titulo, a.resumo, a.conteudo_md,
               a.status, a.imagem_url, a.meta_title, a.meta_description,
               a.criado_em, a.atualizado_em, c.nome AS categoria
        FROM artigos a
        LEFT JOIN categorias c ON c.id = a.categoria_id
    """
    params = {"limite": limite}
    if artigo_id is not None:
        sql += " WHERE a.id = :id"
        params["id"] = artigo_id
    sql += " ORDER BY a.criado_em DESC LIMIT :limite"
    return db.execute(text(sql), params).fetchall()


@router.get("/api/conteudos")
def painel_listar_conteudos(
    tipo: str | None = Query(None),
    status: str | None = Query(None),
    categoria: str | None = Query(None),
    tag: str | None = Query(None),
    search: str | None = Query(None),
    sort: str = Query("recent"),
    limite: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_admin_db),
):
    items = [_painel_row(r, "artigo") for r in _painel_query_artigos(db, limite=limite)]
    if tipo != "artigo":
        noticia_repo = NoticiaRepository(db)
        items += [_painel_row(r, "noticia") for r in noticia_repo.listar_todos(limite=limite)]
    if tipo:
        items = [x for x in items if x["tipo"] == tipo]
    if status:
        items = [x for x in items if x["status"] == status]
    if categoria:
        items = [x for x in items if x["categoria"] == categoria]
    if tag:
        items = [x for x in items if tag.lower() in [str(t).lower() for t in x["tags"]]]
    if search:
        needle = search.lower()
        items = [x for x in items if needle in (x["titulo"] + " " + x["resumo"] + " " + x["categoria"]).lower()]
    if sort == "title":
        items.sort(key=lambda x: x["titulo"].lower())
    else:
        items.sort(key=lambda x: x["created_at"] or "", reverse=True)
    return items[:limite]


@router.get("/api/conteudos/{id}")
def painel_obter_conteudo(id: str, db: Session = Depends(get_admin_db)):
    tipo, ref_id = _parse_ref(id)
    if tipo == "noticia":
        row = NoticiaRepository(db).buscar_por_id(ref_id)
        if not row:
            raise HTTPException(status_code=404, detail="Conteúdo não encontrado")
        return _painel_row(row, "noticia")
    rows = _painel_query_artigos(db, artigo_id=ref_id, limite=1)
    if not rows:
        raise HTTPException(status_code=404, detail="Conteúdo não encontrado")
    return _painel_row(rows[0], "artigo")


@router.post("/api/conteudos", status_code=201)
def painel_criar_conteudo(payload: PainelConteudoCreate, db: Session = Depends(get_admin_db)):
    slug = payload.slug or slugify(payload.titulo)

    if payload.tipo == "noticia":
        repo = NoticiaRepository(db)
        if repo.buscar_por_slug(slug):
            raise HTTPException(status_code=409, detail="Já existe conteúdo com este slug")
        noticia_id = repo.criar(
            slug=slug, titulo=payload.titulo, categoria=payload.categoria,
            resumo=payload.resumo, conteudo=payload.conteudo,
            status="rascunho", imagem_url=payload.imagem_url,
            meta_title=payload.meta_title, meta_description=payload.meta_description,
        )
        row = repo.buscar_por_id(noticia_id)
        return _painel_row(row, "noticia")

    repo = ArtigoRepository(db)
    categoria_id = repo.buscar_categoria_id(payload.categoria)
    if categoria_id is None:
        raise HTTPException(status_code=400, detail=f"Categoria '{payload.categoria}' não existe")
    if repo.buscar_por_slug(slug):
        raise HTTPException(status_code=409, detail="Já existe conteúdo com este slug")
    artigo_id = repo.criar(
        slug=slug, titulo=payload.titulo, categoria_id=categoria_id,
        resumo=payload.resumo, conteudo_markdown=payload.conteudo,
        status="rascunho", imagem_url=payload.imagem_url,
        meta_title=payload.meta_title, meta_description=payload.meta_description,
    )
    rows = _painel_query_artigos(db, artigo_id=artigo_id, limite=1)
    return _painel_row(rows[0], "artigo")


@router.patch("/api/conteudos/{id}")
def painel_editar_conteudo(id: str, payload: PainelConteudoUpdate, db: Session = Depends(get_admin_db)):
    tipo, ref_id = _parse_ref(id)
    dados = payload.model_dump(exclude_unset=True)
    if "status" in dados:
        dados["status"] = "rascunho" if dados["status"] == "revisao" else dados["status"]

    if tipo == "noticia":
        repo = NoticiaRepository(db)

        if not repo.buscar_por_id(ref_id):
            raise HTTPException(
                status_code=404,
                detail="Conteúdo não encontrado"
            )

        campos_noticia = {}

        if "titulo" in dados:
            campos_noticia["titulo"] = dados["titulo"]

        if "resumo" in dados:
            campos_noticia["resumo"] = dados["resumo"]

        if "conteudo" in dados:
            campos_noticia["conteudo_md"] = dados["conteudo"]

        if "status" in dados:
            campos_noticia["status"] = dados["status"]

        if "imagem_url" in dados:
            campos_noticia["imagem_url"] = dados["imagem_url"]

        if "meta_title" in dados:
            campos_noticia["meta_title"] = dados["meta_title"]

        if "meta_description" in dados:
            campos_noticia["meta_description"] = dados["meta_description"]

        if "categoria" in dados:
            categoria_id = ArtigoRepository(db).buscar_categoria_id(
                dados["categoria"]
            )

            if categoria_id is None:
                raise HTTPException(
                    status_code=400,
                    detail="Categoria não encontrada"
                )

            campos_noticia["categoria_id"] = categoria_id

        if campos_noticia:
            repo.atualizar(ref_id, **campos_noticia)

        row = repo.buscar_por_id(ref_id)

        return _painel_row(row, "noticia")

    rows = _painel_query_artigos(db, artigo_id=ref_id, limite=1)
    if not rows:
        raise HTTPException(status_code=404, detail="Conteúdo não encontrado")
    if "categoria" in dados:
        categoria_id = ArtigoRepository(db).buscar_categoria_id(dados.pop("categoria"))
        if categoria_id is None:
            raise HTTPException(status_code=400, detail="Categoria não encontrada")
        dados["categoria_id"] = categoria_id
    if "conteudo" in dados:
        dados["conteudo_md"] = dados.pop("conteudo")
        import markdown as _markdown
        dados["conteudo_html"] = _markdown.markdown(dados["conteudo_md"])
    if dados:
        dados["atualizado_em"] = text("NOW()")
        assignments = []
        params = {"id": ref_id}
        for key, value in dados.items():
            if isinstance(value, type(text(""))):
                assignments.append(f"{key} = {value.text}")
            else:
                assignments.append(f"{key} = :{key}")
                params[key] = value
        db.execute(text(f"UPDATE artigos SET {', '.join(assignments)} WHERE id = :id"), params)
        db.commit()
    rows = _painel_query_artigos(db, artigo_id=ref_id, limite=1)
    return _painel_row(rows[0], "artigo")


@router.delete("/api/conteudos/{id}")
def painel_excluir_conteudo(id: str, db: Session = Depends(get_admin_db)):
    tipo, ref_id = _parse_ref(id)
    if tipo == "noticia":
        repo = NoticiaRepository(db)
        if not repo.buscar_por_id(ref_id):
            raise HTTPException(status_code=404, detail="Conteúdo não encontrado")
        repo.excluir(ref_id)
        return {"ok": True, "id": id}
    if not _painel_query_artigos(db, artigo_id=ref_id, limite=1):
        raise HTTPException(status_code=404, detail="Conteúdo não encontrado")
    db.execute(text("DELETE FROM artigos WHERE id = :id"), {"id": ref_id})
    db.commit()
    return {"ok": True, "id": id}


@router.post("/api/artigos/gerar")
def painel_gerar_artigo(payload: PainelGeracaoArtigo, db: Session = Depends(get_admin_db)):
    try:
        resultado = gerar_e_processar_artigo(
            tema=payload.tema,
            categoria=payload.categoria,
            publicar_imediatamente=payload.publicar_imediatamente,
        )
        resultado["tipo"] = "artigo"
        resultado["status"] = "publicado" if payload.publicar_imediatamente else "revisao"
        return resultado
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Falha ao gerar artigo pelo painel")
        raise HTTPException(status_code=502, detail="Erro ao gerar artigo") from exc


@router.post("/api/noticias/gerar")
def painel_gerar_noticia(payload: PainelGeracaoNoticia, db: Session = Depends(get_admin_db)):
    try:
        resultado = gerar_e_processar_noticia(
            categoria=payload.categoria,
            publicar_imediatamente=payload.publicar_imediatamente,
        )
        resultado["tipo"] = "noticia"
        resultado["status"] = "publicado" if payload.publicar_imediatamente else "revisao"
        return resultado
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Falha ao gerar notícia pelo painel")
        raise HTTPException(status_code=502, detail="Erro ao gerar notícia") from exc


@router.post("/api/conteudos/{id}/publicar")
def painel_publicar_conteudo(id: str, db: Session = Depends(get_admin_db)):
    tipo, ref_id = _parse_ref(id)
    try:
        if tipo == "noticia":
            repo = NoticiaRepository(db)
            if not repo.buscar_por_id(ref_id):
                raise HTTPException(status_code=404, detail="Conteúdo não encontrado")
            # Pipeline atual: publicar() de notícia só muda o status no Neon
            # (não publica no GitHub ainda — publisher.publicar() é só p/ artigo).
            repo.publicar(ref_id)
            return {"ok": True, "id": id, "message": "Notícia marcada como publicada."}
        if not _painel_query_artigos(db, artigo_id=ref_id, limite=1):
            raise HTTPException(status_code=404, detail="Conteúdo não encontrado")
        resultado = publisher.publicar(db, ref_id)
        return {"ok": True, "id": id, "message": "Publicado", "resultado": resultado}
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Falha ao publicar conteúdo pelo painel")
        raise HTTPException(status_code=502, detail="Erro ao publicar conteúdo") from exc


@router.get("/api/me")
def painel_me(request: Request, db: Session = Depends(get_auth_db)):
    """Provisiona o perfil inicial como leitor e devolve as permissões do usuário autenticado."""
    user_id = request.state.neon_user_id
    identity = db.execute(
        text("""
            SELECT public.dt_auth_user_email(:id) AS email,
                   public.dt_auth_user_name(:id) AS name,
                   public.dt_auth_user_verified(:id) AS verified
        """),
        {"id": user_id},
    ).mappings().one()
    email = str(identity["email"] or "").strip().lower()
    nome = str(identity["name"] or (email.split("@")[0] if email else "")).strip()
    if not email or not identity["verified"]:
        raise HTTPException(status_code=403, detail="E-mail não verificado no Neon Auth.")

    db.execute(text("SELECT public.dt_sync_user_email(:id)"), {"id": user_id})
    db.commit()

    usuario = db.execute(
        text("SELECT id, nome, email, nivel, ativo FROM usuarios WHERE auth_user_id = :id"),
        {"id": user_id},
    ).mappings().first()

    if not usuario:
        db.execute(
            text("""
                INSERT INTO usuarios (nome, email, nivel, ativo, auth_user_id)
                VALUES (:nome, :email, 'leitor', TRUE, :id)
                ON CONFLICT (auth_user_id) DO NOTHING
            """),
            {"nome": nome or "Usuário", "email": email, "id": user_id},
        )
        db.commit()
        usuario = db.execute(
            text("SELECT id, nome, email, nivel, ativo FROM usuarios WHERE auth_user_id = :id"),
            {"id": user_id},
        ).mappings().first()

    if not usuario or not usuario["ativo"]:
        raise HTTPException(status_code=403, detail="Perfil desativado ou não provisionado.")

    return {"user": dict(usuario), "access": usuario["nivel"] in {"editor", "admin"}}


@router.get("/api/dashboard")
def painel_dashboard(db: Session = Depends(get_admin_db)):
    row = db.execute(text("""
        SELECT COUNT(*) FILTER (WHERE TRUE) AS total,
               COUNT(*) FILTER (WHERE status = 'rascunho') AS revisao,
               COUNT(*) FILTER (WHERE status = 'publicado') AS publicados
        FROM artigos
    """)).mappings().one()

    noticias_row = db.execute(text("""
        SELECT COUNT(*) AS total,
               COUNT(*) FILTER (WHERE status = 'rascunho') AS revisao,
               COUNT(*) FILTER (WHERE status = 'publicado') AS publicados
        FROM noticias
    """)).mappings().one()

    return {
        "artigos": row["total"],
        "noticias": noticias_row["total"],
        "revisao": row["revisao"] + noticias_row["revisao"],
        "publicados": row["publicados"] + noticias_row["publicados"],
    }


@router.get("/api/categorias")
def painel_categorias(db: Session = Depends(get_admin_db)):
    rows = db.execute(text("SELECT nome FROM categorias WHERE ativo = TRUE ORDER BY nome")).fetchall()
    return [r[0] for r in rows]



@router.get("/api/radar/summary")
def radar_summary(db: Session = Depends(get_admin_db)):
    """Resumo real das tabelas do Radar Tech para o CRM."""
    updates = db.execute(text("""
        SELECT COUNT(*) AS total,
               COUNT(*) FILTER (WHERE status = 'aprovado') AS aprovados,
               COUNT(*) FILTER (WHERE status = 'rascunho') AS rascunhos,
               COUNT(*) FILTER (WHERE status = 'erro_verificacao') AS erros,
               COUNT(*) FILTER (WHERE status = 'rejeitado') AS rejeitados
        FROM public.radar_updates
    """)).mappings().one()
    signals = db.execute(text("SELECT COUNT(*) AS total FROM public.radar_signals")).mappings().one()
    publications = db.execute(text("""
        SELECT platform, status, COUNT(*) AS total
        FROM public.radar_social_publications
        GROUP BY platform, status
        ORDER BY platform, status
    """)).mappings().all()
    return {
        "updates": dict(updates),
        "signals": int(signals["total"]),
        "publications": [dict(row) for row in publications],
    }


@router.get("/api/radar/updates")
def radar_updates_list(
    status: str | None = Query(default=None, pattern="^(rascunho|aprovado|erro_verificacao|rejeitado)$"),
    topic: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_admin_db),
):
    rows = db.execute(text("""
        SELECT id, topic, title, resumo, descricao, categoria, classificacao,
               justificativa_editorial, evidencias, fontes, data_atualizacao,
               periodo_analisado, indicadores, limitacoes, verificacao_factual,
               status, created_at
        FROM public.radar_updates
        WHERE (:status IS NULL OR status = :status)
          AND (:topic IS NULL OR topic ILIKE '%' || :topic || '%')
        ORDER BY data_atualizacao DESC, id DESC
        LIMIT :limit OFFSET :offset
    """), {"status": status, "topic": topic, "limit": limit, "offset": offset}).mappings().all()
    return [dict(row) for row in rows]


@router.get("/api/radar/updates/{update_id}")
def radar_update_detail(update_id: int, db: Session = Depends(get_admin_db)):
    row = db.execute(text("""
        SELECT id, topic, title, resumo, descricao, categoria, classificacao,
               justificativa_editorial, evidencias, fontes, data_atualizacao,
               periodo_analisado, indicadores, limitacoes, verificacao_factual,
               status, created_at
        FROM public.radar_updates
        WHERE id = :id
    """), {"id": update_id}).mappings().first()
    if not row:
        raise HTTPException(status_code=404, detail="Atualização do Radar não encontrada.")
    return dict(row)


@router.get("/api/radar/signals")
def radar_signals_list(
    topic: str | None = Query(default=None, max_length=120),
    source_type: str | None = Query(default=None, max_length=40),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_admin_db),
):
    rows = db.execute(text("""
        SELECT id, topic, title, summary, source_type, source_name, source_url,
               external_id, observed_at, period_start, period_end, metrics, created_at
        FROM public.radar_signals
        WHERE (:topic IS NULL OR topic ILIKE '%' || :topic || '%')
          AND (:source_type IS NULL OR source_type = :source_type)
        ORDER BY observed_at DESC, id DESC
        LIMIT :limit OFFSET :offset
    """), {"topic": topic, "source_type": source_type, "limit": limit, "offset": offset}).mappings().all()
    return [dict(row) for row in rows]


@router.get("/api/radar/publications")
def radar_publications_list(
    platform: str | None = Query(default=None, pattern="^(linkedin|instagram|facebook)$"),
    status: str | None = Query(default=None, pattern="^(reserved|published|temporary_error|permanent_error)$"),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_admin_db),
):
    rows = db.execute(text("""
        SELECT p.id, p.radar_update_id, p.platform, p.status, p.external_id,
               p.external_url, p.attempts, p.correlation_id, p.error_message,
               p.created_at, p.published_at, p.updated_at, u.title, u.topic
        FROM public.radar_social_publications p
        JOIN public.radar_updates u ON u.id = p.radar_update_id
        WHERE (:platform IS NULL OR p.platform = :platform)
          AND (:status IS NULL OR p.status = :status)
        ORDER BY p.updated_at DESC, p.id DESC
        LIMIT :limit OFFSET :offset
    """), {"platform": platform, "status": status, "limit": limit, "offset": offset}).mappings().all()
    return [dict(row) for row in rows]


@router.get("/api/health")
def painel_health():
    if SessionLocal is None:
        return {"agente": "online", "api": "ok", "banco": "não configurado", "ia": "disponível", "github": "ok"}
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        banco = "ok"
    except Exception:
        banco = "erro"
    return {"agente": "online", "api": "ok", "banco": banco, "ia": "disponível", "github": "ok"}



