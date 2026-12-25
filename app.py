import logging
import os
import time
from threading import Lock
from datetime import datetime, date
from fastapi import FastAPI, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from starlette.middleware.sessions import SessionMiddleware
import secrets
import hmac
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import text
from pydantic import BaseModel, Field
from config.database import get_db, SessionLocal
from repositories.produto_repository import ProdutoRepository
from repositories.artigo_repository import ArtigoRepository
from repositories.noticia_repository import NoticiaRepository
from agents import publisher
from services.painel_publicacao_manual import publicar_manual
import re
import unicodedata
from uuid import UUID
from pipeline.gerar_artigos import gerar_e_processar_artigo
from pipeline.gerar_noticias import gerar_e_processar_noticia
from security.api_auth import validar_api_key
from radar.repository import RadarRepository
from messaging.router import router as messaging_router
from messaging.omnichannel import router as omnichannel_router
from crm_sales import router as sales_router

logger = logging.getLogger("digitaltech")
logging.basicConfig(level=logging.INFO)

# Evita consultas repetidas ao Neon para exibir o indicador de saúde do painel.
_PAINEL_HEALTH_CACHE_TTL = 300
_PAINEL_HEALTH_CACHE = {"checked_at": -1e12, "banco": "não verificado"}
_PAINEL_HEALTH_CACHE_LOCK = Lock()


def slugify(value: str) -> str:
    """Gera um slug a partir de um título. Mesma lógica do slugify() do front-end."""
    value = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode("ascii")
    value = value.lower().strip()
    value = re.sub(r"[^a-z0-9\s-]", "", value)
    value = re.sub(r"\s+", "-", value).strip("-")
    return value[:70]

app = FastAPI(
    title="DigitalTech — Agente ADS",
    description="API de produtos e agente de publicação de artigos — Michel Freitas",
    version="2.2.0"
)
app.include_router(messaging_router)
app.include_router(omnichannel_router)
app.include_router(sales_router)


def _validar_chave_webhook_lead(value: str | None) -> bool:
    """Valida exclusivamente a chave máquina-a-máquina do formulário público."""
    expected = os.getenv("LEADS_WEBHOOK_API_KEY", "").strip()
    supplied = (value or "").strip()
    return bool(expected and supplied and hmac.compare_digest(expected, supplied))


@app.middleware("http")
async def proteger_operacoes_administrativas(request: Request, call_next):
    path = request.url.path
    if path == "/api/central/webhooks/site/lead":
        if not os.getenv("LEADS_WEBHOOK_API_KEY", "").strip():
            return JSONResponse(status_code=503, content={"detail": "Webhook não configurado."})
        if not _validar_chave_webhook_lead(request.headers.get("X-API-Key")):
            return JSONResponse(status_code=401, content={"detail": "Credencial inválida."})
        request.state.lead_webhook_authenticated = True
        return await call_next(request)
    publico = path in {"/health", "/ready", "/docs", "/openapi.json", "/redoc", "/api/auth/login", "/api/auth/status", "/api/auth/logout", "/login"}
    administrativo = (
        path.startswith("/api/")
        or path == "/artigos" or path.startswith("/artigos/")
        or path == "/produtos" or path.startswith("/produtos/")
        or request.method in {"POST", "PUT", "PATCH", "DELETE"}
    )
    if path in {"/", "/painel"} and not request.session.get("admin_authenticated"):
        from fastapi.responses import RedirectResponse
        return RedirectResponse(url="/login", status_code=303)
    if administrativo and not publico and not request.session.get("admin_authenticated"):
        return JSONResponse(status_code=401, content={"detail": "Autenticação administrativa necessária."})
    return await call_next(request)



class SiteLeadWebhookInput(BaseModel):
    nome: str = Field(..., min_length=2, max_length=80)
    email: str = Field(..., min_length=5, max_length=254)
    telefone: str | None = Field(default=None, max_length=20)
    assunto: str = Field(..., min_length=2, max_length=120)
    mensagem: str = Field(..., min_length=5, max_length=2000)
    consentimento_contato: bool
    origem: str = Field(default="site", pattern="^(site|site_servicos)$")
    idempotency_key: UUID


@app.post("/api/central/webhooks/site/lead", status_code=202, tags=["Integrações"])
def receber_lead_site(payload: SiteLeadWebhookInput, request: Request, db: Session = Depends(get_db)):
    if not getattr(request.state, "lead_webhook_authenticated", False):
        raise HTTPException(status_code=401, detail="Credencial inválida.")
    nome = payload.nome.strip()
    email = payload.email.strip().lower()
    assunto = payload.assunto.strip()
    mensagem = payload.mensagem.strip()
    telefone = re.sub(r"[^0-9]", "", payload.telefone or "")
    if telefone and not re.fullmatch(r"[0-9]{10,15}", telefone):
        raise HTTPException(status_code=422, detail="Telefone inválido.")
    if not payload.consentimento_contato:
        raise HTTPException(status_code=422, detail="Consentimento obrigatório.")
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise HTTPException(status_code=422, detail="E-mail inválido.")
    if len(nome) < 2 or len(assunto) < 2 or len(mensagem) < 5:
        raise HTTPException(status_code=422, detail="Dados de contato inválidos.")
    try:
        inserted = db.execute(text("""
            INSERT INTO public.leads
              (nome, email, telefone, assunto, mensagem, origem, status, consentimento_contato, idempotency_key)
            VALUES
              (:nome, :email, :telefone, :assunto, :mensagem, :origem, 'novo', TRUE, CAST(:idempotency_key AS uuid))
            ON CONFLICT (idempotency_key) WHERE idempotency_key IS NOT NULL DO NOTHING
            RETURNING id
        """), {
            "nome": nome, "email": email, "telefone": telefone or None, "assunto": assunto,
            "mensagem": mensagem, "origem": payload.origem, "idempotency_key": str(payload.idempotency_key),
        }).scalar_one_or_none()
        if inserted is None:
            inserted = db.execute(text("""
                SELECT id FROM public.leads
                WHERE idempotency_key = CAST(:idempotency_key AS uuid)
            """), {"idempotency_key": str(payload.idempotency_key)}).scalar_one()
            duplicado = True
        else:
            duplicado = False
        db.commit()
        return {"ok": True, "id": inserted, "duplicado": duplicado}
    except Exception as exc:
        db.rollback()
        logger.error("Falha ao persistir lead recebido do site (%s)", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Não foi possível registrar o contato.") from exc


# Sessões assinadas no servidor; nunca expor segredo administrativo no JavaScript.
app.add_middleware(
    SessionMiddleware,
    secret_key=os.getenv("SESSION_SECRET") or secrets.token_urlsafe(48),
    session_cookie="digitaltech_admin",
    max_age=8 * 60 * 60,
    same_site="lax",
    https_only=True,
)

class ProdutoInput(BaseModel):
    nome: str = Field(..., min_length=2, max_length=100)
    descricao: str = Field(default="")
    preco: float = Field(..., gt=0)
    estoque: int = Field(..., ge=0)

class GerarArtigoInput(BaseModel):
    tema: str = Field(..., min_length=5, max_length=200, description="Tema do artigo a ser gerado")
    categoria: str = Field(default="Tecnologia", description="Categoria do artigo no blog")
    publicar_imediatamente: bool = Field(
        default=False,
        description="Se True, já publica no GitHub e marca como 'publicado'. Se False, entra como 'rascunho'."
    )

class GerarNoticiaInput(BaseModel):
    categoria: str = Field(default="Tecnologia", description="Categoria da notícia no blog")
    publicar_imediatamente: bool = Field(
        default=False,
        description="Se True, já publica no GitHub e marca como 'publicado'. Se False, entra como 'rascunho'."
    )

class AssinanteUpdateSchema(BaseModel):
    ativo: bool | None = None
    receber_email: bool | None = None
    receber_whatsapp: bool | None = None


class ComentarioModeracaoSchema(BaseModel):
    aprovado: bool


class ConfiguracaoCRMUpdateSchema(BaseModel):
    site_nome: str | None = Field(None, min_length=2, max_length=80)
    newsletter_ativa: bool | None = None
    double_optin: bool | None = None



class FinanceTransactionCreateSchema(BaseModel):
    tipo: str = Field(..., pattern="^(receita|despesa)$")
    descricao: str = Field(..., min_length=2, max_length=250)
    categoria: str = Field(..., min_length=2, max_length=80)
    valor: float = Field(..., gt=0)
    status: str = Field("confirmado", pattern="^(pendente|confirmado|cancelado)$")
    data_movimento: date | None = None
    origem: str | None = Field(None, max_length=120)
    observacoes: str | None = None


class FinanceTransactionUpdateSchema(BaseModel):
    tipo: str | None = Field(None, pattern="^(receita|despesa)$")
    descricao: str | None = Field(None, min_length=2, max_length=250)
    categoria: str | None = Field(None, min_length=2, max_length=80)
    valor: float | None = Field(None, gt=0)
    status: str | None = Field(None, pattern="^(pendente|confirmado|cancelado)$")
    data_movimento: date | None = None
    origem: str | None = Field(None, max_length=120)
    observacoes: str | None = None


class AffiliateOfferCreateSchema(BaseModel):
    nome: str = Field(..., min_length=2, max_length=200)
    plataforma: str = Field(..., pattern="^(Amazon|Shopee|Hotmart|Mercado Livre|Outra)$")
    url_destino: str = Field(..., min_length=10, max_length=2000)
    slug: str = Field(..., min_length=3, max_length=100, pattern="^[a-z0-9]+(?:-[a-z0-9]+)*$")
    tipo_comissao: str = Field(..., pattern="^(percentual|fixa)$")
    valor_comissao: float = Field(..., ge=0)
    observacoes: str | None = None


class AffiliateOfferUpdateSchema(BaseModel):
    nome: str | None = Field(None, min_length=2, max_length=200)
    plataforma: str | None = Field(None, pattern="^(Amazon|Shopee|Hotmart|Mercado Livre|Outra)$")
    url_destino: str | None = Field(None, min_length=10, max_length=2000)
    tipo_comissao: str | None = Field(None, pattern="^(percentual|fixa)$")
    valor_comissao: float | None = Field(None, ge=0)
    ativo: bool | None = None
    observacoes: str | None = None


class AffiliateConversionSchema(BaseModel):
    valor: float = Field(..., ge=0)
    referencia_externa: str | None = Field(None, max_length=160)

# =====================================================================
# API administrativa do Radar Tech — somente leitura
# =====================================================================

_RADAR_STATUS = {"rascunho", "aprovado", "erro_verificacao", "rejeitado"}
_RADAR_CLASSIFICATIONS = {
    "sinal_emergente", "tendencia_identificada", "tendencia_em_crescimento",
    "tendencia_consolidada", "hipotese_em_observacao", "evidencia_insuficiente",
}
_RADAR_PLATFORMS = {"linkedin", "instagram", "facebook"}
_RADAR_PUBLICATION_STATUS = {"reserved", "published", "temporary_error", "permanent_error"}


@app.get("/api/radar/signals", tags=["Radar Tech"])
def radar_listar_sinais(
    topic: str | None = Query(None, min_length=1, max_length=200),
    source_type: str | None = Query(None, min_length=1, max_length=40),
    desde: datetime | None = Query(None),
    ate: datetime | None = Query(None),
    limite: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    if desde and ate and desde >= ate:
        raise HTTPException(status_code=422, detail="'desde' deve ser anterior a 'ate'")
    items, total = RadarRepository(db).listar_sinais(
        topic=topic, source_type=source_type, desde=desde, ate=ate,
        limite=limite, offset=offset,
    )
    return {"items": items, "total": total, "limit": limite, "offset": offset}


@app.get("/api/radar/updates", tags=["Radar Tech"])
def radar_listar_atualizacoes(
    topic: str | None = Query(None, min_length=1, max_length=200),
    status: str | None = Query(None),
    classificacao: str | None = Query(None),
    desde: datetime | None = Query(None),
    ate: datetime | None = Query(None),
    limite: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    if status and status not in _RADAR_STATUS:
        raise HTTPException(status_code=422, detail="Status de atualização inválido")
    if classificacao and classificacao not in _RADAR_CLASSIFICATIONS:
        raise HTTPException(status_code=422, detail="Classificação inválida")
    if desde and ate and desde >= ate:
        raise HTTPException(status_code=422, detail="'desde' deve ser anterior a 'ate'")
    items, total = RadarRepository(db).listar_atualizacoes(
        topic=topic, status=status, classificacao=classificacao,
        desde=desde, ate=ate, limite=limite, offset=offset,
    )
    return {"items": items, "total": total, "limit": limite, "offset": offset}


@app.get("/api/radar/publications", tags=["Radar Tech"])
def radar_listar_publicacoes(
    radar_update_id: int | None = Query(None, ge=1),
    platform: str | None = Query(None),
    status: str | None = Query(None),
    limite: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    if platform and platform not in _RADAR_PLATFORMS:
        raise HTTPException(status_code=422, detail="Plataforma inválida")
    if status and status not in _RADAR_PUBLICATION_STATUS:
        raise HTTPException(status_code=422, detail="Status de publicação inválido")
    items, total = RadarRepository(db).listar_publicacoes(
        radar_update_id=radar_update_id, platform=platform, status=status,
        limite=limite, offset=offset,
    )
    return {"items": items, "total": total, "limit": limite, "offset": offset}


@app.get("/api/radar/summary", tags=["Radar Tech"])
def radar_resumo(db: Session = Depends(get_db)):
    return RadarRepository(db).resumo()




# ---------------------------------------------------------------------
# CRM: visões operacionais de redes sociais e módulos de gestão
# ---------------------------------------------------------------------


# ---------------------------------------------------------------------
# CRM: leitores, comentários, logs, usuários e configurações
# ---------------------------------------------------------------------
@app.get("/api/management/subscribers", tags=["Leitores"])
def management_listar_assinantes(limite: int = Query(200, ge=1, le=500), db: Session = Depends(get_db)):
    rows = db.execute(text("""
        SELECT id, nome, email, telefone, receber_email, receber_whatsapp,
               ativo, origem, confirmado, criado_em, atualizado_em
        FROM assinantes ORDER BY criado_em DESC, id DESC LIMIT :limite
    """), {"limite": limite}).mappings().all()
    return [dict(row) for row in rows]


@app.patch("/api/management/subscribers/{assinante_id}", tags=["Leitores"])
def management_atualizar_assinante(assinante_id: int, dados: AssinanteUpdateSchema, db: Session = Depends(get_db)):
    campos = dados.model_dump(exclude_none=True)
    if not campos:
        raise HTTPException(status_code=400, detail="Informe ao menos um campo para atualizar.")
    sets = ", ".join(f"{campo} = :{campo}" for campo in campos)
    row = db.execute(text(f"UPDATE assinantes SET {sets}, atualizado_em = NOW() WHERE id = :id RETURNING id"),
                     {**campos, "id": assinante_id}).first()
    if not row:
        raise HTTPException(status_code=404, detail="Assinante não encontrado.")
    db.commit()
    return {"ok": True, "id": assinante_id}


@app.get("/api/management/comments", tags=["Comentários"])
def management_listar_comentarios(limite: int = Query(200, ge=1, le=500), db: Session = Depends(get_db)):
    rows = db.execute(text("""
        SELECT c.id, c.noticia_id, n.titulo AS noticia_titulo, c.nome, c.email,
               c.conteudo, c.aprovado, c.criado_em
        FROM comentarios c JOIN noticias n ON n.id = c.noticia_id
        ORDER BY c.criado_em DESC, c.id DESC LIMIT :limite
    """), {"limite": limite}).mappings().all()
    return [dict(row) for row in rows]


@app.patch("/api/management/comments/{comentario_id}", tags=["Comentários"])
def management_moderar_comentario(comentario_id: int, dados: ComentarioModeracaoSchema, db: Session = Depends(get_db)):
    row = db.execute(text("""
        UPDATE comentarios SET aprovado = :aprovado
        WHERE id = :id RETURNING id, aprovado
    """), {"id": comentario_id, "aprovado": dados.aprovado}).mappings().first()
    if not row:
        raise HTTPException(status_code=404, detail="Comentário não encontrado.")
    db.commit()
    return dict(row)


@app.delete("/api/management/comments/{comentario_id}", tags=["Comentários"])
def management_excluir_comentario(comentario_id: int, db: Session = Depends(get_db)):
    row = db.execute(text("DELETE FROM comentarios WHERE id = :id RETURNING id"), {"id": comentario_id}).first()
    if not row:
        raise HTTPException(status_code=404, detail="Comentário não encontrado.")
    db.commit()
    return {"ok": True, "id": comentario_id}


@app.get("/api/management/logs", tags=["Logs"])
def management_listar_logs(limite: int = Query(100, ge=1, le=500), db: Session = Depends(get_db)):
    rows = db.execute(text("""
        SELECT id, usuario_id, acao, detalhes, criado_em
        FROM logs ORDER BY criado_em DESC, id DESC LIMIT :limite
    """), {"limite": limite}).mappings().all()
    return [dict(row) for row in rows]


@app.get("/api/management/users", tags=["Usuários"])
def management_listar_usuarios(db: Session = Depends(get_db)):
    rows = db.execute(text("""
        SELECT id, nome, email, nivel, ativo, ultimo_login, criado_em
        FROM usuarios ORDER BY criado_em DESC, id DESC
    """)).mappings().all()
    return [dict(row) for row in rows]


@app.get("/api/management/settings", tags=["Configurações"])
def management_obter_configuracoes(db: Session = Depends(get_db)):
    rows = db.execute(text("""
        SELECT chave, valor, descricao, atualizado_em
        FROM configuracoes WHERE chave IN ('site_nome','newsletter_ativa','double_optin')
        ORDER BY chave
    """)).mappings().all()
    return [dict(row) for row in rows]


@app.patch("/api/management/settings", tags=["Configurações"])
def management_atualizar_configuracoes(dados: ConfiguracaoCRMUpdateSchema, db: Session = Depends(get_db)):
    valores = dados.model_dump(exclude_none=True)
    if not valores:
        raise HTTPException(status_code=400, detail="Nenhuma configuração informada.")
    for chave, valor in valores.items():
        valor_texto = str(valor).lower() if isinstance(valor, bool) else str(valor).strip()
        db.execute(text("""
            INSERT INTO configuracoes (chave, valor, descricao, atualizado_em)
            VALUES (:chave, :valor, :descricao, NOW())
            ON CONFLICT (chave) DO UPDATE
            SET valor = EXCLUDED.valor, atualizado_em = NOW()
        """), {"chave": chave, "valor": valor_texto, "descricao": "Configuração administrativa do CRM"})
    db.commit()
    return {"ok": True, "atualizadas": sorted(valores.keys())}



# ---------------------------------------------------------------------
# CRM: Financeiro e Vendas/Afiliados — persistência própria
# ---------------------------------------------------------------------
@app.get("/api/management/finance", tags=["Financeiro"])
def management_finance_list(db: Session = Depends(get_db)):
    summary = db.execute(text("""
        SELECT
          COALESCE(SUM(valor) FILTER (WHERE tipo='receita' AND status='confirmado'),0) AS receitas_confirmadas,
          COALESCE(SUM(valor) FILTER (WHERE tipo='despesa' AND status='confirmado'),0) AS despesas_confirmadas,
          COALESCE(SUM(valor) FILTER (WHERE status='pendente'),0) AS pendentes,
          COUNT(*) AS lancamentos
        FROM crm_finance_transactions
    """)).mappings().one()
    rows = db.execute(text("""
        SELECT id, tipo, descricao, categoria, valor, status, data_movimento,
               origem, observacoes, criado_em, atualizado_em
        FROM crm_finance_transactions
        ORDER BY data_movimento DESC, id DESC LIMIT 200
    """)).mappings().all()
    return {"summary": dict(summary), "items": [dict(row) for row in rows]}


@app.post("/api/management/finance", status_code=201, tags=["Financeiro"])
def management_finance_create(dados: FinanceTransactionCreateSchema, db: Session = Depends(get_db)):
    row = db.execute(text("""
        INSERT INTO crm_finance_transactions
          (tipo, descricao, categoria, valor, status, data_movimento, origem, observacoes)
        VALUES (:tipo, :descricao, :categoria, :valor, :status,
                COALESCE(:data_movimento, CURRENT_DATE), :origem, :observacoes)
        RETURNING id
    """), dados.model_dump()).mappings().one()
    db.commit()
    return {"ok": True, "id": row["id"]}


@app.patch("/api/management/finance/{transaction_id}", tags=["Financeiro"])
def management_finance_update(transaction_id: int, dados: FinanceTransactionUpdateSchema, db: Session = Depends(get_db)):
    campos = dados.model_dump(exclude_none=True)
    if not campos:
        raise HTTPException(status_code=400, detail="Nenhum campo informado.")
    sets = ", ".join(f"{key} = :{key}" for key in campos)
    row = db.execute(text(f"""
        UPDATE crm_finance_transactions SET {sets}, atualizado_em=NOW()
        WHERE id=:id RETURNING id
    """), {**campos, "id": transaction_id}).first()
    if not row:
        raise HTTPException(status_code=404, detail="Lançamento não encontrado.")
    db.commit()
    return {"ok": True, "id": transaction_id}


@app.delete("/api/management/finance/{transaction_id}", tags=["Financeiro"])
def management_finance_delete(transaction_id: int, db: Session = Depends(get_db)):
    row = db.execute(text("DELETE FROM crm_finance_transactions WHERE id=:id RETURNING id"), {"id": transaction_id}).first()
    if not row:
        raise HTTPException(status_code=404, detail="Lançamento não encontrado.")
    db.commit()
    return {"ok": True, "id": transaction_id}


@app.get("/api/management/affiliates", tags=["Afiliados"])
def management_affiliates_list(db: Session = Depends(get_db)):
    rows = db.execute(text("""
        SELECT o.id, o.nome, o.plataforma, o.url_destino, o.slug,
               o.tipo_comissao, o.valor_comissao, o.ativo, o.observacoes,
               o.criado_em,
               COUNT(e.id) FILTER (WHERE e.tipo='clique') AS cliques,
               COUNT(e.id) FILTER (WHERE e.tipo='conversao') AS conversoes,
               COALESCE(SUM(e.valor) FILTER (WHERE e.tipo='conversao'),0) AS valor_convertido
        FROM crm_affiliate_offers o
        LEFT JOIN crm_affiliate_events e ON e.oferta_id=o.id
        GROUP BY o.id
        ORDER BY o.criado_em DESC, o.id DESC
    """)).mappings().all()
    return {"items": [dict(row) for row in rows]}


@app.post("/api/management/affiliates", status_code=201, tags=["Afiliados"])
def management_affiliates_create(dados: AffiliateOfferCreateSchema, db: Session = Depends(get_db)):
    if not dados.url_destino.startswith("https://"):
        raise HTTPException(status_code=422, detail="A URL de destino deve usar HTTPS.")
    try:
        row = db.execute(text("""
            INSERT INTO crm_affiliate_offers
              (nome, plataforma, url_destino, slug, tipo_comissao, valor_comissao, observacoes)
            VALUES (:nome, :plataforma, :url_destino, :slug, :tipo_comissao, :valor_comissao, :observacoes)
            RETURNING id
        """), dados.model_dump()).mappings().one()
        db.commit()
        return {"ok": True, "id": row["id"]}
    except Exception as exc:
        db.rollback()
        if "unique" in str(exc).lower():
            raise HTTPException(status_code=409, detail="Este slug já está cadastrado.") from exc
        raise


@app.patch("/api/management/affiliates/{offer_id}", tags=["Afiliados"])
def management_affiliates_update(offer_id: int, dados: AffiliateOfferUpdateSchema, db: Session = Depends(get_db)):
    campos = dados.model_dump(exclude_none=True)
    if not campos:
        raise HTTPException(status_code=400, detail="Nenhum campo informado.")
    if "url_destino" in campos and not campos["url_destino"].startswith("https://"):
        raise HTTPException(status_code=422, detail="A URL de destino deve usar HTTPS.")
    sets = ", ".join(f"{key} = :{key}" for key in campos)
    row = db.execute(text(f"""
        UPDATE crm_affiliate_offers SET {sets}, atualizado_em=NOW()
        WHERE id=:id RETURNING id
    """), {**campos, "id": offer_id}).first()
    if not row:
        raise HTTPException(status_code=404, detail="Oferta não encontrada.")
    db.commit()
    return {"ok": True, "id": offer_id}


@app.post("/api/management/affiliates/{offer_id}/conversion", status_code=201, tags=["Afiliados"])
def management_affiliates_conversion(offer_id: int, dados: AffiliateConversionSchema, db: Session = Depends(get_db)):
    exists = db.execute(text("SELECT id FROM crm_affiliate_offers WHERE id=:id"), {"id": offer_id}).first()
    if not exists:
        raise HTTPException(status_code=404, detail="Oferta não encontrada.")
    row = db.execute(text("""
        INSERT INTO crm_affiliate_events (oferta_id, tipo, valor, referencia_externa)
        VALUES (:id, 'conversao', :valor, :referencia)
        RETURNING id
    """), {"id": offer_id, "valor": dados.valor, "referencia": dados.referencia_externa}).mappings().one()
    db.commit()
    return {"ok": True, "event_id": row["id"]}


@app.get("/r/{slug}", include_in_schema=False)
def affiliate_redirect(slug: str, db: Session = Depends(get_db)):
    from fastapi.responses import RedirectResponse
    offer = db.execute(text("""
        SELECT id, url_destino FROM crm_affiliate_offers
        WHERE slug=:slug AND ativo=TRUE
    """), {"slug": slug}).mappings().first()
    if not offer:
        raise HTTPException(status_code=404, detail="Link de afiliado não encontrado ou inativo.")
    db.execute(text("""
        INSERT INTO crm_affiliate_events (oferta_id, tipo, valor)
        VALUES (:id, 'clique', 0)
    """), {"id": offer["id"]})
    db.commit()
    return RedirectResponse(url=offer["url_destino"], status_code=302)

@app.get("/api/social/overview", tags=["Redes sociais"])
def social_overview(db: Session = Depends(get_db)):
    redes = db.execute(text("""
        SELECT sr.codigo, sr.ativa, sr.teto_diario, sr.motivo_pausa,
               COUNT(sp.id) AS total_publicacoes,
               COUNT(sp.id) FILTER (WHERE sp.estado = 'publicado') AS publicadas,
               COUNT(sp.id) FILTER (WHERE sp.estado IN ('erro_temporario','erro_permanente','requer_conferencia')) AS com_problema,
               MAX(sp.publicado_em) AS ultima_publicacao
        FROM social_redes sr
        LEFT JOIN social_publicacoes sp ON sp.rede_id = sr.id
        GROUP BY sr.id
        ORDER BY sr.codigo
    """)).mappings().all()
    radar = db.execute(text("""
        SELECT platform, COUNT(*) AS total,
               COUNT(*) FILTER (WHERE status = 'published') AS publicadas,
               COUNT(*) FILTER (WHERE status IN ('temporary_error','permanent_error')) AS com_erro,
               MAX(published_at) AS ultima_publicacao
        FROM radar_social_publications GROUP BY platform ORDER BY platform
    """)).mappings().all()
    publicacoes = db.execute(text("""
        SELECT sp.id, sp.estado AS status, sp.texto, sp.url_post,
               sp.publicado_em, sp.criado_em, sr.codigo AS plataforma,
               a.id AS artigo_id, a.titulo
        FROM social_publicacoes sp
        JOIN social_redes sr ON sr.id = sp.rede_id
        JOIN artigos a ON a.id = sp.artigo_id
        ORDER BY sp.criado_em DESC, sp.id DESC LIMIT 30
    """)).mappings().all()
    return {
        "article_networks": [dict(row) for row in redes],
        "radar_channels": [dict(row) for row in radar],
        "article_publications": [dict(row) for row in publicacoes],
    }


@app.post("/api/social/linkedin/publish/{artigo_id}", tags=["Redes sociais"])
def social_publicar_linkedin(artigo_id: int):
    """Publica um único artigo selecionado após ação explícita do administrador."""
    try:
        from social.social_service import publicar_artigo_linkedin
        return publicar_artigo_linkedin(artigo_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Falha na publicação manual do LinkedIn")
        raise HTTPException(status_code=502, detail="Não foi possível concluir a publicação no LinkedIn.") from exc


@app.get("/api/management/overview", tags=["Módulos de gestão"])
def management_overview(db: Session = Depends(get_db)):
    """Resumo consolidado usando somente tabelas existentes no Neon de produção."""
    row = db.execute(text("""
        SELECT
          (SELECT COUNT(*) FROM assinantes) AS assinantes,
          (SELECT COUNT(*) FROM comentarios) AS comentarios,
          (SELECT COUNT(*) FROM analytics) AS eventos_analytics,
          (SELECT COUNT(*) FROM logs) AS logs,
          (SELECT COUNT(*) FROM usuarios) AS usuarios,
          (SELECT COUNT(*) FROM configuracoes) AS configuracoes,
          (SELECT COUNT(*) FROM crm_finance_transactions) AS lancamentos_financeiros,
          (SELECT COUNT(*) FROM crm_affiliate_offers) AS ofertas_afiliados,
          (SELECT COUNT(*) FROM crm_affiliate_events) AS eventos_afiliados,
          (SELECT COUNT(*) FROM radar_signals) AS sinais_radar,
          (SELECT COUNT(*) FROM radar_updates) AS atualizacoes_radar,
          (SELECT COUNT(*) FROM social_publicacoes) AS publicacoes_sociais,
          (SELECT COUNT(*) FROM radar_social_publications) AS publicacoes_radar_sociais,
          (SELECT COUNT(*) FROM crm_contacts) AS contatos,
          (SELECT COUNT(*) FROM crm_conversations) AS conversas,
          (SELECT COUNT(*) FROM crm_messages) AS mensagens,
          (SELECT COUNT(*) FROM crm_email_campaigns) AS campanhas_email,
          (SELECT COUNT(*) FROM crm_whatsapp_campaigns) AS campanhas_whatsapp,
          (SELECT COUNT(*) FROM crm_companies) AS empresas,
          (SELECT COUNT(*) FROM crm_opportunities) AS oportunidades,
          (SELECT COUNT(*) FROM crm_opportunities WHERE status='open') AS oportunidades_abertas,
          (SELECT COUNT(*) FROM crm_sales_tasks WHERE status='open') AS tarefas_comerciais_abertas
    """)).mappings().one()
    return dict(row)


class AdminLoginInput(BaseModel):
    username: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=1, max_length=512)


@app.post("/api/auth/login", tags=["Autenticação"])
def admin_login(payload: AdminLoginInput, request: Request):
    username = os.getenv("ADMIN_USERNAME", "")
    password = os.getenv("ADMIN_PASSWORD", "")
    secret = os.getenv("SESSION_SECRET", "")
    if not username or not password or len(secret) < 32:
        raise HTTPException(status_code=503, detail="Autenticação não configurada no servidor. Configure ADMIN_USERNAME, ADMIN_PASSWORD e SESSION_SECRET.")
    if not hmac.compare_digest(payload.username, username) or not hmac.compare_digest(payload.password, password):
        raise HTTPException(status_code=401, detail="Usuário ou senha inválidos.")
    request.session.clear()
    request.session["admin_authenticated"] = True
    request.session["admin_username"] = username
    return {"authenticated": True}


@app.get("/api/auth/status", tags=["Autenticação"])
def admin_status(request: Request):
    return {"authenticated": bool(request.session.get("admin_authenticated"))}


@app.post("/api/auth/logout", tags=["Autenticação"])
def admin_logout(request: Request):
    request.session.clear()
    return {"authenticated": False}

@app.get("/login", include_in_schema=False)
def admin_login_page():
    from fastapi.responses import FileResponse
    return FileResponse(os.path.join(_PANEL_STATIC_DIR, "login.html"))


@app.get("/health", tags=["Sistema"])
def health_check():
    """Liveness do Render: confirma apenas que o processo HTTP está respondendo."""
    return {
        "status": "ok",
        "database": "not_checked",
        "versao": "2.2.0",
        "projeto": "DigitalTech ADS",
    }


@app.get("/ready", tags=["Sistema"])
def readiness_check(db: Session = Depends(get_db)):
    """Readiness sob demanda: verifica o PostgreSQL sem ser chamada pelo Render em loop."""
    try:
        db.execute(text("SELECT 1"))
        return {
            "status": "ready",
            "database": "ok",
            "versao": "2.2.0",
            "projeto": "DigitalTech ADS",
        }
    except Exception:
        logger.exception("Readiness check: falha na conexão com o Neon")
        return JSONResponse(
            status_code=503,
            content={
                "status": "not_ready",
                "database": "unavailable",
                "versao": "2.2.0",
                "projeto": "DigitalTech ADS",
            },
        )

@app.get("/produtos", tags=["Produtos"])
def listar_produtos(db: Session = Depends(get_db)):
    repo = ProdutoRepository(db)
    return {"produtos": [dict(p._mapping) for p in repo.listar_todos()]}

@app.get("/produtos/{produto_id}", tags=["Produtos"])
def buscar_produto(produto_id: int, db: Session = Depends(get_db)):
    repo = ProdutoRepository(db)
    produto = repo.buscar_por_id(produto_id)
    if not produto:
        raise HTTPException(status_code=404, detail="Produto não encontrado")
    return dict(produto._mapping)

@app.post("/produtos", status_code=201, tags=["Produtos"])
def criar_produto(dados: ProdutoInput, db: Session = Depends(get_db)):
    repo = ProdutoRepository(db)
    repo.criar(dados.nome, dados.descricao, dados.preco, dados.estoque)
    return {"mensagem": "Produto criado com sucesso"}

@app.put("/produtos/{produto_id}", tags=["Produtos"])
def atualizar_produto(produto_id: int, dados: ProdutoInput, db: Session = Depends(get_db)):
    repo = ProdutoRepository(db)
    if not repo.buscar_por_id(produto_id):
        raise HTTPException(status_code=404, detail="Produto não encontrado")
    repo.atualizar(produto_id, dados.nome, dados.descricao, dados.preco, dados.estoque)
    return {"mensagem": "Produto atualizado com sucesso"}

@app.delete("/produtos/{produto_id}", tags=["Produtos"])
def deletar_produto(produto_id: int, db: Session = Depends(get_db)):
    repo = ProdutoRepository(db)
    if not repo.buscar_por_id(produto_id):
        raise HTTPException(status_code=404, detail="Produto não encontrado")
    repo.deletar(produto_id)
    return {"mensagem": "Produto desativado com sucesso"}

@app.post("/artigos/gerar", status_code=201, tags=["Agente de Artigos"])
def gerar_e_salvar_artigo(dados: GerarArtigoInput, db: Session = Depends(get_db)):
    """
    Roda a cadeia completa (pesquisador → editor → revisor → imagem →
    seo → publisher) e salva no Neon como 'rascunho'. Se
    publicar_imediatamente=True, também publica no GitHub em seguida.
    """
    try:
        resultado = gerar_e_processar_artigo(
            tema=dados.tema,
            categoria=dados.categoria,
            publicar_imediatamente=dados.publicar_imediatamente,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Falha ao gerar artigo")
        raise HTTPException(status_code=502, detail="Erro ao gerar artigo.") from exc

    resultado["mensagem"] = "Artigo gerado e salvo no banco Neon com sucesso."
    return resultado

@app.post("/artigos/publicar/{artigo_id}", tags=["Agente de Artigos"])
def publicar_artigo_existente(artigo_id: int, db: Session = Depends(get_db)):
    """Publica no GitHub e muda o status de um artigo salvo como 'rascunho' para 'publicado'."""
    repo = ArtigoRepository(db)
    artigo = repo.buscar_por_id(artigo_id)
    if not artigo:
        raise HTTPException(status_code=404, detail="Artigo não encontrado")
    if artigo.status == "publicado":
        raise HTTPException(status_code=409, detail="Artigo já está publicado")

    try:
        resultado = publisher.publicar(db, artigo_id)
    except Exception as exc:
        logger.exception("Falha ao publicar no GitHub")
        raise HTTPException(status_code=502, detail="Erro ao publicar no GitHub.") from exc

    resultado["mensagem"] = "Artigo publicado com sucesso."
    return resultado

@app.post("/noticias/gerar", status_code=201, tags=["Agente de Notícias"])
def gerar_e_salvar_noticia(dados: GerarNoticiaInput):
    """
    Busca notícias recentes via RSS e roda a cadeia completa
    (editor → revisor → imagem → seo → publisher) para a primeira
    notícia ainda não publicada. Publicar depois usa o mesmo
    /artigos/publicar/{id} — notícias ficam na mesma tabela `artigos`.
    """
    try:
        resultado = gerar_e_processar_noticia(
            categoria=dados.categoria,
            publicar_imediatamente=dados.publicar_imediatamente,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Falha ao gerar notícia")
        raise HTTPException(status_code=502, detail="Erro ao gerar notícia.") from exc

    resultado["mensagem"] = "Notícia gerada e salva no banco Neon com sucesso."
    return resultado

@app.get("/artigos", tags=["Agente de Artigos"])
def listar_artigos(db: Session = Depends(get_db)):
    repo = ArtigoRepository(db)
    artigos = repo.listar_todos()
    return {
        "artigos": [
            {
                "id": a.id, "slug": a.slug, "titulo": a.titulo,
                "categoria": a.categoria, "status": a.status,
                "data_publicacao": str(a.data_publicacao) if a.data_publicacao else None,
            }
            for a in artigos
        ]
    }

@app.get("/artigos/{artigo_id}", tags=["Agente de Artigos"])
def buscar_artigo(artigo_id: int, db: Session = Depends(get_db)):
    repo = ArtigoRepository(db)
    artigo = repo.buscar_por_id(artigo_id)
    if not artigo:
        raise HTTPException(status_code=404, detail="Artigo não encontrado")
    return dict(artigo._mapping)


# =====================================================================
# API do painel administrativo — usa a mesma base PostgreSQL do agente
# =====================================================================

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in os.getenv("CORS_ORIGINS", "").split(",") if origin.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_PANEL_STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")

class PainelConteudoCreate(BaseModel):
    tipo: str = Field(default="artigo", pattern="^(artigo|noticia)$")
    titulo: str = Field(..., min_length=1, max_length=300)
    slug: str | None = None
    resumo: str = ""
    conteudo: str = ""
    categoria: str = "Tecnologia"
    tags: list[str] = Field(default_factory=list)
    status: str = "rascunho"
    imagem_url: str | None = None
    meta_title: str | None = None
    meta_description: str | None = None

class PainelConteudoUpdate(BaseModel):
    tags: list[str] | None = None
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
    tema: str | None = Field(None, max_length=200)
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


def _painel_tags(db: Session, tipo: str, ref_id: int) -> list[str]:
    tabela = "artigo_tags" if tipo == "artigo" else "noticia_tags"
    coluna = "artigo_id" if tipo == "artigo" else "noticia_id"
    rows = db.execute(text(f"SELECT t.nome FROM {tabela} r JOIN tags t ON t.id=r.tag_id WHERE r.{coluna}=:id ORDER BY t.nome"), {"id": ref_id}).fetchall()
    return [row[0] for row in rows]


def _sincronizar_tags(db: Session, tipo: str, ref_id: int, nomes: list[str] | None) -> list[str]:
    tabela = "artigo_tags" if tipo == "artigo" else "noticia_tags"
    coluna = "artigo_id" if tipo == "artigo" else "noticia_id"
    limpas = []
    for nome in nomes or []:
        nome = str(nome or "").strip()[:80]
        if nome and nome.casefold() not in {x.casefold() for x in limpas}:
            limpas.append(nome)
    db.execute(text(f"DELETE FROM {tabela} WHERE {coluna}=:id"), {"id": ref_id})
    for nome in limpas:
        slug = slugify(nome)
        if not slug:
            continue
        tag_id = db.execute(text("INSERT INTO tags (nome,slug) VALUES (:nome,:slug) ON CONFLICT (slug) DO UPDATE SET nome=EXCLUDED.nome RETURNING id"), {"nome": nome, "slug": slug}).scalar()
        db.execute(text(f"INSERT INTO {tabela} ({coluna},tag_id) VALUES (:id,:tag_id) ON CONFLICT DO NOTHING"), {"id": ref_id, "tag_id": tag_id})
    db.commit()
    return limpas


def _painel_row(row, tipo: str, db: Session | None = None) -> dict:
    """Formata uma linha do painel com tags persistidas."""
    data = dict(row._mapping if hasattr(row, "_mapping") else row)
    return {
        "id": f"{tipo}:{data.get('id')}",
        "tipo": tipo,
        "titulo": data.get("titulo") or "",
        "slug": data.get("slug") or "",
        "resumo": data.get("resumo") or "",
        "conteudo": data.get("conteudo_md") or data.get("conteudo") or "",
        "categoria": data.get("categoria") or "Tecnologia",
        "categoria_slug": data.get("categoria_slug"),
        "categoria_pai": data.get("categoria_pai"),
        "status": _painel_status(data.get("status")),
        "tags": _painel_tags(db, tipo, int(data["id"])) if db is not None else [],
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
               a.criado_em, a.atualizado_em, c.nome AS categoria,
               c.slug AS categoria_slug, p.nome AS categoria_pai
        FROM artigos a
        LEFT JOIN categorias c ON c.id = a.categoria_id
        LEFT JOIN categorias p ON p.id = c.parent_id
    """
    params = {"limite": limite}
    if artigo_id is not None:
        sql += " WHERE a.id = :id"
        params["id"] = artigo_id
    sql += " ORDER BY a.criado_em DESC LIMIT :limite"
    return db.execute(text(sql), params).fetchall()


@app.get("/api/conteudos")
def painel_listar_conteudos(
    tipo: str | None = Query(None),
    status: str | None = Query(None),
    categoria: str | None = Query(None),
    tag: str | None = Query(None),
    search: str | None = Query(None),
    sort: str = Query("recent"),
    limite: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0, le=10000),
    db: Session = Depends(get_db),
):
    # Busca até o fim da página solicitada em cada origem, combina e ordena
    # antes de aplicar o offset global para não perder artigos/notícias intercalados.
    fetch_limit = limite + offset
    items = [_painel_row(r, "artigo", db) for r in _painel_query_artigos(db, limite=fetch_limit)]
    if tipo != "artigo":
        noticia_repo = NoticiaRepository(db)
        items += [_painel_row(r, "noticia", db) for r in noticia_repo.listar_todos(limite=fetch_limit)]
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
    return items[offset:offset + limite]


@app.get("/api/conteudos/{id}")
def painel_obter_conteudo(id: str, db: Session = Depends(get_db)):
    tipo, ref_id = _parse_ref(id)
    if tipo == "noticia":
        row = db.execute(text("""
            SELECT n.*, c.nome AS categoria, c.slug AS categoria_slug, p.nome AS categoria_pai
            FROM noticias n
            LEFT JOIN categorias c ON c.id = n.categoria_id
            LEFT JOIN categorias p ON p.id = c.parent_id
            WHERE n.id = :id
        """), {"id": ref_id}).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Conteúdo não encontrado")
        return _painel_row(row, "noticia", db)
    rows = _painel_query_artigos(db, artigo_id=ref_id, limite=1)
    if not rows:
        raise HTTPException(status_code=404, detail="Conteúdo não encontrado")
    return _painel_row(rows[0], "artigo", db)


@app.post("/api/conteudos/publicar-manual")
def painel_publicar_manual(payload: PainelConteudoCreate, db: Session = Depends(get_db)):
    """Publicação manual do proprietário: SEO obrigatório, sem revisão editorial/factual."""
    try:
        resultado = publicar_manual(db, payload.model_dump())
        tipo_publicado, id_publicado = _parse_ref(resultado["id"])
        resultado["tags"] = _sincronizar_tags(db, tipo_publicado, id_publicado, resultado.get("tags"))
        return resultado
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Falha na publicação manual pelo CRM")
        raise HTTPException(status_code=502, detail="Não foi possível concluir a publicação manual.") from exc


@app.post("/api/conteudos/{id}/publicar-manual")
def painel_publicar_manual_existente(id: str, payload: PainelConteudoCreate, db: Session = Depends(get_db)):
    """Atualiza SEO/imagem e republica o conteúdo manual já cadastrado."""
    try:
        resultado = publicar_manual(db, payload.model_dump(), content_id=id)
        tipo_publicado, id_publicado = _parse_ref(resultado["id"])
        resultado["tags"] = _sincronizar_tags(db, tipo_publicado, id_publicado, resultado.get("tags"))
        return resultado
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Falha ao republicar conteúdo manual pelo CRM")
        raise HTTPException(status_code=502, detail="Não foi possível concluir a publicação manual.") from exc


@app.post("/api/conteudos", status_code=201)
def painel_criar_conteudo(payload: PainelConteudoCreate, db: Session = Depends(get_db)):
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
        _sincronizar_tags(db, "noticia", noticia_id, payload.tags)
        row = repo.buscar_por_id(noticia_id)
        return _painel_row(row, "noticia", db)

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
    _sincronizar_tags(db, "artigo", artigo_id, payload.tags)
    rows = _painel_query_artigos(db, artigo_id=artigo_id, limite=1)
    return _painel_row(rows[0], "artigo", db)


@app.patch("/api/conteudos/{id}")
def painel_editar_conteudo(id: str, payload: PainelConteudoUpdate, db: Session = Depends(get_db)):
    tipo, ref_id = _parse_ref(id)
    dados = payload.model_dump(exclude_unset=True)
    tags_informadas = "tags" in dados
    tags_payload = dados.pop("tags", None)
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
            repo.atualizar(ref_id, campos_noticia)

        if tags_informadas:
            _sincronizar_tags(db, "noticia", ref_id, tags_payload)
        row = repo.buscar_por_id(ref_id)

        return _painel_row(row, "noticia", db)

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
    if dados:
        try:
            # Centraliza as atualizações no repositório: allowlist de campos,
            # renderização do Markdown e barreira de imagem para status publicado.
            ArtigoRepository(db).atualizar(ref_id, dados)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    if tags_informadas:
        _sincronizar_tags(db, "artigo", ref_id, tags_payload)
    rows = _painel_query_artigos(db, artigo_id=ref_id, limite=1)
    return _painel_row(rows[0], "artigo", db)


@app.delete("/api/conteudos/{id}")
def painel_excluir_conteudo(id: str, db: Session = Depends(get_db)):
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


@app.post("/api/artigos/gerar")
def painel_gerar_artigo(payload: PainelGeracaoArtigo):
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


@app.post("/api/noticias/gerar")
def painel_gerar_noticia(payload: PainelGeracaoNoticia):
    try:
        resultado = gerar_e_processar_noticia(
            categoria=payload.categoria,
            publicar_imediatamente=payload.publicar_imediatamente,
            tema=payload.tema,
        )
        resultado["tipo"] = "noticia"
        resultado["status"] = "publicado" if payload.publicar_imediatamente else "revisao"
        return resultado
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Falha ao gerar notícia pelo painel")
        raise HTTPException(status_code=502, detail="Erro ao gerar notícia") from exc


@app.post("/api/conteudos/{id}/publicar")
def painel_publicar_conteudo(id: str, db: Session = Depends(get_db)):
    tipo, ref_id = _parse_ref(id)
    try:
        if tipo == "noticia":
            repo = NoticiaRepository(db)
            if not repo.buscar_por_id(ref_id):
                raise HTTPException(status_code=404, detail="Conteúdo não encontrado")
            resultado = publisher.publicar_noticia(db, ref_id)
            return {"ok": True, "id": id, "message": "Publicado", "resultado": resultado}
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


@app.get("/api/dashboard")
def painel_dashboard(db: Session = Depends(get_db)):
    row = db.execute(text("""
        SELECT COUNT(*) AS total,
               COUNT(*) FILTER (WHERE status = 'rascunho') AS revisao,
               COUNT(*) FILTER (WHERE status = 'publicado') AS publicados,
               COUNT(*) FILTER (WHERE status = 'arquivado') AS arquivados
        FROM artigos
    """)).mappings().one()

    noticias_row = db.execute(text("""
        SELECT COUNT(*) AS total,
               COUNT(*) FILTER (WHERE status = 'rascunho') AS revisao,
               COUNT(*) FILTER (WHERE status = 'publicado') AS publicados,
               COUNT(*) FILTER (WHERE status = 'arquivado') AS arquivados
        FROM noticias
    """)).mappings().one()

    return {
        "artigos": row["total"],
        "noticias": noticias_row["total"],
        "revisao": row["revisao"] + noticias_row["revisao"],
        "publicados": row["publicados"] + noticias_row["publicados"],
        "artigos_publicados": row["publicados"],
        "artigos_rascunho": row["revisao"],
        "noticias_publicadas": noticias_row["publicados"],
        "noticias_rascunho": noticias_row["revisao"],
        "arquivados": row["arquivados"] + noticias_row["arquivados"],
    }


@app.get("/api/categorias")
def painel_categorias(db: Session = Depends(get_db)):
    rows = db.execute(text("SELECT nome FROM categorias WHERE ativo = TRUE ORDER BY nome")).fetchall()
    return [r[0] for r in rows]


@app.get("/api/categorias/estrutura")
def painel_categorias_estrutura(db: Session = Depends(get_db)):
    rows = db.execute(text("""
        SELECT c.id, c.nome, c.slug, c.parent_id, p.nome AS categoria_pai
        FROM categorias c LEFT JOIN categorias p ON p.id=c.parent_id
        WHERE c.ativo=TRUE ORDER BY p.nome NULLS FIRST, c.nome
    """)).mappings().all()
    return [dict(row) for row in rows]


@app.get("/api/categorias/investigacao")
def painel_categorias_investigacao(db: Session = Depends(get_db)):
    rows = db.execute(text("""
        SELECT c.id, c.nome, c.slug FROM categorias c
        JOIN categorias p ON p.id=c.parent_id
        WHERE p.slug='investigacao-digital' AND p.ativo=TRUE AND c.ativo=TRUE
        ORDER BY c.nome
    """)).mappings().all()
    return [dict(row) for row in rows]


@app.get("/api/tags")
def painel_listar_tags(db: Session = Depends(get_db)):
    rows = db.execute(text("SELECT id,nome,slug FROM tags ORDER BY nome")).mappings().all()
    return [dict(row) for row in rows]


@app.get("/api/health")
def painel_health():
    if SessionLocal is None:
        return {"agente": "online", "api": "ok", "banco": "não configurado", "ia": "não verificado", "github": "não verificado"}

    agora = time.monotonic()
    if agora - _PAINEL_HEALTH_CACHE["checked_at"] >= _PAINEL_HEALTH_CACHE_TTL:
        with _PAINEL_HEALTH_CACHE_LOCK:
            agora = time.monotonic()
            if agora - _PAINEL_HEALTH_CACHE["checked_at"] >= _PAINEL_HEALTH_CACHE_TTL:
                try:
                    with SessionLocal() as db:
                        db.execute(text("SELECT 1"))
                    banco = "ok"
                except Exception:
                    logger.exception("Painel health: falha na conexão com o Neon")
                    banco = "erro"
                _PAINEL_HEALTH_CACHE["banco"] = banco
                _PAINEL_HEALTH_CACHE["checked_at"] = time.monotonic()

    return {
        "agente": "online",
        "api": "ok",
        "banco": _PAINEL_HEALTH_CACHE["banco"],
        "ia": "não verificado",
        "github": "não verificado",
    }


if os.path.isdir(_PANEL_STATIC_DIR):
    app.mount("/static", StaticFiles(directory=_PANEL_STATIC_DIR), name="panel-static")

@app.get("/painel", include_in_schema=False)
def painel_index():
    from fastapi.responses import FileResponse
    return FileResponse(os.path.join(_PANEL_STATIC_DIR, "index.html"))

@app.get("/", include_in_schema=False)
def painel_root():
    from fastapi.responses import FileResponse
    return FileResponse(os.path.join(_PANEL_STATIC_DIR, "index.html"))

