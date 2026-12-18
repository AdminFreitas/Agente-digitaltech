/* CRM DigitalTech — módulos reais de E-mail Zoho e WhatsApp Web. */
(() => {
  "use strict";
  const API="/api/messaging";
  let emailImages=[], waImages=[], waTimer=null, waCampaign=null, subscribers=[];
  const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const toast=(m,t="info")=>window.showToast?showToast(m,t):alert(m);
  async function req(path,options={}) {
    const r=await fetch(API+path,{credentials:"same-origin",headers:{"Content-Type":"application/json",...(options.headers||{})},...options});
    const data=await r.json().catch(()=>({}));
    if(!r.ok) throw new Error(data.detail||data.error||"Falha na operação.");
    return data;
  }
  async function loadSubscribers(){
    try { subscribers=await fetch("/api/management/subscribers",{credentials:"same-origin"}).then(r=>r.ok?r.json():[]); }
    catch(_) { subscribers=[]; }
  }
  function parseList(text,kind){
    const values=text.split(/[\r\n,;\t]+/).map(x=>x.trim().replace(/^["']|["']$/g,"")).filter(Boolean);
    const filtered=values.filter(x=>kind==="email"?/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(x):/^[+\d()\s.-]{10,20}$/.test(x));
    return [...new Set(filtered.map(x=>kind==="email"?x.toLowerCase():x.replace(/\D/g,"")))];
  }
  async function readListFile(file,kind){
    if(!file) return [];
    if(file.size>5*1024*1024) throw new Error("Arquivo de lista acima de 5 MB.");
    if(/\.xlsx?$/i.test(file.name)){
      if(!window.XLSX){
        await new Promise((resolve,reject)=>{
          const script=document.createElement("script");
          script.src="https://cdn.jsdelivr.net/npm/xlsx@0.18.5/dist/xlsx.full.min.js";
          script.onload=resolve;script.onerror=()=>reject(new Error("Não foi possível carregar o leitor de Excel."));
          document.head.appendChild(script);
        });
      }
      const workbook=window.XLSX.read(await file.arrayBuffer(),{type:"array"});
      const values=[];
      for(const name of workbook.SheetNames){
        const rows=window.XLSX.utils.sheet_to_json(workbook.Sheets[name],{header:1,raw:false});
        rows.forEach(row=>row.forEach(value=>values.push(String(value??""))));
      }
      return parseList(values.join("\n"),kind);
    }
    return parseList(await file.text(),kind);
  }
  async function readImages(files,channel){
    const out=[];
    for(const file of [...files]){
      if(!file.type.startsWith("image/")||file.size>5*1024*1024) throw new Error("Use imagens de até 5 MB.");
      const data=await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(String(r.result).split(",")[1]);r.onerror=reject;r.readAsDataURL(file);});
      out.push({filename:file.name,mime_type:file.type,content_base64:data,position:channel==="email"?"after":"after"});
    }
    return out;
  }
  function blocksFor(text,images){
    const before=images.filter(x=>x.position==="before").map(x=>({type:"image",...x}));
    const middle=images.filter(x=>x.position==="middle").map(x=>({type:"image",...x}));
    const after=images.filter(x=>x.position==="after").map(x=>({type:"image",...x}));
    const lines=String(text||"").split(/\n/);
    const textBlocks=[];
    if(lines[0]?.trim()) textBlocks.push({type:"text",text:lines.shift()});
    if(middle.length) textBlocks.push(...middle);
    const rest=lines.join("\n").trim();
    if(rest) textBlocks.push({type:"text",text:rest});
    return [...before,...textBlocks,...after];
  }
  function previewMarkup(text,images){
    const blocks=blocksFor(text,images);
    if(!blocks.length)return '<span class="form-hint">A pré-visualização aparecerá aqui.</span>';
    return blocks.map(block=>block.type==="text"
      ? '<p style="white-space:pre-wrap;margin:8px 0">'+esc(block.text)+'</p>'
      : '<img alt="'+esc(block.filename)+'" style="display:block;max-width:100%;max-height:180px;object-fit:contain;margin:8px 0;border-radius:8px" src="data:'+esc(block.mime_type)+';base64,'+block.content_base64+'">'
    ).join("");
  }
  function refreshPreview(channel){
    const body=document.getElementById(channel==="email"?"crm-email-body":"crm-wa-body");
    const target=document.getElementById(channel==="email"?"crm-email-preview":"crm-wa-preview");
    if(target)target.innerHTML=previewMarkup(body?.value||"",channel==="email"?emailImages:waImages);
  }
  function refreshImageList(channel){
    const target=document.getElementById(channel==="email"?"crm-email-image-list":"crm-wa-image-list");
    if(target)target.innerHTML=imageRows(channel==="email"?emailImages:waImages,channel==="email"?"emailImages":"waImages");
    refreshPreview(channel);
  }
  function imageRows(images,id){
    const setter=id==="emailImages"?"setEmailImagePosition":"setWaImagePosition";
    const remover=id==="emailImages"?"removeEmailImage":"removeWaImage";
    return images.map((im,i)=>'<div class="card-meta" style="display:flex;gap:8px;align-items:center;margin:6px 0"><span>'+esc(im.filename)+'</span><select class="form-select" style="max-width:150px" onchange="'+setter+'('+i+',this.value)"><option value="before" '+(im.position==="before"?"selected":"")+'>Antes do texto</option><option value="middle" '+(im.position==="middle"?"selected":"")+'>No meio do texto</option><option value="after" '+(im.position==="after"?"selected":"")+'>Depois do texto</option></select><button class="btn" onclick="'+remover+'('+i+')">Remover</button></div>').join("");
  }
  window.setEmailImagePosition=(i,v)=>{if(emailImages[i])emailImages[i].position=v;refreshPreview("email");};
  window.setWaImagePosition=(i,v)=>{if(waImages[i])waImages[i].position=v;refreshPreview("wa");};
  window.removeEmailImage=i=>{emailImages.splice(i,1);refreshImageList("email");};
  window.removeWaImage=i=>{waImages.splice(i,1);refreshImageList("wa");};
  window.addEventListener("crm:authenticated",()=>{ if(window.state?.currentPage==="email")renderEmail(); if(window.state?.currentPage==="whatsapp")renderWhatsapp(); });

  async function renderEmail(){
    emailImages=[];
    const root=document.getElementById("content-area"); if(!root)return;
    let status={configured:false,sender:"digitaltech.digital@zohomail.com"};
    try{status=await req("/email/status");}catch(e){}
    await loadSubscribers();
    const eligible=subscribers.filter(s=>s.ativo&&s.confirmado&&s.receber_email&&s.email);
    root.innerHTML=`
      <section class="section"><div class="section-header"><span class="section-title">E-mail profissional — Zoho</span><span class="status-pill ${status.configured?"online":"warning"}">${status.configured?"SMTP configurado":"Aguardando credenciais"}</span></div>
      <div class="section-body"><p class="form-hint">Remetente: <b>${esc(status.sender)}</b>. O envio só será habilitado após configurar a senha de aplicativo do Zoho no servidor.</p>
      <div class="form-grid">
        <div class="form-group"><label class="form-label">Destinatários cadastrados com autorização (${eligible.length})</label><select class="form-select" id="crm-email-list"><option value="subscribers">Todos os inscritos autorizados</option><option value="import">Usar arquivo importado</option></select></div>
        <div class="form-group"><label class="form-label">Importar lista CSV, TXT ou Excel</label><input type="file" class="form-input" id="crm-email-file" accept=".csv,.txt,.xlsx,text/csv,text/plain,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"><span class="form-hint">Um endereço por linha ou coluna email (.csv, .txt ou .xlsx). Até 500 por campanha.</span><div id="crm-email-file-count" class="form-hint"></div></div>
        <div class="form-group full-width"><label class="form-label">Assunto</label><input class="form-input" id="crm-email-subject" maxlength="250" placeholder="Assunto do e-mail"></div>
        <div class="form-group full-width"><label class="form-label">Mensagem</label><textarea class="form-textarea" id="crm-email-body" rows="8" placeholder="Escreva o conteúdo da mensagem..."></textarea></div>
        <div class="form-group full-width"><label class="form-label">Imagens (até 8, 5 MB cada)</label><input type="file" class="form-input" id="crm-email-images" accept="image/*" multiple><div id="crm-email-image-list"></div><label class="form-label" style="margin-top:14px">Pré-visualização</label><div id="crm-email-preview" class="card" style="min-height:80px"></div></div>
      </div>
      <label style="display:flex;gap:8px;align-items:flex-start;margin-top:12px"><input type="checkbox" id="crm-email-consent"><span>Confirmo que todos os destinatários da lista importada autorizaram o recebimento e que a mensagem identificará o remetente e permitirá solicitar descadastramento.</span></label>
      <div style="display:flex;gap:8px;margin-top:16px"><button class="btn btn-primary" id="crm-email-send" ${status.configured?"":"disabled"}>Criar e enviar campanha</button><button class="btn" id="crm-email-refresh">Atualizar campanhas</button></div>
      <div id="crm-email-result" class="form-hint" style="margin-top:12px"></div></div></section>
      <section class="section"><div class="section-header"><span class="section-title">Histórico de campanhas</span></div><div class="section-body"><div id="crm-email-campaigns">Carregando...</div></div></section>`;
    const file=document.getElementById("crm-email-file");
    file.onchange=async()=>{const f=file.files[0];if(!f)return;const vals=await readListFile(f,"email");document.getElementById("crm-email-file-count").textContent=vals.length+" e-mails válidos encontrados.";file.dataset.recipients=JSON.stringify(vals);};
    document.getElementById("crm-email-images").onchange=async e=>{try{emailImages=await readImages(e.target.files,"email");refreshImageList("email");}catch(err){toast(err.message,"error");}};
    document.getElementById("crm-email-body").oninput=()=>refreshPreview("email");
    refreshPreview("email");
    document.getElementById("crm-email-send").onclick=async()=>{
      const button=document.getElementById("crm-email-send");button.disabled=true;
      try{
        const mode=document.getElementById("crm-email-list").value;
        const recipients=mode==="import"?JSON.parse(file.dataset.recipients||"[]"):eligible.map(s=>s.email);
        if(!recipients.length)throw new Error("Nenhum destinatário autorizado ou importado.");
        const payload={subject:document.getElementById("crm-email-subject").value.trim(),body:document.getElementById("crm-email-body").value,recipients,images:emailImages,consent_confirmed:document.getElementById("crm-email-consent").checked};
        const result=await req("/email/campaigns",{method:"POST",body:JSON.stringify(payload)});
        document.getElementById("crm-email-result").textContent="Campanha #"+result.id+" criada para "+result.total+" destinatários.";
        toast("Campanha de e-mail adicionada à fila.","success");loadEmailCampaigns();
      }catch(e){toast(e.message,"error");}finally{button.disabled=false;}
    };
    document.getElementById("crm-email-refresh").onclick=loadEmailCampaigns;
    loadEmailCampaigns();
  }
  async function loadEmailCampaigns(){
    const el=document.getElementById("crm-email-campaigns");if(!el)return;
    try{const rows=await req("/email/campaigns");el.innerHTML=rows.length?'<table class="data-table"><thead><tr><th>Campanha</th><th>Status</th><th>Destinatários</th><th>Enviados</th><th>Falhas</th><th></th></tr></thead><tbody>'+rows.map(x=>'<tr><td>'+esc(x.assunto)+'</td><td>'+esc(x.status)+'</td><td>'+x.total_destinatarios+'</td><td>'+x.enviados+'</td><td>'+x.falhas+'</td><td>'+(["queued","sending"].includes(x.status)?'<button class="btn" onclick="cancelEmailCampaign('+x.id+')">Interromper</button>':'')+'</td></tr>').join("")+'</tbody></table>':'Nenhuma campanha registrada.';}catch(e){el.textContent=e.message;}
  }
  window.cancelEmailCampaign=async id=>{try{await req("/email/campaigns/"+id+"/cancel",{method:"POST",body:"{}"});loadEmailCampaigns();}catch(e){toast(e.message,"error");}};

  async function renderWhatsapp(){
    waImages=[];
    const root=document.getElementById("content-area");if(!root)return;
    await loadSubscribers();
    const eligible=subscribers.filter(s=>s.ativo&&s.confirmado&&s.receber_whatsapp&&s.telefone);
    let status={status:"disconnected"};
    try{status=await req("/whatsapp/status");}catch(e){status={status:"unavailable",error:e.message};}
    root.innerHTML=`
      <section class="section"><div class="section-header"><span class="section-title">WhatsApp comum — conexão pelo QR Code</span><span class="status-pill ${status.status==="connected"?"online":"warning"}">${esc(status.status||"desconectado")}</span></div>
      <div class="section-body"><p class="form-hint">Conexão não oficial com WhatsApp Web. A sessão fica armazenada no PostgreSQL; disponibilidade depende do serviço WhatsApp independente.</p>
      <div style="display:flex;gap:10px;align-items:flex-start;flex-wrap:wrap"><div><canvas id="crm-wa-qr" width="220" height="220" style="background:#fff;border-radius:8px"></canvas><div id="crm-wa-qr-label" class="form-hint">${status.status==="connected"?"WhatsApp conectado":status.status==="awaiting_qr"?"Leia o QR Code com o celular":"Clique em conectar para gerar o QR Code."}</div></div>
      <div style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn btn-primary" id="crm-wa-connect">Conectar / Gerar QR Code</button><button class="btn" id="crm-wa-disconnect">Desconectar</button><button class="btn" id="crm-wa-refresh">Atualizar status</button></div></div>
      </div></section>
      <section class="section"><div class="section-header"><span class="section-title">Enviar mensagem</span></div><div class="section-body"><div class="form-grid">
      <div class="form-group"><label class="form-label">Destinatários cadastrados autorizados (${eligible.length})</label><select class="form-select" id="crm-wa-target"><option value="subscribers">Todos os contatos autorizados</option><option value="single">Número individual</option><option value="import">Lista importada</option></select></div>
      <div class="form-group"><label class="form-label">Número individual</label><input class="form-input" id="crm-wa-phone" placeholder="5521999999999"></div>
      <div class="form-group"><label class="form-label">Importar números CSV, TXT ou Excel</label><input type="file" class="form-input" id="crm-wa-file" accept=".csv,.txt,.xlsx,text/csv,text/plain,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"><div class="form-hint" id="crm-wa-file-count"></div></div>
      <div class="form-group full-width"><label class="form-label">Texto da mensagem</label><textarea class="form-textarea" id="crm-wa-body" rows="6" placeholder="Escreva a mensagem..."></textarea></div>
      <div class="form-group full-width"><label class="form-label">Imagens (até 8, 5 MB cada)</label><input type="file" class="form-input" id="crm-wa-images" accept="image/*" multiple><div id="crm-wa-image-list"></div><label class="form-label" style="margin-top:14px">Pré-visualização</label><div id="crm-wa-preview" class="card" style="min-height:80px"></div></div></div>
      <label style="display:flex;gap:8px;align-items:flex-start;margin-top:12px"><input type="checkbox" id="crm-wa-consent"><span>Confirmo que os contatos autorizaram receber mensagens no WhatsApp. Não enviarei mensagens não solicitadas.</span></label>
      <div style="display:flex;gap:8px;margin-top:16px"><button class="btn btn-primary" id="crm-wa-send">Enviar / iniciar disparo</button><button class="btn" id="crm-wa-refresh-campaigns">Atualizar disparos</button></div><div id="crm-wa-result" class="form-hint" style="margin-top:12px"></div></div></section>
      <section class="section"><div class="section-header"><span class="section-title">Conversas recentes</span><button class="btn" id="crm-wa-chats-refresh">Atualizar</button></div><div class="section-body"><div id="crm-wa-chats">Carregando...</div></div></section>
      <section class="section"><div class="section-header"><span class="section-title">Histórico de disparos</span></div><div class="section-body"><div id="crm-wa-campaigns">Carregando...</div></div></section>`;
    if(status.qr)drawQr(status.qr);
    document.getElementById("crm-wa-connect").onclick=async()=>{try{await req("/whatsapp/connect",{method:"POST",body:"{}"});toast("Solicitação de conexão enviada. Aguarde o QR Code.","success");pollWa();}catch(e){toast(e.message,"error");}};
    document.getElementById("crm-wa-disconnect").onclick=async()=>{try{await req("/whatsapp/disconnect",{method:"POST",body:"{}"});toast("Sessão desconectada.","success");pollWa();}catch(e){toast(e.message,"error");}};
    document.getElementById("crm-wa-refresh").onclick=pollWa;
    document.getElementById("crm-wa-images").onchange=async e=>{try{waImages=await readImages(e.target.files,"wa");refreshImageList("wa");}catch(err){toast(err.message,"error");}};
    document.getElementById("crm-wa-body").oninput=()=>refreshPreview("wa");
    refreshPreview("wa");
    const file=document.getElementById("crm-wa-file");
    file.onchange=async()=>{if(!file.files[0])return;const nums=await readListFile(file.files[0],"phone");document.getElementById("crm-wa-file-count").textContent=nums.length+" números válidos encontrados.";file.dataset.recipients=JSON.stringify(nums);};
    document.getElementById("crm-wa-send").onclick=async()=>{
      const sendButton=document.getElementById("crm-wa-send");sendButton.disabled=true;
      try{
        const mode=document.getElementById("crm-wa-target").value;
        const recipients=mode==="single"?[document.getElementById("crm-wa-phone").value]:mode==="import"?JSON.parse(file.dataset.recipients||"[]"):eligible.map(s=>s.telefone);
        if(!recipients.length)throw new Error("Nenhum destinatário válido.");
        const body=document.getElementById("crm-wa-body").value;
        const blocks=blocksFor(body,waImages);
        if(!blocks.length)throw new Error("Escreva uma mensagem ou anexe uma imagem.");
        const consent=document.getElementById("crm-wa-consent").checked;
        if(!consent)throw new Error("Confirme a autorização dos destinatários.");
        let result;
        if(mode==="single") result=await req("/whatsapp/send",{method:"POST",body:JSON.stringify({phone:recipients[0],blocks,consent_confirmed:true})});
        else result=await req("/whatsapp/campaigns",{method:"POST",body:JSON.stringify({recipients,blocks,consent_confirmed:true})});
        document.getElementById("crm-wa-result").textContent=mode==="single"?"Mensagem enviada.":"Disparo #"+result.id+" criado para "+result.total+" números.";
        toast("Solicitação de envio processada.","success");loadWaCampaigns();
      }catch(e){toast(e.message,"error");}finally{sendButton.disabled=false;}
    };
    document.getElementById("crm-wa-refresh-campaigns").onclick=loadWaCampaigns;
    document.getElementById("crm-wa-chats-refresh").onclick=loadWaChats;
    loadWaCampaigns();loadWaChats();pollWa();
  }
  async function drawQr(qr){
    const canvas=document.getElementById("crm-wa-qr");if(!canvas)return;
    try{
      if(!window.QRCode){await new Promise((resolve,reject)=>{const s=document.createElement("script");s.src="https://cdn.jsdelivr.net/npm/qrcode@1.5.4/build/qrcode.min.js";s.onload=resolve;s.onerror=reject;document.head.appendChild(s);});}
      await window.QRCode.toCanvas(canvas,qr,{width:220,margin:2});
    }catch(_){const ctx=canvas.getContext("2d");ctx.clearRect(0,0,220,220);document.getElementById("crm-wa-qr-label").textContent="Não foi possível desenhar o QR Code. Atualize o status.";}
  }
  async function pollWa(){
    if(!document.getElementById("crm-wa-qr")){if(waTimer)clearTimeout(waTimer);waTimer=null;return;}
    try{const s=await req("/whatsapp/status");const label=document.getElementById("crm-wa-qr-label");if(label)label.textContent=s.status==="connected"?"WhatsApp conectado":s.status==="awaiting_qr"?"Leia o QR Code no WhatsApp do celular":"Aguardando conexão.";if(s.qr)drawQr(s.qr);else{const c=document.getElementById("crm-wa-qr");if(c&&s.status==="connected")c.getContext("2d").clearRect(0,0,220,220);}const badge=document.querySelector("#content-area .section-header .status-pill");if(badge)badge.textContent=s.status;}catch(e){}
    if(waTimer)clearTimeout(waTimer);waTimer=setTimeout(pollWa,5000);
  }
  async function loadWaChats(){
    const el=document.getElementById("crm-wa-chats");if(!el)return;
    try{const rows=await req("/whatsapp/chats");el.innerHTML=rows.length?rows.map(x=>'<div class="card" style="margin-bottom:8px;cursor:pointer" onclick="openWaChat(\''+esc(x.telefone)+'\')"><b>'+esc(x.telefone)+'</b><div class="card-meta">'+esc(x.ultima_previa||"")+'</div></div>').join(""):"Nenhuma conversa recebida.";}catch(e){el.textContent=e.message;}
  }
  window.openWaChat=async phone=>{
    try{const rows=await req("/whatsapp/messages?phone="+encodeURIComponent(phone));openModal("Conversa — "+phone,rows.map(x=>'<p><b>'+(x.direcao==="in"?"Contato":"DigitalTech")+'</b>: '+esc(x.texto||"[mídia]")+'</p>').join("")+'<textarea class="form-textarea" id="crm-wa-reply" placeholder="Responder..."></textarea>', '<button class="btn btn-primary" onclick="sendWaReply(\''+esc(phone)+'\')">Enviar resposta</button>');}catch(e){toast(e.message,"error");}
  };
  window.sendWaReply=async phone=>{try{const text=document.getElementById("crm-wa-reply").value;if(!text.trim())throw new Error("Digite uma resposta.");await req("/whatsapp/send",{method:"POST",body:JSON.stringify({phone,blocks:[{type:"text",text}],consent_confirmed:true})});closeModal();toast("Resposta enviada.","success");loadWaChats();}catch(e){toast(e.message,"error");}};
  async function loadWaCampaigns(){
    const el=document.getElementById("crm-wa-campaigns");if(!el)return;
    try{const rows=await req("/whatsapp/campaigns");el.innerHTML=rows.length?'<table class="data-table"><thead><tr><th>Disparo</th><th>Status</th><th>Destinatários</th><th>Enviados</th><th>Falhas</th><th></th></tr></thead><tbody>'+rows.map(x=>'<tr><td>#'+x.id+'</td><td>'+esc(x.status)+'</td><td>'+x.total_destinatarios+'</td><td>'+x.enviados+'</td><td>'+x.falhas+'</td><td>'+(["queued","sending"].includes(x.status)?'<button class="btn" onclick="cancelWaCampaign('+x.id+')">Interromper</button>':"")+'</td></tr>').join("")+'</tbody></table>':"Nenhum disparo registrado.";}catch(e){el.textContent=e.message;}
  }
  window.cancelWaCampaign=async id=>{try{await req("/whatsapp/campaigns/"+id+"/cancel",{method:"POST",body:"{}"});loadWaCampaigns();}catch(e){toast(e.message,"error");}};
  const previous=window.renderPage;
  window.renderPage=function(page){
    if(page==="email"){renderEmail();return;}
    if(page==="whatsapp"){renderWhatsapp();return;}
    return previous.apply(this,arguments);
  };
  window.addEventListener("beforeunload",()=>{if(waTimer)clearTimeout(waTimer);});
})();