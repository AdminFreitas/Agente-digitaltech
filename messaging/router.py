import base64
import logging
import os
import re
import smtplib
import time
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import json
from typing import Literal
import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session
from config.database import get_db, SessionLocal

log = logging.getLogger("digitaltech.messaging")
router = APIRouter(prefix="/api/messaging", tags=["CRM - Comunicação"])
FROM_EMAIL = "digitaltech.digital@zohomail.com"
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")

class ImageBlock(BaseModel):
    filename: str = Field(..., min_length=1, max_length=160)
    mime_type: str = Field(..., pattern="^image/(png|jpeg|jpg|gif|webp)$")
    content_base64: str = Field(..., min_length=16, max_length=7_000_000)
    position: Literal["before", "middle", "after"] = "after"

class EmailCampaignInput(BaseModel):
    subject: str = Field(..., min_length=2, max_length=250)
    body: str = Field(..., min_length=1, max_length=30000)
    recipients: list[str] = Field(..., min_length=1, max_length=500)
    images: list[ImageBlock] = Field(default_factory=list, max_length=8)
    consent_confirmed: bool

def _smtp_configured():
    return all(os.getenv(k) for k in ("ZOHO_SMTP_USER", "ZOHO_SMTP_PASSWORD"))

def _email_html(body: str, images: list[dict]) -> tuple[str, list[tuple[dict,bytes,str]]]:
    safe = (body.replace("&","&amp;").replace("<","&lt;").replace(">","&gt;"))
    html = "<div style='font-family:Arial,sans-serif;white-space:pre-wrap'>" + safe.replace("\n","<br>") + "</div>"
    prepared = []
    before = []; middle = []; after = []
    for i, item in enumerate(images):
        raw = base64.b64decode(item["content_base64"], validate=True)
        cid = f"crm-image-{i}@digitaltech"
        block = f"<p><img src='cid:{cid}' alt='' style='max-width:100%;height:auto'></p>"
        prepared.append((item, raw, cid))
        {"before":before,"middle":middle,"after":after}[item["position"]].append(block)
    if middle:
        split = html.find("<br>")
        if split >= 0:
            split += 4
            html = html[:split] + "".join(middle) + html[split:]
        else:
            html += "".join(middle)
    html += "<p style='font-size:12px;color:#666'>Você recebeu esta mensagem porque autorizou comunicações da DigitalTech. Para solicitar o descadastramento, responda a este e-mail com o assunto DESCADASTRAR.</p>"
    return "".join(before) + html + "".join(after), prepared

def _send_email_campaign(campaign_id: int):
    if not SessionLocal or not _smtp_configured():
        return
    host = os.getenv("ZOHO_SMTP_HOST", "smtp.zoho.com")
    port = int(os.getenv("ZOHO_SMTP_PORT", "587"))
    user = os.environ["ZOHO_SMTP_USER"]
    password = os.environ["ZOHO_SMTP_PASSWORD"]
    with SessionLocal() as db:
        db.execute(text("UPDATE crm_email_campaigns SET status='sending', iniciado_em=NOW() WHERE id=:id AND status='queued'"), {"id":campaign_id})
        db.commit()
        rows = db.execute(text("SELECT id,email FROM crm_email_campaign_recipients WHERE campanha_id=:id AND status='pending' ORDER BY id"), {"id":campaign_id}).mappings().all()
        campaign = db.execute(text("SELECT assunto,corpo_html,imagens FROM crm_email_campaigns WHERE id=:id"), {"id":campaign_id}).mappings().first()
        if not campaign: return
        for row in rows:
            state = db.execute(text("SELECT status FROM crm_email_campaigns WHERE id=:id"), {"id":campaign_id}).scalar()
            if state == "cancelled": break
            try:
                msg = MIMEMultipart("related")
                msg["Subject"] = campaign["assunto"]
                msg["From"] = FROM_EMAIL
                msg["To"] = row["email"]
                msg.attach(MIMEText(campaign["corpo_html"], "html", "utf-8"))
                for image in campaign["imagens"] or []:
                    raw = base64.b64decode(image["content_base64"], validate=True)
                    subtype = image["mime_type"].split("/",1)[1].replace("jpg","jpeg")
                    part = MIMEImage(raw, _subtype=subtype)
                    part.add_header("Content-ID", "<" + image["cid"] + ">")
                    part.add_header("Content-Disposition", "inline", filename=image["filename"])
                    msg.attach(part)
                with smtplib.SMTP(host, port, timeout=25) as smtp:
                    smtp.starttls()
                    smtp.login(user, password)
                    smtp.sendmail(FROM_EMAIL, [row["email"]], msg.as_string())
                db.execute(text("UPDATE crm_email_campaign_recipients SET status='sent', enviado_em=NOW() WHERE id=:id"), {"id":row["id"]})
                db.execute(text("UPDATE crm_email_campaigns SET enviados=enviados+1 WHERE id=:id"), {"id":campaign_id})
            except Exception as exc:
                log.exception("Falha no envio de e-mail para %s", row["email"])
                db.execute(text("UPDATE crm_email_campaign_recipients SET status='failed', erro=:erro WHERE id=:id"), {"id":row["id"],"erro":str(exc)[:500]})
                db.execute(text("UPDATE crm_email_campaigns SET falhas=falhas+1 WHERE id=:id"), {"id":campaign_id})
            db.commit()
            time.sleep(1.0)
        db.execute(text("UPDATE crm_email_campaigns SET status=CASE WHEN status='cancelled' THEN status ELSE 'completed' END, concluido_em=NOW() WHERE id=:id"), {"id":campaign_id})
        db.commit()

@router.get("/email/status")
def email_status():
    return {"configured": _smtp_configured(), "sender": FROM_EMAIL, "host": os.getenv("ZOHO_SMTP_HOST","smtp.zoho.com")}

@router.post("/email/campaigns", status_code=202)
def email_campaign(payload: EmailCampaignInput, background: BackgroundTasks, db: Session = Depends(get_db)):
    if not _smtp_configured():
        raise HTTPException(503, "SMTP Zoho não configurado. Cadastre ZOHO_SMTP_USER e ZOHO_SMTP_PASSWORD no ambiente do servidor.")
    if not payload.consent_confirmed:
        raise HTTPException(422, "Confirme que todos os destinatários autorizaram o recebimento.")
    recipients = sorted({e.strip().lower() for e in payload.recipients if EMAIL_RE.match(e.strip())})
    if not recipients:
        raise HTTPException(422, "Nenhum endereço de e-mail válido foi informado.")
    if len(recipients) > 500:
        raise HTTPException(422, "Limite de 500 destinatários por campanha.")
    html, prepared = _email_html(payload.body, [x.model_dump() for x in payload.images])
    campaign = db.execute(text("""INSERT INTO crm_email_campaigns(assunto,corpo_html,imagens,total_destinatarios)
      VALUES(:subject,:body,CAST(:images AS jsonb),:total) RETURNING id"""),
      {"subject":payload.subject,"body":html,"images":json.dumps([{"filename":item["filename"],"mime_type":item["mime_type"],"content_base64":item["content_base64"],"cid":cid} for item,raw,cid in prepared]),"total":len(recipients)}).mappings().one()
    for email in recipients:
        db.execute(text("INSERT INTO crm_email_campaign_recipients(campanha_id,email) VALUES(:id,:email) ON CONFLICT DO NOTHING"), {"id":campaign["id"],"email":email})
    db.commit()
    background.add_task(_send_email_campaign, campaign["id"])
    return {"id":campaign["id"],"status":"queued","total":len(recipients)}

@router.get("/email/campaigns")
def email_campaigns(db: Session = Depends(get_db)):
    rows = db.execute(text("SELECT id,assunto,status,total_destinatarios,enviados,falhas,criado_em,concluido_em FROM crm_email_campaigns ORDER BY id DESC LIMIT 50")).mappings().all()
    return [dict(r) for r in rows]

@router.post("/email/campaigns/{campaign_id}/cancel")
def email_cancel(campaign_id: int, db: Session = Depends(get_db)):
    row = db.execute(text("UPDATE crm_email_campaigns SET status='cancelled' WHERE id=:id AND status IN ('queued','sending') RETURNING id"), {"id":campaign_id}).first()
    if not row: raise HTTPException(409, "Campanha não está em execução.")
    db.commit()
    return {"ok":True,"id":campaign_id}

def _wa_request(method: str, path: str, payload=None):
    base = os.getenv("WHATSAPP_SERVICE_URL","").rstrip("/")
    token = os.getenv("WHATSAPP_SERVICE_TOKEN","")
    if not base or not token:
        raise HTTPException(503, "Serviço WhatsApp ainda não foi implantado/configurado.")
    try:
        response = httpx.request(method, base + path, json=payload, headers={"Authorization":f"Bearer {token}"}, timeout=30)
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(exc.response.status_code, "Falha no serviço WhatsApp.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(502, "Serviço WhatsApp indisponível.") from exc

@router.get("/whatsapp/status")
def whatsapp_status(): return _wa_request("GET","/status")
@router.post("/whatsapp/connect")
def whatsapp_connect(): return _wa_request("POST","/connect",{})
@router.post("/whatsapp/disconnect")
def whatsapp_disconnect(): return _wa_request("POST","/disconnect",{})
@router.get("/whatsapp/chats")
def whatsapp_chats(): return _wa_request("GET","/chats")
@router.get("/whatsapp/messages")
def whatsapp_messages(phone: str): return _wa_request("GET","/messages?phone="+phone)
@router.post("/whatsapp/send")
def whatsapp_send(payload: dict): return _wa_request("POST","/send",payload)

@router.get("/whatsapp/campaigns")
def whatsapp_campaigns(): return _wa_request("GET","/campaigns")
@router.post("/whatsapp/campaigns", status_code=202)
def whatsapp_create_campaign(payload: dict): return _wa_request("POST","/campaigns",payload)
@router.post("/whatsapp/campaigns/{campaign_id}/cancel")
def whatsapp_cancel_campaign(campaign_id: int): return _wa_request("POST",f"/campaigns/{campaign_id}/cancel",{})
