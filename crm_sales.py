"""CRM comercial: contatos, empresas, oportunidades, pipeline, tarefas e histórico."""
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import text
from sqlalchemy.orm import Session

from config.database import get_db

router = APIRouter(tags=["CRM Comercial"])


class ContactCreate(BaseModel):
    display_name: str = Field(..., min_length=2, max_length=180)
    email: str | None = Field(None, max_length=254)
    phone: str | None = Field(None, max_length=40)
    company_id: int | None = Field(None, ge=1)
    job_title: str | None = Field(None, max_length=120)
    source: str | None = Field(None, max_length=120)
    lifecycle_stage: str = Field("lead", max_length=30)
    owner: str | None = Field(None, max_length=120)
    notes: str | None = None


class ContactUpdate(BaseModel):
    display_name: str | None = Field(None, min_length=2, max_length=180)
    email: str | None = Field(None, max_length=254)
    phone: str | None = Field(None, max_length=40)
    company_id: int | None = Field(None, ge=1)
    job_title: str | None = Field(None, max_length=120)
    source: str | None = Field(None, max_length=120)
    lifecycle_stage: str | None = Field(None, max_length=30)
    owner: str | None = Field(None, max_length=120)
    notes: str | None = None


class CompanyCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=180)
    document: str | None = Field(None, max_length=40)
    website: str | None = Field(None, max_length=500)
    phone: str | None = Field(None, max_length=40)
    email: str | None = Field(None, max_length=254)
    industry: str | None = Field(None, max_length=120)
    notes: str | None = None


class CompanyUpdate(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=180)
    document: str | None = Field(None, max_length=40)
    website: str | None = Field(None, max_length=500)
    phone: str | None = Field(None, max_length=40)
    email: str | None = Field(None, max_length=254)
    industry: str | None = Field(None, max_length=120)
    notes: str | None = None


class OpportunityCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    contact_id: int | None = Field(None, ge=1)
    company_id: int | None = Field(None, ge=1)
    stage_id: int = Field(..., ge=1)
    amount: Decimal = Field(Decimal("0"), ge=0, max_digits=14, decimal_places=2)
    probability: int | None = Field(None, ge=0, le=100)
    expected_close_date: date | None = None
    owner: str | None = Field(None, max_length=120)
    source: str | None = Field(None, max_length=120)
    description: str | None = None

    @model_validator(mode="after")
    def require_person_or_company(self):
        if not self.contact_id and not self.company_id:
            raise ValueError("Vincule a oportunidade a um contato ou empresa.")
        return self


class OpportunityUpdate(BaseModel):
    title: str | None = Field(None, min_length=2, max_length=200)
    contact_id: int | None = Field(None, ge=1)
    company_id: int | None = Field(None, ge=1)
    stage_id: int | None = Field(None, ge=1)
    amount: Decimal | None = Field(None, ge=0, max_digits=14, decimal_places=2)
    probability: int | None = Field(None, ge=0, le=100)
    expected_close_date: date | None = None
    status: Literal["open", "won", "lost"] | None = None
    lost_reason: str | None = None
    owner: str | None = Field(None, max_length=120)
    source: str | None = Field(None, max_length=120)
    description: str | None = None


class TaskCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    description: str | None = None
    due_at: datetime | None = None
    priority: Literal["low", "normal", "high"] = "normal"
    contact_id: int | None = Field(None, ge=1)
    opportunity_id: int | None = Field(None, ge=1)
    assigned_to: str | None = Field(None, max_length=120)


class TaskUpdate(BaseModel):
    title: str | None = Field(None, min_length=2, max_length=200)
    description: str | None = None
    due_at: datetime | None = None
    priority: Literal["low", "normal", "high"] | None = None
    status: Literal["open", "completed", "cancelled"] | None = None
    assigned_to: str | None = Field(None, max_length=120)


class ActivityCreate(BaseModel):
    activity_type: Literal["note", "call", "email", "meeting", "task", "status_change"] = "note"
    subject: str = Field(..., min_length=2, max_length=200)
    description: str | None = None
    contact_id: int | None = Field(None, ge=1)
    company_id: int | None = Field(None, ge=1)
    opportunity_id: int | None = Field(None, ge=1)


def _one(db: Session, sql: str, params: dict | None = None):
    return db.execute(text(sql), params or {}).mappings().first()


def _items(db: Session, sql: str, params: dict | None = None):
    return [dict(row) for row in db.execute(text(sql), params or {}).mappings().all()]


def _insert_activity(db: Session, *, activity_type: str, subject: str, description: str | None = None,
                     contact_id: int | None = None, company_id: int | None = None,
                     opportunity_id: int | None = None, task_id: int | None = None,
                     created_by: str | None = "admin"):
    db.execute(text("""
        INSERT INTO crm_sales_activities
          (activity_type, subject, description, contact_id, company_id, opportunity_id, task_id, created_by)
        VALUES
          (:activity_type, :subject, :description, :contact_id, :company_id, :opportunity_id, :task_id, :created_by)
    """), {
        "activity_type": activity_type, "subject": subject, "description": description,
        "contact_id": contact_id, "company_id": company_id, "opportunity_id": opportunity_id,
        "task_id": task_id, "created_by": created_by,
    })


@router.get("/api/sales/overview")
def sales_overview(db: Session = Depends(get_db)):
    totals = _one(db, """
        SELECT
          (SELECT COUNT(*) FROM crm_contacts) AS contacts,
          (SELECT COUNT(*) FROM crm_companies) AS companies,
          (SELECT COUNT(*) FROM crm_opportunities) AS opportunities,
          (SELECT COUNT(*) FROM crm_opportunities WHERE status='open') AS open_opportunities,
          (SELECT COUNT(*) FROM crm_opportunities WHERE status='won') AS won_opportunities,
          (SELECT COUNT(*) FROM crm_opportunities WHERE status='lost') AS lost_opportunities,
          (SELECT COALESCE(SUM(amount),0) FROM crm_opportunities WHERE status='open') AS open_value,
          (SELECT COALESCE(SUM(amount * probability / 100.0),0) FROM crm_opportunities WHERE status='open') AS weighted_value,
          (SELECT COALESCE(SUM(amount),0) FROM crm_opportunities WHERE status='won') AS won_value,
          (SELECT COUNT(*) FROM crm_sales_tasks WHERE status='open') AS open_tasks,
          (SELECT COUNT(*) FROM crm_sales_tasks WHERE status='open' AND due_at < NOW()) AS overdue_tasks
    """)
    stages = _items(db, """
        SELECT s.id, s.name, s.position, s.probability, s.is_won, s.is_lost,
               COUNT(o.id) FILTER (WHERE o.status='open') AS opportunity_count,
               COALESCE(SUM(o.amount) FILTER (WHERE o.status='open'),0) AS pipeline_value
        FROM crm_sales_stages s
        LEFT JOIN crm_opportunities o ON o.stage_id=s.id
        WHERE s.active=TRUE
        GROUP BY s.id
        ORDER BY s.position
    """)
    return {"totals": dict(totals), "stages": stages}


@router.get("/api/sales/contacts")
def sales_contacts(search: str | None = Query(None, max_length=160), limit: int = Query(200, ge=1, le=500),
                   db: Session = Depends(get_db)):
    where = ""
    params = {"limit": limit}
    if search:
        where = "WHERE c.display_name ILIKE :search OR c.email ILIKE :search OR c.phone ILIKE :search OR co.name ILIKE :search"
        params["search"] = f"%{search}%"
    return _items(db, f"""
        SELECT c.id, c.display_name, c.email, c.phone, c.company_id, co.name AS company_name,
               c.job_title, c.source, c.lifecycle_stage, c.owner, c.notes, c.created_at, c.updated_at
        FROM crm_contacts c LEFT JOIN crm_companies co ON co.id=c.company_id
        {where}
        ORDER BY c.updated_at DESC, c.id DESC LIMIT :limit
    """, params)


@router.post("/api/sales/contacts", status_code=201)
def sales_create_contact(payload: ContactCreate, db: Session = Depends(get_db)):
    data = payload.model_dump()
    row = _one(db, """
        INSERT INTO crm_contacts (display_name,email,phone,company_id,job_title,source,lifecycle_stage,owner,notes)
        VALUES (:display_name,:email,:phone,:company_id,:job_title,:source,:lifecycle_stage,:owner,:notes)
        RETURNING id
    """, data)
    _insert_activity(db, activity_type="note", subject="Contato cadastrado: " + data["display_name"],
                     description="Cadastro criado no CRM.", contact_id=row["id"])
    db.commit()
    return {"ok": True, "id": row["id"]}


@router.patch("/api/sales/contacts/{contact_id}")
def sales_update_contact(contact_id: int, payload: ContactUpdate, db: Session = Depends(get_db)):
    data = payload.model_dump(exclude_unset=True)
    if not data:
        raise HTTPException(400, "Informe ao menos um campo.")
    allowed = {"display_name","email","phone","company_id","job_title","source","lifecycle_stage","owner","notes"}
    if not set(data).issubset(allowed):
        raise HTTPException(400, "Campo inválido.")
    sets = ", ".join(f"{key}=:{key}" for key in data)
    row = _one(db, f"UPDATE crm_contacts SET {sets}, updated_at=NOW() WHERE id=:id RETURNING id,display_name",
               data | {"id": contact_id})
    if not row:
        raise HTTPException(404, "Contato não encontrado.")
    _insert_activity(db, activity_type="note", subject="Contato atualizado: " + row["display_name"],
                     contact_id=contact_id)
    db.commit()
    return {"ok": True, "id": contact_id}


@router.get("/api/sales/companies")
def sales_companies(limit: int = Query(200, ge=1, le=500), db: Session = Depends(get_db)):
    return _items(db, """
        SELECT co.id,co.name,co.document,co.website,co.phone,co.email,co.industry,co.notes,
               co.created_at,co.updated_at,COUNT(DISTINCT c.id) AS contacts
        FROM crm_companies co LEFT JOIN crm_contacts c ON c.company_id=co.id
        GROUP BY co.id ORDER BY co.name LIMIT :limit
    """, {"limit": limit})


@router.post("/api/sales/companies", status_code=201)
def sales_create_company(payload: CompanyCreate, db: Session = Depends(get_db)):
    data = payload.model_dump()
    try:
        row = _one(db, """
            INSERT INTO crm_companies (name,document,website,phone,email,industry,notes)
            VALUES (:name,:document,:website,:phone,:email,:industry,:notes) RETURNING id
        """, data)
        db.commit()
        return {"ok": True, "id": row["id"]}
    except Exception as exc:
        db.rollback()
        if "uq_crm_companies_document" in str(exc).lower() or "unique" in str(exc).lower():
            raise HTTPException(409, "CNPJ/documento já cadastrado.") from exc
        raise


@router.patch("/api/sales/companies/{company_id}")
def sales_update_company(company_id: int, payload: CompanyUpdate, db: Session = Depends(get_db)):
    data = payload.model_dump(exclude_unset=True)
    if not data:
        raise HTTPException(400, "Informe ao menos um campo.")
    sets = ", ".join(f"{key}=:{key}" for key in data)
    row = _one(db, f"UPDATE crm_companies SET {sets},updated_at=NOW() WHERE id=:id RETURNING id",
               data | {"id": company_id})
    if not row:
        raise HTTPException(404, "Empresa não encontrada.")
    db.commit()
    return {"ok": True, "id": company_id}


@router.get("/api/sales/opportunities")
def sales_opportunities(status: str | None = Query(None, pattern="^(open|won|lost)$"),
                        limit: int = Query(300, ge=1, le=500), db: Session = Depends(get_db)):
    where = "WHERE o.status=:status" if status else ""
    params = {"limit": limit}
    if status:
        params["status"] = status
    return _items(db, f"""
        SELECT o.id,o.title,o.contact_id,c.display_name AS contact_name,o.company_id,co.name AS company_name,
               o.stage_id,s.name AS stage_name,s.position AS stage_position,o.amount,o.probability,
               o.expected_close_date,o.status,o.lost_reason,o.owner,o.source,o.description,o.created_at,o.updated_at
        FROM crm_opportunities o
        LEFT JOIN crm_contacts c ON c.id=o.contact_id
        LEFT JOIN crm_companies co ON co.id=o.company_id
        JOIN crm_sales_stages s ON s.id=o.stage_id
        {where}
        ORDER BY CASE WHEN o.status='open' THEN 0 ELSE 1 END,s.position,o.updated_at DESC LIMIT :limit
    """, params)


@router.post("/api/sales/opportunities", status_code=201)
def sales_create_opportunity(payload: OpportunityCreate, db: Session = Depends(get_db)):
    data = payload.model_dump()
    stage = _one(db, "SELECT id,name,probability,is_won,is_lost FROM crm_sales_stages WHERE id=:id AND active=TRUE",
                 {"id": data["stage_id"]})
    if not stage:
        raise HTTPException(404, "Etapa do funil não encontrada.")
    if data["probability"] is None:
        data["probability"] = stage["probability"]
    status = "won" if stage["is_won"] else ("lost" if stage["is_lost"] else "open")
    row = _one(db, """
        INSERT INTO crm_opportunities
          (title,contact_id,company_id,stage_id,amount,probability,expected_close_date,status,owner,source,description,closed_at)
        VALUES
          (:title,:contact_id,:company_id,:stage_id,:amount,:probability,:expected_close_date,:status,:owner,:source,:description,
           CASE WHEN :status='open' THEN NULL ELSE NOW() END)
        RETURNING id
    """, data | {"status": status})
    _insert_activity(db, activity_type="note", subject="Oportunidade criada: " + data["title"],
                     description="Etapa inicial: " + stage["name"], contact_id=data["contact_id"],
                     company_id=data["company_id"], opportunity_id=row["id"])
    db.commit()
    return {"ok": True, "id": row["id"]}


@router.patch("/api/sales/opportunities/{opportunity_id}")
def sales_update_opportunity(opportunity_id: int, payload: OpportunityUpdate, db: Session = Depends(get_db)):
    data = payload.model_dump(exclude_unset=True)
    if not data:
        raise HTTPException(400, "Informe ao menos um campo.")
    current = _one(db, "SELECT id,stage_id,status,contact_id,company_id,title FROM crm_opportunities WHERE id=:id",
                   {"id": opportunity_id})
    if not current:
        raise HTTPException(404, "Oportunidade não encontrada.")
    stage = None
    if "stage_id" in data:
        stage = _one(db, "SELECT id,name,probability,is_won,is_lost FROM crm_sales_stages WHERE id=:id AND active=TRUE",
                     {"id": data["stage_id"]})
        if not stage:
            raise HTTPException(404, "Etapa do funil não encontrada.")
        data["probability"] = data.get("probability", stage["probability"])
        data["status"] = "won" if stage["is_won"] else ("lost" if stage["is_lost"] else "open")
        data["closed_at"] = None if data["status"] == "open" else datetime.now().astimezone()
    elif data.get("status"):
        data["closed_at"] = None if data["status"] == "open" else datetime.now().astimezone()
    if data.get("contact_id") is None and data.get("company_id") is None and current["contact_id"] is None and current["company_id"] is None:
        raise HTTPException(422, "A oportunidade precisa estar vinculada a um contato ou empresa.")
    allowed = {"title","contact_id","company_id","stage_id","amount","probability","expected_close_date",
               "status","lost_reason","owner","source","description","closed_at"}
    sets = ", ".join(f"{key}=:{key}" for key in data)
    row = _one(db, f"UPDATE crm_opportunities SET {sets},updated_at=NOW() WHERE id=:id RETURNING id,title",
               data | {"id": opportunity_id})
    if stage:
        _insert_activity(db, activity_type="status_change",
                         subject="Oportunidade movida para " + stage["name"],
                         contact_id=current["contact_id"], company_id=current["company_id"],
                         opportunity_id=opportunity_id)
    elif "status" in data:
        _insert_activity(db, activity_type="status_change", subject="Status da oportunidade: " + data["status"],
                         contact_id=current["contact_id"], company_id=current["company_id"],
                         opportunity_id=opportunity_id)
    db.commit()
    return {"ok": True, "id": row["id"]}


@router.get("/api/sales/tasks")
def sales_tasks(status: str | None = Query(None, pattern="^(open|completed|cancelled)$"),
                limit: int = Query(200, ge=1, le=500), db: Session = Depends(get_db)):
    where = "WHERE t.status=:status" if status else ""
    params = {"limit": limit}
    if status:
        params["status"] = status
    return _items(db, f"""
        SELECT t.id,t.title,t.description,t.due_at,t.priority,t.status,t.contact_id,c.display_name AS contact_name,
               t.opportunity_id,o.title AS opportunity_title,t.assigned_to,t.created_at,t.updated_at,t.completed_at
        FROM crm_sales_tasks t
        LEFT JOIN crm_contacts c ON c.id=t.contact_id
        LEFT JOIN crm_opportunities o ON o.id=t.opportunity_id
        {where}
        ORDER BY CASE WHEN t.status='open' THEN 0 ELSE 1 END,t.due_at NULLS LAST,t.id DESC LIMIT :limit
    """, params)


@router.post("/api/sales/tasks", status_code=201)
def sales_create_task(payload: TaskCreate, db: Session = Depends(get_db)):
    data = payload.model_dump()
    row = _one(db, """
        INSERT INTO crm_sales_tasks (title,description,due_at,priority,contact_id,opportunity_id,assigned_to)
        VALUES (:title,:description,:due_at,:priority,:contact_id,:opportunity_id,:assigned_to) RETURNING id
    """, data)
    _insert_activity(db, activity_type="task", subject="Tarefa criada: " + data["title"],
                     description=data["description"], contact_id=data["contact_id"],
                     opportunity_id=data["opportunity_id"], task_id=row["id"])
    db.commit()
    return {"ok": True, "id": row["id"]}


@router.patch("/api/sales/tasks/{task_id}")
def sales_update_task(task_id: int, payload: TaskUpdate, db: Session = Depends(get_db)):
    data = payload.model_dump(exclude_unset=True)
    if not data:
        raise HTTPException(400, "Informe ao menos um campo.")
    if data.get("status") == "completed":
        data["completed_at"] = datetime.now().astimezone()
    allowed = {"title","description","due_at","priority","status","assigned_to","completed_at"}
    sets = ", ".join(f"{key}=:{key}" for key in data)
    row = _one(db, f"UPDATE crm_sales_tasks SET {sets},updated_at=NOW() WHERE id=:id RETURNING id,title,status,contact_id,opportunity_id",
               data | {"id": task_id})
    if not row:
        raise HTTPException(404, "Tarefa não encontrada.")
    _insert_activity(db, activity_type="task", subject="Tarefa atualizada: " + row["title"],
                     description="Status: " + row["status"], contact_id=row["contact_id"],
                     opportunity_id=row["opportunity_id"], task_id=task_id)
    db.commit()
    return {"ok": True, "id": task_id}


@router.get("/api/sales/activities")
def sales_activities(limit: int = Query(100, ge=1, le=300), db: Session = Depends(get_db)):
    return _items(db, """
        SELECT a.id,a.activity_type,a.subject,a.description,a.contact_id,c.display_name AS contact_name,
               a.company_id,co.name AS company_name,a.opportunity_id,o.title AS opportunity_title,
               a.task_id,a.created_by,a.created_at
        FROM crm_sales_activities a
        LEFT JOIN crm_contacts c ON c.id=a.contact_id
        LEFT JOIN crm_companies co ON co.id=a.company_id
        LEFT JOIN crm_opportunities o ON o.id=a.opportunity_id
        ORDER BY a.created_at DESC,a.id DESC LIMIT :limit
    """, {"limit": limit})


@router.post("/api/sales/activities", status_code=201)
def sales_create_activity(payload: ActivityCreate, db: Session = Depends(get_db)):
    data = payload.model_dump()
    if not (data["contact_id"] or data["company_id"] or data["opportunity_id"]):
        raise HTTPException(422, "Vincule a atividade a um contato, empresa ou oportunidade.")
    row = _one(db, """
        INSERT INTO crm_sales_activities (activity_type,subject,description,contact_id,company_id,opportunity_id)
        VALUES (:activity_type,:subject,:description,:contact_id,:company_id,:opportunity_id) RETURNING id
    """, data)
    db.commit()
    return {"ok": True, "id": row["id"]}
