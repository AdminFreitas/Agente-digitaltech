import express from "express";
import pg from "pg";
import pino from "pino";
import crypto from "node:crypto";
import makeWASocket, {
  BufferJSON, Browsers, DisconnectReason, initAuthCreds,
  makeCacheableSignalKeyStore, fetchLatestBaileysVersion
} from "@whiskeysockets/baileys";

const { Pool } = pg;
const pool = new Pool({ connectionString: process.env.DATABASE_URL, ssl: { rejectUnauthorized: false } });
const app = express();
app.use(express.json({ limit: "48mb" }));
const TOKEN = process.env.WHATSAPP_SERVICE_TOKEN || "";
const SESSION = "digitaltech-main";
const logger = pino({ level: "silent" });
let sock = null;
let qr = null;
let state = "disconnected";
let lastError = null;
let campaignWorkers = new Set();

function auth(req,res,next) {
  if (!TOKEN || req.headers.authorization !== "Bearer " + TOKEN) return res.status(401).json({error:"unauthorized"});
  next();
}
const encode = value => JSON.stringify(value, BufferJSON.replacer);
const decode = value => JSON.parse(JSON.stringify(value), BufferJSON.reviver);
function encryptionKey() {
  const key=Buffer.from(process.env.WHATSAPP_AUTH_ENCRYPTION_KEY || "", "base64");
  if(key.length!==32) throw new Error("WHATSAPP_AUTH_ENCRYPTION_KEY deve ser uma chave Base64 de 32 bytes.");
  return key;
}
function seal(value) {
  const iv=crypto.randomBytes(12);
  const cipher=crypto.createCipheriv("aes-256-gcm",encryptionKey(),iv);
  const ciphertext=Buffer.concat([cipher.update(encode(value),"utf8"),cipher.final()]);
  return JSON.stringify({encrypted:true,iv:iv.toString("base64"),tag:cipher.getAuthTag().toString("base64"),data:ciphertext.toString("base64")});
}
function unseal(record) {
  const envelope=typeof record==="string"?JSON.parse(record):record;
  if(!envelope?.encrypted) throw new Error("Registro de sessão WhatsApp sem criptografia reconhecida.");
  const decipher=crypto.createDecipheriv("aes-256-gcm",encryptionKey(),Buffer.from(envelope.iv,"base64"));
  decipher.setAuthTag(Buffer.from(envelope.tag,"base64"));
  const plaintext=Buffer.concat([decipher.update(Buffer.from(envelope.data,"base64")),decipher.final()]).toString("utf8");
  return JSON.parse(plaintext,BufferJSON.reviver);
}

async function authState() {
  const row = await pool.query("SELECT value FROM crm_whatsapp_auth_state WHERE session_id=$1 AND key_type='creds' AND key_id='main'",[SESSION]);
  const creds = row.rowCount ? unseal(row.rows[0].value) : initAuthCreds();
  const keys = {
    async get(type, ids) {
      if (!ids.length) return {};
      const result = await pool.query(
        "SELECT key_id,value FROM crm_whatsapp_auth_state WHERE session_id=$1 AND key_type=$2 AND key_id=ANY($3::text[])",
        [SESSION,type,ids]
      );
      const found = Object.fromEntries(result.rows.map(r => [r.key_id, unseal(r.value)]));
      return Object.fromEntries(ids.filter(id => found[id] !== undefined).map(id => [id,found[id]]));
    },
    async set(data) {
      const client = await pool.connect();
      try {
        await client.query("BEGIN");
        for (const [type, values] of Object.entries(data)) {
          for (const [id, value] of Object.entries(values)) {
            if (value == null) {
              await client.query("DELETE FROM crm_whatsapp_auth_state WHERE session_id=$1 AND key_type=$2 AND key_id=$3",[SESSION,type,id]);
            } else {
              await client.query(
                "INSERT INTO crm_whatsapp_auth_state(session_id,key_type,key_id,value) VALUES($1,$2,$3,$4::jsonb) ON CONFLICT(session_id,key_type,key_id) DO UPDATE SET value=EXCLUDED.value,atualizado_em=NOW()",
                [SESSION,type,id,seal(value)]
              );
            }
          }
        }
        await client.query("COMMIT");
      } catch(e) { await client.query("ROLLBACK"); throw e; }
      finally { client.release(); }
    }
  };
  return { creds, keys: makeCacheableSignalKeyStore(keys, logger) };
}
async function saveCreds(creds) {
  await pool.query(
    "INSERT INTO crm_whatsapp_auth_state(session_id,key_type,key_id,value) VALUES($1,'creds','main',$2::jsonb) ON CONFLICT(session_id,key_type,key_id) DO UPDATE SET value=EXCLUDED.value,atualizado_em=NOW()",
    [SESSION,seal(creds)]
  );
}
function normalizePhone(value) {
  let digits = String(value || "").replace(/\D/g,"");
  if (digits.startsWith("0")) digits = digits.slice(1);
  if (digits.length === 10 || digits.length === 11) digits = "55" + digits;
  if (digits.length < 12 || digits.length > 15) throw new Error("Número inválido. Use DDI + DDD + número.");
  return digits;
}
async function connect() {
  if (sock && state !== "disconnected") return;
  const auth = await authState();
  const { version } = await fetchLatestBaileysVersion();
  sock = makeWASocket({ version, auth, logger, browser: Browsers.ubuntu("DigitalTech CRM"), printQRInTerminal: false, syncFullHistory: false });
  sock.ev.on("creds.update", () => saveCreds(auth.creds).catch(e => { lastError=e.message; }));
  sock.ev.on("connection.update", update => {
    if (update.qr) { qr = update.qr; state = "awaiting_qr"; }
    if (update.connection === "open") { qr = null; state = "connected"; lastError = null; resumeCampaigns().catch(e => { lastError=e.message; }); }
    if (update.connection === "close") {
      state = "disconnected";
      const code = update.lastDisconnect?.error?.output?.statusCode;
      if (code !== DisconnectReason.loggedOut) {
        setTimeout(() => connect().catch(e => { lastError=e.message; }), 4000);
      } else { qr = null; }
    }
  });
  sock.ev.on("messages.upsert", async ({ messages, type }) => {
    if (type !== "notify") return;
    for (const msg of messages) {
      if (!msg.message || msg.key.fromMe) continue;
      const jid = msg.key.remoteJid || "";
      if (!jid.endsWith("@s.whatsapp.net")) continue;
      const phone = jid.split("@")[0];
      const content = msg.message.conversation || msg.message.extendedTextMessage?.text || msg.message.imageMessage?.caption || "";
      const mediaType = msg.message.imageMessage ? "image" : "text";
      await pool.query(
        "INSERT INTO crm_whatsapp_messages(message_id,telefone,direcao,tipo,texto,status,ocorrido_em) VALUES($1,$2,'in',$3,$4,'received',NOW()) ON CONFLICT(message_id) DO NOTHING",
        [msg.key.id,phone,mediaType,content]
      ).catch(e => { lastError=e.message; });
    }
  });
}
async function sendBlocks(phone, blocks) {
  if (!sock || state !== "connected") throw new Error("WhatsApp desconectado.");
  const digits = normalizePhone(phone);
  const jid = digits + "@s.whatsapp.net";
  for (const block of blocks) {
    if (block.type === "text" && String(block.text || "").trim()) {
      const sent = await sock.sendMessage(jid,{text:block.text});
      await pool.query("INSERT INTO crm_whatsapp_messages(message_id,telefone,direcao,tipo,texto,status) VALUES($1,$2,'out','text',$3,'sent') ON CONFLICT(message_id) DO NOTHING",[sent.key.id,digits,block.text]);
    } else if (block.type === "image") {
      const buffer = Buffer.from(block.content_base64 || "", "base64");
      if (!buffer.length || buffer.length > 5*1024*1024) throw new Error("Imagem inválida ou acima de 5 MB.");
      const sent = await sock.sendMessage(jid,{image:buffer,mimetype:block.mime_type || "image/jpeg",caption:block.caption || ""});
      await pool.query("INSERT INTO crm_whatsapp_messages(message_id,telefone,direcao,tipo,texto,status) VALUES($1,$2,'out','image',$3,'sent') ON CONFLICT(message_id) DO NOTHING",[sent.key.id,digits,block.caption || ""]);
    }
    await new Promise(resolve => setTimeout(resolve, 900));
  }
}
async function runCampaign(id) {
  if (campaignWorkers.has(id)) return;
  campaignWorkers.add(id);
  try {
    await pool.query("UPDATE crm_whatsapp_campaigns SET status='sending' WHERE id=$1 AND status='queued'",[id]);
    while (true) {
      const campaign = await pool.query("SELECT status,conteudo FROM crm_whatsapp_campaigns WHERE id=$1",[id]);
      if (!campaign.rowCount || campaign.rows[0].status === "cancelled") break;
      const next = await pool.query("SELECT id,telefone FROM crm_whatsapp_campaign_recipients WHERE campanha_id=$1 AND status='pending' ORDER BY id LIMIT 1",[id]);
      if (!next.rowCount) break;
      const item = next.rows[0];
      try {
        await sendBlocks(item.telefone,campaign.rows[0].conteudo);
        await pool.query("UPDATE crm_whatsapp_campaign_recipients SET status='sent',enviado_em=NOW() WHERE id=$1",[item.id]);
        await pool.query("UPDATE crm_whatsapp_campaigns SET enviados=enviados+1 WHERE id=$1",[id]);
      } catch(e) {
        await pool.query("UPDATE crm_whatsapp_campaign_recipients SET status='failed',erro=$2 WHERE id=$1",[item.id,String(e.message).slice(0,500)]);
        await pool.query("UPDATE crm_whatsapp_campaigns SET falhas=falhas+1 WHERE id=$1",[id]);
      }
      await new Promise(resolve => setTimeout(resolve, 1800));
    }
    await pool.query("UPDATE crm_whatsapp_campaigns SET status=CASE WHEN status='cancelled' THEN status ELSE 'completed' END,concluido_em=NOW() WHERE id=$1",[id]);
  } finally { campaignWorkers.delete(id); }
}

app.get("/health",(_,res)=>res.json({status:"ok"}));
app.use(auth);
app.get("/status",(_,res)=>res.json({status:state,qr,error:lastError}));
app.post("/connect",async(_,res)=>{ try { await connect(); res.json({ok:true,status:state}); } catch(e) { lastError=e.message; res.status(502).json({error:"Não foi possível iniciar a conexão."}); }});
app.post("/disconnect",async(_,res)=>{
  try { if (sock) await sock.logout(); sock=null; qr=null; state="disconnected";
    await pool.query("DELETE FROM crm_whatsapp_auth_state WHERE session_id=$1",[SESSION]);
    res.json({ok:true,status:state});
  } catch(e) { res.status(502).json({error:"Falha ao desconectar."}); }
});
app.get("/chats",async(_,res)=>{
  const rows=await pool.query("SELECT telefone,MAX(ocorrido_em) ultima_mensagem,(ARRAY_AGG(texto ORDER BY ocorrido_em DESC))[1] ultima_previa FROM crm_whatsapp_messages GROUP BY telefone ORDER BY MAX(ocorrido_em) DESC LIMIT 100");
  res.json(rows.rows);
});
app.get("/messages",async(req,res)=>{
  const phone=normalizePhone(req.query.phone);
  const rows=await pool.query("SELECT id,message_id,telefone,direcao,tipo,texto,status,ocorrido_em FROM crm_whatsapp_messages WHERE telefone=$1 ORDER BY ocorrido_em DESC LIMIT 100",[phone]);
  res.json(rows.rows.reverse());
});
app.post("/send",async(req,res)=>{
  try {
    if (req.body.consent_confirmed !== true) return res.status(422).json({error:"Confirme a autorização do contato."});
    const phone=normalizePhone(req.body.phone); const blocks=req.body.blocks;
    if (!Array.isArray(blocks) || !blocks.length || blocks.length>12) return res.status(422).json({error:"Conteúdo inválido."});
    await sendBlocks(phone,blocks); res.json({ok:true});
  } catch(e) { res.status(422).json({error:e.message}); }
});
app.post("/campaigns",async(req,res)=>{
  try {
    if (state !== "connected") return res.status(409).json({error:"Conecte o WhatsApp pelo QR Code antes de iniciar o disparo."});
    if (req.body.consent_confirmed !== true) return res.status(422).json({error:"Confirme o consentimento dos destinatários."});
    if (!Array.isArray(req.body.recipients) || !req.body.recipients.length || req.body.recipients.length>300) return res.status(422).json({error:"Informe de 1 a 300 números."});
    if (!Array.isArray(req.body.blocks) || !req.body.blocks.length) return res.status(422).json({error:"Mensagem vazia."});
    const recipients=[...new Set(req.body.recipients.map(normalizePhone))];
    const client=await pool.connect(); let id;
    try {
      await client.query("BEGIN");
      const c=await client.query("INSERT INTO crm_whatsapp_campaigns(total_destinatarios,conteudo) VALUES($1,$2::jsonb) RETURNING id",[recipients.length,JSON.stringify(req.body.blocks)]); id=c.rows[0].id;
      for(const phone of recipients) await client.query("INSERT INTO crm_whatsapp_campaign_recipients(campanha_id,telefone) VALUES($1,$2)",[id,phone]);
      await client.query("COMMIT");
    } catch(e) { await client.query("ROLLBACK"); throw e; } finally { client.release(); }
    runCampaign(id).catch(e=>{ lastError=e.message; });
    res.status(202).json({id,status:"queued",total:recipients.length});
  } catch(e) { res.status(422).json({error:e.message}); }
});
app.get("/campaigns",async(_,res)=>{ const r=await pool.query("SELECT id,status,total_destinatarios,enviados,falhas,criado_em,concluido_em FROM crm_whatsapp_campaigns ORDER BY id DESC LIMIT 30"); res.json(r.rows); });
app.post("/campaigns/:id/cancel",async(req,res)=>{ const r=await pool.query("UPDATE crm_whatsapp_campaigns SET status='cancelled' WHERE id=$1 AND status IN ('queued','sending') RETURNING id",[req.params.id]); if(!r.rowCount)return res.status(409).json({error:"Campanha não está em execução."}); res.json({ok:true,id:r.rows[0].id}); });

async function resumeCampaigns() {
  const pending = await pool.query("SELECT id FROM crm_whatsapp_campaigns WHERE status IN ('queued','sending') ORDER BY id");
  for (const row of pending.rows) runCampaign(row.id).catch(e => { lastError=e.message; });
}

const port=Number(process.env.PORT || 3000);
app.listen(port,"0.0.0.0",async()=>{
  console.log("DigitalTech WhatsApp bridge listening on "+port);
  try {
    const saved = await pool.query("SELECT 1 FROM crm_whatsapp_auth_state WHERE session_id=$1 AND key_type='creds' AND key_id='main'",[SESSION]);
    if (saved.rowCount) await connect();
  } catch(e) { lastError=e.message; }
});
