"""API da Central de Atendimento Omnichannel.

A caixa unificada só apresenta conversas persistidas. Os conectores externos são
habilitados separadamente; ausência de credenciais nunca gera dados demonstrativos.
"""
import os
from datetime import datetime
from typing import Literal, Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from config.database import get_db

router = APIRouter(prefix="/api/omnichannel", tags=["CRM - Central Omnichannel"])
CHANNELS = ("whatsapp", "instagram", "facebook", "tiktok", "email")
STATUSES = ("new", "pending", "in_progress", "waiting_customer", "resolved", "archived")


class ConversationUpdate(BaseModel):
    status: Optional[Literal["new", "pending", "in_progress", "waiting_customer", "resolved", "archived"]] = None
    is_read: Optional[bool] = None
    assigned_to: Optional[str] = Field(default=None, max_length=180)


class InternalNote(BaseModel):
    body: str = Field(..., min_length=1, max_length=10000, pattern=r".*\\S.*")


class ReplyInput(BaseModel):
    body: str = Field(..., min_length=1, max_length=10000)
    consent_confirmed: bool = False


def _audit(db: Session, conversation_id: int, action: str, details: dict | None = None):
    import json
    db.execute(text("""
      INSERT INTO crm_conversation_audit(conversation_id,action,details)
      VALUES(:id,:action,CAST(:details AS jsonb))
    """), {"id": conversation_id, "action": action, "details": json.dumps(details or {})})


def _sync_whatsapp(db: Session):
    """Importa mensagens já recebidas pelo conector WhatsApp existente para o modelo unificado."""
    rows = db.execute(text("""
      SELECT telefone, MAX(ocorrido_em) AS last_at,
             (ARRAY_AGG(texto ORDER BY ocorrido_em DESC))[1] AS preview
      FROM crm_whatsapp_messages
      GROUP BY telefone
      ORDER BY MAX(ocorrido_em) DESC
      LIMIT 500
    """)).mappings().all()
    for row in rows:
        phone = row["telefone"]
        contact = db.execute(text("""
          SELECT c.id FROM crm_contacts c
          JOIN crm_contact_identities i ON i.contact_id=c.id
          WHERE i.channel='whatsapp' AND i.external_id=:phone LIMIT 1
        """), {"phone": phone}).first()
        if not contact:
            contact = db.execute(text("""
              INSERT INTO crm_contacts(display_name,phone)
              VALUES(:name,:phone) RETURNING id
            """), {"name": phone, "phone": phone}).first()
            db.execute(text("""
              INSERT INTO crm_contact_identities(contact_id,channel,external_id,display_name)
              VALUES(:id,'whatsapp',:phone,:phone) ON CONFLICT(channel,external_id) DO NOTHING
            """), {"id": contact.id, "phone": phone})
        conversation = db.execute(text("""
          INSERT INTO crm_conversations(contact_id,channel,external_thread_id,last_message_preview,last_message_at)
          VALUES(:contact,'whatsapp',:phone,:preview,:last_at)
          ON CONFLICT(channel,external_thread_id) DO UPDATE SET
            last_message_preview=EXCLUDED.last_message_preview,
            last_message_at=GREATEST(crm_conversations.last_message_at,EXCLUDED.last_message_at),
            updated_at=NOW()
          RETURNING id
        """), {"contact": contact.id, "phone": phone, "preview": row["preview"], "last_at": row["last_at"]}).first()
        messages = db.execute(text("""
          SELECT id,message_id,direcao,tipo,texto,status,ocorrido_em
          FROM crm_whatsapp_messages WHERE telefone=:phone
          ORDER BY ocorrido_em ASC LIMIT 500
        """), {"phone": phone}).mappings().all()
        for message in messages:
            db.execute(text("""
              INSERT INTO crm_messages(conversation_id,external_message_id,direction,message_type,body,delivery_status,occurred_at)
              VALUES(:conversation,:external_id,:direction,:type,:body,:delivery,:occurred)
              ON CONFLICT(conversation_id,external_message_id) DO NOTHING
            """), {"conversation": conversation.id, "external_id": message["message_id"] or ("legacy-" + str(message["id"])),
                   "direction": message["direcao"], "type": message["tipo"], "body": message["texto"],
                   "delivery": message["status"], "occurred": message["ocorrido_em"]})
    db.commit()


@router.get("/channels")
def channel_status():
    configured = {
        "whatsapp": bool(os.getenv("WHATSAPP_SERVICE_URL") and os.getenv("WHATSAPP_SERVICE_TOKEN")),
        "email": bool(os.getenv("ZOHO_SMTP_USER") and os.getenv("ZOHO_SMTP_PASSWORD")),
        "instagram": bool(os.getenv("META_ACCESS_TOKEN") and os.getenv("META_INSTAGRAM_ACCOUNT_ID")),
        "facebook": bool(os.getenv("META_ACCESS_TOKEN") and os.getenv("META_PAGE_ID")),
        "tiktok": bool(os.getenv("TIKTOK_BUSINESS_ACCESS_TOKEN")),
    }
    labels = {"whatsapp":"WhatsApp","instagram":"Instagram Direct","facebook":"Facebook Messenger","tiktok":"TikTok","email":"E-mail"}
    return [{"channel": key, "label": labels[key],
             "status": "configured" if configured[key] else "not_configured"}
            for key in CHANNELS]


@router.get("/inbox")
def inbox(
    search: str = Query("", max_length=180),
    channel: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    read: Optional[bool] = Query(None),
    limit: int = Query(100, ge=1, le=300),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    if channel and channel not in CHANNELS:
        raise HTTPException(422, "Canal inválido.")
    if status and status not in STATUSES:
        raise HTTPException(422, "Status inválido.")
    _sync_whatsapp(db)
    clauses = ["1=1"]
    params = {"limit": limit, "offset": offset, "search": f"%{search.strip()}%"}
    if channel:
        clauses.append("v.channel=:channel"); params["channel"] = channel
    if status:
        clauses.append("v.status=:status"); params["status"] = status
    if read is not None:
        clauses.append("v.is_read=:is_read"); params["is_read"] = read
    if search.strip():
        clauses.append("(v.display_name ILIKE :search OR COALESCE(v.phone,'') ILIKE :search OR COALESCE(v.email,'') ILIKE :search OR COALESCE(v.username,'') ILIKE :search OR COALESCE(v.last_message_preview,'') ILIKE :search)")
    where = " AND ".join(clauses)
    rows = db.execute(text(f"""
      SELECT v.* FROM (
        SELECT cv.id,cv.contact_id,cv.channel,cv.status,cv.is_read,cv.assigned_to,
          cv.subject,cv.last_message_preview,cv.last_message_at,
          c.display_name,c.email,c.phone,
          (SELECT i.username FROM crm_contact_identities i WHERE i.contact_id=c.id AND i.channel=cv.channel ORDER BY i.id DESC LIMIT 1) AS username,
          (SELECT COUNT(*) FROM crm_messages m WHERE m.conversation_id=cv.id) AS message_count
        FROM crm_conversations cv JOIN crm_contacts c ON c.id=cv.contact_id
      ) v WHERE {where}
      ORDER BY v.last_message_at DESC,v.id DESC LIMIT :limit OFFSET :offset
    """), params).mappings().all()
    counts = db.execute(text("""
      SELECT COUNT(*) AS all_count,
        COUNT(*) FILTER (WHERE is_read=FALSE) AS unread_count,
        COUNT(*) FILTER (WHERE status IN ('new','pending','in_progress','waiting_customer')) AS open_count,
        COUNT(*) FILTER (WHERE status='resolved') AS resolved_count
      FROM crm_conversations WHERE status <> 'archived'
    """)).mappings().one()
    channel_counts = db.execute(text("""
      SELECT channel,COUNT(*) AS total FROM crm_conversations
      WHERE status <> 'archived' GROUP BY channel
    """)).mappings().all()
    total = db.execute(text(f"""
      SELECT COUNT(*) FROM (
        SELECT cv.id,cv.channel,cv.status,cv.is_read,cv.last_message_preview,
          c.display_name,c.email,c.phone,
          (SELECT i.username FROM crm_contact_identities i WHERE i.contact_id=c.id AND i.channel=cv.channel ORDER BY i.id DESC LIMIT 1) AS username
        FROM crm_conversations cv JOIN crm_contacts c ON c.id=cv.contact_id
      ) v WHERE {where}
    """), params).scalar_one()
    return {"items":[dict(r) for r in rows], "total":total, "limit":limit, "offset":offset,
            "counts":dict(counts), "channel_counts":{r["channel"]:r["total"] for r in channel_counts}}


@router.get("/conversations/{conversation_id}")
def conversation_detail(conversation_id: int, db: Session = Depends(get_db)):
    row = db.execute(text("""
      SELECT cv.*,c.display_name,c.email,c.phone
      FROM crm_conversations cv JOIN crm_contacts c ON c.id=cv.contact_id
      WHERE cv.id=:id
    """), {"id":conversation_id}).mappings().first()
    if not row:
        raise HTTPException(404, "Conversa não encontrada.")
    messages = db.execute(text("""
      SELECT id,direction,message_type,body,attachments,delivery_status,sender_name,occurred_at
      FROM crm_messages WHERE conversation_id=:id ORDER BY occurred_at,id
    """), {"id":conversation_id}).mappings().all()
    identities = db.execute(text("""
      SELECT channel,external_id,username,display_name FROM crm_contact_identities
      WHERE contact_id=:contact ORDER BY channel
    """), {"contact":row["contact_id"]}).mappings().all()
    labels = db.execute(text("SELECT label FROM crm_conversation_labels WHERE conversation_id=:id ORDER BY label"),
                        {"id":conversation_id}).scalars().all()
    db.execute(text("UPDATE crm_conversations SET is_read=TRUE,updated_at=NOW() WHERE id=:id"), {"id":conversation_id})
    _audit(db, conversation_id, "viewed")
    db.commit()
    return {"conversation":dict(row), "messages":[dict(m) for m in messages],
            "identities":[dict(i) for i in identities], "labels":labels}


@router.patch("/conversations/{conversation_id}")
def update_conversation(conversation_id: int, payload: ConversationUpdate, db: Session = Depends(get_db)):
    data = payload.model_dump(exclude_unset=True)
    if not data:
        raise HTTPException(422, "Nenhuma alteração informada.")
    exists = db.execute(text("SELECT id FROM crm_conversations WHERE id=:id"), {"id":conversation_id}).first()
    if not exists:
        raise HTTPException(404, "Conversa não encontrada.")
    if "status" in data:
        db.execute(text("UPDATE crm_conversations SET status=:value,updated_at=NOW() WHERE id=:id"),
                   {"id":conversation_id,"value":data["status"]})
        _audit(db, conversation_id, "status_changed", {"status":data["status"]})
    if "is_read" in data:
        db.execute(text("UPDATE crm_conversations SET is_read=:value,updated_at=NOW() WHERE id=:id"),
                   {"id":conversation_id,"value":data["is_read"]})
        _audit(db, conversation_id, "read_state_changed", {"is_read":data["is_read"]})
    if "assigned_to" in data:
        db.execute(text("UPDATE crm_conversations SET assigned_to=:value,updated_at=NOW() WHERE id=:id"),
                   {"id":conversation_id,"value":data["assigned_to"]})
        _audit(db, conversation_id, "assigned", {"assigned_to":data["assigned_to"]})
    db.commit()
    return {"ok":True,"id":conversation_id}


@router.post("/conversations/{conversation_id}/notes", status_code=201)
def add_internal_note(conversation_id: int, payload: InternalNote, db: Session = Depends(get_db)):
    exists = db.execute(text("SELECT id FROM crm_conversations WHERE id=:id"), {"id":conversation_id}).first()
    if not exists:
        raise HTTPException(404, "Conversa não encontrada.")
    db.execute(text("""
      INSERT INTO crm_messages(conversation_id,direction,message_type,body,delivery_status)
      VALUES(:id,'internal','note',:body,'internal')
    """), {"id":conversation_id,"body":payload.body})
    _audit(db, conversation_id, "internal_note_added")
    db.commit()
    return {"ok":True}


@router.post("/conversations/{conversation_id}/reply", status_code=202)
def reply(conversation_id: int, payload: ReplyInput, db: Session = Depends(get_db)):
    row = db.execute(text("""
      SELECT cv.id,cv.channel,cv.contact_id,c.phone,
        i.external_id
      FROM crm_conversations cv JOIN crm_contacts c ON c.id=cv.contact_id
      LEFT JOIN crm_contact_identities i ON i.contact_id=c.id AND i.channel=cv.channel
      WHERE cv.id=:id ORDER BY i.id DESC LIMIT 1
    """), {"id":conversation_id}).mappings().first()
    if not row:
        raise HTTPException(404, "Conversa não encontrada.")
    if row["channel"] == "whatsapp":
        if not payload.consent_confirmed:
            raise HTTPException(422, "Confirme que o contato autorizou a comunicação.")
        base = os.getenv("WHATSAPP_SERVICE_URL","").rstrip("/")
        token = os.getenv("WHATSAPP_SERVICE_TOKEN","")
        if not base or not token:
            raise HTTPException(503, "Conector WhatsApp não configurado.")
        try:
            response = httpx.post(base+"/send", json={"phone":row["phone"] or row["external_id"],
                "blocks":[{"type":"text","text":payload.body}],"consent_confirmed":True},
                headers={"Authorization":"Bearer "+token}, timeout=25)
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise HTTPException(502, "O WhatsApp recusou o envio: "+str(exc.response.status_code)) from exc
        except httpx.HTTPError as exc:
            raise HTTPException(502, "Serviço WhatsApp indisponível.") from exc
        db.execute(text("""
          INSERT INTO crm_messages(conversation_id,direction,message_type,body,delivery_status)
          VALUES(:id,'out','text',:body,'sent')
        """), {"id":conversation_id,"body":payload.body})
        db.execute(text("""
          UPDATE crm_conversations SET last_message_preview=:body,last_message_at=NOW(),
            status='waiting_customer',is_read=TRUE,updated_at=NOW() WHERE id=:id
        """), {"id":conversation_id,"body":payload.body})
        _audit(db, conversation_id, "message_sent", {"channel":"whatsapp"})
        db.commit()
        return {"ok":True,"channel":"whatsapp","delivery_status":"sent"}
    raise HTTPException(503, f"Envio pelo canal {row['channel']} ainda não está conectado. Configure o adaptador oficial antes de responder.")


@router.get("/conversations/{conversation_id}/audit")
def conversation_audit(conversation_id: int, db: Session = Depends(get_db)):
    rows = db.execute(text("""
      SELECT actor,action,details,created_at FROM crm_conversation_audit
      WHERE conversation_id=:id ORDER BY id DESC LIMIT 100
    """), {"id":conversation_id}).mappings().all()
    return [dict(r) for r in rows]
