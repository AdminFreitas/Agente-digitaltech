"""
api.py — Endpoints HTTP unificados para o painel (artigos + notícias)

Contrato usado pelo painel (index.html / index_integration.js):
    GET    /api/conteudos?tipo=&status=&categoria=&tag=&search=&sort=
    GET    /api/conteudos/{id}          onde {id} = "artigo-<n>" ou "noticia-<n>"
    POST   /api/conteudos               body inclui "tipo": "artigo" | "noticia"
    PATCH  /api/conteudos/{id}
    DELETE /api/conteudos/{id}
    POST   /api/conteudos/{id}/publicar
    GET    /api/categorias
    GET    /api/dashboard
    GET    /api/health

Alterações nesta versão (rodada de integração com o painel):
  - Novo _normalizar_artigo_saida(): traduz uma linha crua da tabela
    `artigos` (conteudo_md, meta_title, meta_description, categoria_id)
    para o contrato que o painel consome (conteudo, seo_title,
    seo_description, categoria como nome). Sem isso, GET /api/conteudos/{id}
    devolvia campos com nomes que o formulário do painel não reconhece, e a
    edição parecia "perder" conteúdo/SEO/categoria.
  - Novo _payload_para_artigo_update(): espelha _payload_para_artigo(), mas
    para PATCH -- traduz o payload do painel (conteudo, categoria,
    seo_title, seo_description) para os nomes reais de coluna antes de
    chamar repo.atualizar(). Antes, esses campos batiam na allowlist de
    ArtigoRepository com o nome errado e eram descartados silenciosamente.
  - NOTA: repositories/noticia_repository.py não foi compartilhado nesta
    rodada. Se a tabela `noticias` tiver o mesmo padrão de colunas
    (conteudo_md, meta_title/meta_description, categoria_id), o mesmo
    problema provavelmente existe do lado de notícias -- confirme e, se for
    o caso, aplique o mesmo padrão de normalização/tradução lá.
"""
import os
import secrets
import requests
from urllib.parse import urlencode
from fastapi.responses import RedirectResponse
from dotenv import load_dotenv
from fastapi import FastAPI, Depends, HTTPException, Query, status, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import List, Optional, Literal
from sqlalchemy.orm import Session
from sqlalchemy import text
from config.database import get_db
from repositories.noticia_repository import NoticiaRepository
from repositories.artigo_repository import ArtigoRepository
from security.api_auth import validar_api_key

app = FastAPI(
    title="API do Agente DigitalTech",
    description="Interface unificada para artigos e notícias.",
    version="2.0.0"
)


@app.middleware("http")
async def proteger_operacoes_administrativas(request: Request, call_next):
    publico = request.url.path in {"/api/health", "/docs", "/openapi.json", "/redoc"}
    administrativo = request.url.path.startswith("/api/") or request.method in {"POST", "PUT", "PATCH", "DELETE"}
    if administrativo and not publico:
        permitido, codigo, motivo = validar_api_key(request.headers.get("X-API-Key"))
        if not permitido:
            return JSONResponse(status_code=codigo, content={"detail": motivo})
    return await call_next(request)

# --------------------------------------------------------------------------
# CORS — ajustar antes de ir para produção.
# "*" é aceitável rodando só em localhost durante o desenvolvimento.
# Quando publicar, troque pela URL real do painel, ex:
#   allow_origins=["https://digitaltech.digital"]
# --------------------------------------------------------------------------
_cors_origins = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "").split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-API-Key"],
)


# --------------------------------------------------------------------------
# ID composto: "artigo-12", "noticia-7"
# --------------------------------------------------------------------------
TIPOS_VALIDOS = ("artigo", "noticia")


def montar_id(tipo: str, id_interno: int) -> str:
    return f"{tipo}-{id_interno}"


def separar_id(composite_id: str) -> tuple[str, int]:
    partes = composite_id.split("-", 1)
    if len(partes) != 2 or partes[0] not in TIPOS_VALIDOS or not partes[1].isdigit():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"ID inválido: '{composite_id}'. Formato esperado: 'artigo-<numero>' ou 'noticia-<numero>'."
        )
    return partes[0], int(partes[1])


def repo_por_tipo(tipo: str, db: Session):
    if tipo == "artigo":
        return ArtigoRepository(db)
    if tipo == "noticia":
        return NoticiaRepository(db)
    raise HTTPException(status_code=400, detail=f"Tipo desconhecido: '{tipo}'.")


def _row_to_dict(row) -> dict:
    if hasattr(row, "_asdict"):
        return row._asdict()
    elif hasattr(row, "_mapping"):
        return dict(row._mapping)
    return dict(row)


def _normalizar_artigo_saida(d: dict, repo: ArtigoRepository) -> dict:
    """Traduz uma linha crua da tabela `artigos` para o contrato que o
    painel espera (mesmos nomes de campo usados em ConteudoCreateSchema).

    Só mexe nas chaves que efetivamente existirem em `d` -- por isso é
    seguro chamar tanto para o resultado de listar_todos() (que já vem só
    com titulo/resumo/categoria/etc., sem conteudo_md/meta_*) quanto para
    buscar_por_id() (SELECT * completo).
    """
    saida = dict(d)
    if "conteudo_md" in saida:
        saida["conteudo"] = saida.pop("conteudo_md")
    saida.pop("conteudo_html", None)
    if "meta_title" in saida:
        saida["seo_title"] = saida.pop("meta_title")
    if "meta_description" in saida:
        saida["seo_description"] = saida.pop("meta_description")
    if "categoria_id" in saida:
        categoria_id = saida.pop("categoria_id")
        saida["categoria"] = repo.buscar_categoria_nome(categoria_id) if categoria_id else None
    saida.setdefault("tags", [])  # artigos ainda não suportam tags (falta artigo_tags)
    return saida


# --------------------------------------------------------------------------
# Schemas
# --------------------------------------------------------------------------
class ConteudoCreateSchema(BaseModel):
    tipo: Literal["artigo", "noticia"]
    titulo: str = Field(..., max_length=300)
    slug: str = Field(..., max_length=320)
    resumo: str
    conteudo: str
    categoria: str
    status: Optional[str] = "rascunho"
    tags: Optional[List[str]] = []
    imagem_url: Optional[str] = None
    seo_title: Optional[str] = None
    seo_description: Optional[str] = None
    # Campos específicos de notícia (ignorados se tipo == "artigo")
    fonte: Optional[str] = ""
    url_fonte: Optional[str] = ""
    rss_guid: Optional[str] = None


class ConteudoUpdateSchema(BaseModel):
    titulo: Optional[str] = None
    slug: Optional[str] = None
    resumo: Optional[str] = None
    conteudo: Optional[str] = None
    categoria: Optional[str] = None
    status: Optional[str] = None
    tags: Optional[List[str]] = None
    imagem_url: Optional[str] = None
    seo_title: Optional[str] = None
    seo_description: Optional[str] = None


# --------------------------------------------------------------------------
# Health / Dashboard
# --------------------------------------------------------------------------
@app.get("/api/health", tags=["Infraestrutura"])
def health_check(db: Session = Depends(get_db)):
    banco_ok = "erro"
    try:
        db.execute(text("SELECT 1"))
        banco_ok = "ok"
    except Exception:
        banco_ok = "erro"

    return {
        "api": "ok",
        "banco": banco_ok,
        # "ia" não verificado aqui de propósito — checar Ollama custa tempo
        # a cada chamada de health. Se quiser, plugue services/llm_service.py.
        "ia": "não verificado",
    }


@app.get("/api/dashboard", tags=["Dashboard"])
def obter_dashboard(db: Session = Depends(get_db)):
    repo_artigos = ArtigoRepository(db)
    repo_noticias = NoticiaRepository(db)

    artigos = [_row_to_dict(a) for a in repo_artigos.listar_todos(limite=1000)]
    noticias = [_row_to_dict(n) for n in repo_noticias.listar_todos(limite=1000)]

    todos = artigos + noticias
    return {
        "artigos": len(artigos),
        "noticias": len(noticias),
        "revisao": len([x for x in todos if x.get("status") == "revisao"]),
        "publicados": len([x for x in todos if x.get("status") == "publicado"]),
    }


# --------------------------------------------------------------------------
# Categorias
# NOTA: assumindo tabela `categorias` (id, nome, slug, parent_id), com base
# no que você já tinha modelado no banco do blog. CONFIRME esse schema antes
# de subir — se o nome da tabela/colunas for diferente, ajuste a query.
#
# NOTA 2: este endpoint devolve os objetos completos {id,nome,slug,
# parent_id} de propósito (útil para outras telas). O painel (index_
# integration.js) é responsável por extrair só o `nome` para popular os
# <select> de categoria -- ver comentário lá.
# --------------------------------------------------------------------------
@app.get("/api/categorias", tags=["Categorias"])
def listar_categorias(db: Session = Depends(get_db)):
    try:
        resultado = db.execute(text("SELECT id, nome, slug, parent_id FROM categorias ORDER BY nome"))
        return [dict(r._mapping) for r in resultado]
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Não foi possível ler a tabela de categorias — confirme o schema. Erro original: {str(e)}"
        )


# --------------------------------------------------------------------------
# Conteúdo unificado
# --------------------------------------------------------------------------
@app.get("/api/conteudos", tags=["Conteúdo"])
def listar_conteudos(
    tipo: Optional[Literal["artigo", "noticia"]] = None,
    status_filtro: Optional[str] = Query(None, alias="status"),
    categoria: Optional[str] = None,
    tag: Optional[str] = None,
    search: Optional[str] = None,
    sort: Optional[str] = "recent",
    limite: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    # NOTA DE BOAS PRÁTICAS: os filtros abaixo rodam em Python, depois de
    # trazer até `limite` linhas de CADA tabela do banco. Funciona para o
    # volume atual do seu projeto, mas não escala — o próximo passo natural
    # é mover status/categoria/search para WHERE dentro dos repositories.
    tipos_a_buscar = [tipo] if tipo else list(TIPOS_VALIDOS)
    resultados = []
    for t in tipos_a_buscar:
        repo = repo_por_tipo(t, db)
        for item in repo.listar_todos(limite=limite):
            d = _row_to_dict(item)
            if t == "artigo":
                d = _normalizar_artigo_saida(d, repo)
            d.setdefault("created_at", d.get("criado_em") or d.get("data_publicacao"))
            d["id"] = montar_id(t, d["id"])
            d["tipo"] = t
            resultados.append(d)

    if status_filtro:
        resultados = [x for x in resultados if x.get("status") == status_filtro]
    if categoria:
        resultados = [x for x in resultados if x.get("categoria") == categoria]
    if tag:
        resultados = [x for x in resultados if tag in (x.get("tags") or [])]
    if search:
        s = search.lower()
        resultados = [
            x for x in resultados
            if s in (str(x.get("titulo", "")) + str(x.get("resumo", ""))).lower()
        ]

    if sort == "title":
        resultados.sort(key=lambda x: x.get("titulo") or "")
    elif sort == "status":
        resultados.sort(key=lambda x: x.get("status") or "")
    else:
        resultados.sort(key=lambda x: x.get("created_at") or "", reverse=(sort != "oldest"))

    return resultados


@app.get("/api/conteudos/{composite_id}", tags=["Conteúdo"])
def buscar_conteudo(composite_id: str, db: Session = Depends(get_db)):
    tipo, id_interno = separar_id(composite_id)
    repo = repo_por_tipo(tipo, db)
    item = repo.buscar_por_id(id_interno)
    if not item:
        raise HTTPException(status_code=404, detail=f"Conteúdo '{composite_id}' não encontrado.")
    d = _row_to_dict(item)
    if tipo == "artigo":
        d = _normalizar_artigo_saida(d, repo)
    d["id"] = composite_id
    d["tipo"] = tipo
    return d


def _payload_para_artigo(payload: ConteudoCreateSchema, repo: ArtigoRepository) -> dict:
    """Traduz o schema unificado para a assinatura real de ArtigoRepository.criar().

    Resolve nome de categoria -> categoria_id e renomeia os campos que
    divergem (conteudo -> conteudo_markdown, seo_* -> meta_*). `tags` não é
    enviado: a tabela `artigos` ainda não tem suporte a tags (falta
    `artigo_tags` -- item já conhecido nas pendências do projeto).
    """
    categoria_id = repo.buscar_categoria_id(payload.categoria)
    if categoria_id is None:
        raise HTTPException(
            status_code=400,
            detail=f"Categoria '{payload.categoria}' não encontrada na tabela `categorias`."
        )
    return {
        "slug": payload.slug,
        "titulo": payload.titulo,
        "categoria_id": categoria_id,
        "resumo": payload.resumo,
        "conteudo_markdown": payload.conteudo,
        "status": payload.status or "rascunho",
        "imagem_url": payload.imagem_url,
        "meta_title": payload.seo_title,
        "meta_description": payload.seo_description,
    }


def _payload_para_artigo_update(dados: dict, repo: ArtigoRepository) -> dict:
    """Espelha _payload_para_artigo(), mas para PATCH: traduz um payload
    parcial (nomes do ConteudoUpdateSchema) para os nomes reais de coluna
    de `artigos`, antes de chamar repo.atualizar(). Sem isso, `conteudo`,
    `categoria`, `seo_title` e `seo_description` batiam na allowlist de
    ArtigoRepository.atualizar() com o nome errado e eram descartados
    silenciosamente -- a edição "não salvava" esses campos.
    """
    traduzido = dict(dados)
    if "conteudo" in traduzido:
        traduzido["conteudo_md"] = traduzido.pop("conteudo")
    if "seo_title" in traduzido:
        traduzido["meta_title"] = traduzido.pop("seo_title")
    if "seo_description" in traduzido:
        traduzido["meta_description"] = traduzido.pop("seo_description")
    if "categoria" in traduzido:
        nome_categoria = traduzido.pop("categoria")
        if nome_categoria:
            categoria_id = repo.buscar_categoria_id(nome_categoria)
            if categoria_id is None:
                raise HTTPException(
                    status_code=400,
                    detail=f"Categoria '{nome_categoria}' não encontrada na tabela `categorias`."
                )
            traduzido["categoria_id"] = categoria_id
    traduzido.pop("tags", None)  # artigos ainda não suportam tags
    return traduzido


@app.post("/api/conteudos", status_code=status.HTTP_201_CREATED, tags=["Conteúdo"])
def criar_conteudo(payload: ConteudoCreateSchema, db: Session = Depends(get_db)):
    repo = repo_por_tipo(payload.tipo, db)

    if payload.tipo == "artigo":
        dados = _payload_para_artigo(payload, repo)
    else:
        dados = payload.model_dump(exclude={"tipo", "seo_title", "seo_description"})
        if dados.get("rss_guid") and repo.buscar_por_rss_guid(dados["rss_guid"]):
            raise HTTPException(status_code=409, detail="Já existe notícia com este rss_guid.")

    try:
        novo_id = repo.criar(**dados)
        return {"id": montar_id(payload.tipo, novo_id), "mensagem": "Conteúdo criado com sucesso."}
    except TypeError as e:
        raise HTTPException(
            status_code=500,
            detail=f"O payload não bate com a assinatura de {type(repo).__name__}.criar(): {str(e)}"
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao salvar conteúdo: {str(e)}")


@app.patch("/api/conteudos/{composite_id}", tags=["Conteúdo"])
def atualizar_conteudo(composite_id: str, payload: ConteudoUpdateSchema, db: Session = Depends(get_db)):
    tipo, id_interno = separar_id(composite_id)
    repo = repo_por_tipo(tipo, db)

    if not repo.buscar_por_id(id_interno):
        raise HTTPException(status_code=404, detail=f"Conteúdo '{composite_id}' não encontrado.")

    dados = payload.model_dump(exclude_unset=True)
    if not dados:
        raise HTTPException(status_code=400, detail="Nenhum campo fornecido para atualização.")

    if tipo == "artigo":
        dados = _payload_para_artigo_update(dados, repo)

    try:
        repo.atualizar(id_interno, dados)
        return {"id": composite_id, "mensagem": "Conteúdo atualizado com sucesso."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao atualizar conteúdo: {str(e)}")


@app.delete("/api/conteudos/{composite_id}", tags=["Conteúdo"])
def excluir_conteudo(composite_id: str, db: Session = Depends(get_db)):
    tipo, id_interno = separar_id(composite_id)
    repo = repo_por_tipo(tipo, db)

    if not repo.buscar_por_id(id_interno):
        raise HTTPException(status_code=404, detail=f"Conteúdo '{composite_id}' não encontrado.")

    try:
        repo.excluir(id_interno)
        return {"id": composite_id, "mensagem": "Conteúdo removido com sucesso."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao remover conteúdo: {str(e)}")


@app.post("/api/conteudos/{composite_id}/publicar", tags=["Conteúdo"])
def publicar_conteudo(composite_id: str, db: Session = Depends(get_db)):
    tipo, id_interno = separar_id(composite_id)
    repo = repo_por_tipo(tipo, db)

    if not repo.buscar_por_id(id_interno):
        raise HTTPException(status_code=404, detail=f"Conteúdo '{composite_id}' não encontrado.")

    try:
        repo.atualizar(id_interno, {"status": "publicado"})
        # TODO (fase seguinte): disparar publicação real no GitHub aqui,
        # reaproveitando services/github_service.py que você já tem.
        return {"id": composite_id, "mensagem": "Conteúdo publicado com sucesso."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao publicar conteúdo: {str(e)}")


# --------------------------------------------------------------------------
# Geração com IA — ainda NÃO implementado aqui de propósito.
# Você já tem pipeline/gerar_artigos.py e pipeline/gerar_noticias.py
# funcionando via linha de comando. O próximo passo é expor isso como rota
# assíncrona (BackgroundTasks do FastAPI), porque a geração leva minutos e
# uma requisição HTTP não deve ficar bloqueada esse tempo todo.
# Não escrevi isso agora para não inventar a assinatura dessas funções sem
# ver o conteúdo atual delas.
#
# IMPORTANTE: o index_integration.js do painel já chama
# POST /api/artigos/gerar e POST /api/noticias/gerar nos botões "Gerar
# Artigo"/"Gerar Notícia" da tela "Gerar com IA" -- essas rotas ainda não
# existem aqui, então esses dois botões específicos vão dar erro 404 até
# você implementá-las. O restante da integração (listar, criar, editar,
# excluir, publicar) não depende disso.
# --------------------------------------------------------------------------
