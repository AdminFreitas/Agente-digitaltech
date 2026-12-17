/* Central de Atendimento Omnichannel — DigitalTech */
(() => {
  "use strict";
  const API="/api/omnichannel";
  const state={items:[],selected:null,detail:null,channels:[],filter:{search:"",channel:"",status:"",read:""},loading:false};
  const $=id=>document.getElementById(id);
  const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const channelNames={whatsapp:"WhatsApp",instagram:"Instagram Direct",facebook:"Facebook Messenger",tiktok:"TikTok",email:"E-mail"};
  const channelIcons={whatsapp:"◉",instagram:"◎",facebook:"f",tiktok:"♪",email:"✉"};
  const statusNames={new:"Nova",pending:"Pendente",in_progress:"Em atendimento",waiting_customer:"Aguardando cliente",resolved:"Resolvida",archived:"Arquivada"};
  const dateLabel=value=>{if(!value)return "Sem data";const d=new Date(value);return Number.isNaN(d.getTime())?"":d.toLocaleString("pt-BR",{dateStyle:"short",timeStyle:"short"});};
  async function request(path,options={}) {
    const response=await fetch(API+path,{credentials:"same-origin",headers:{"Content-Type":"application/json",...(options.headers||{})},...options});
    const data=await response.json().catch(()=>({}));
    if(!response.ok)throw new Error(data.detail||"Falha ao consultar a Central Omnichannel.");
    return data;
  }
  function channelStatus(){return state.channels.map(c=>'<span class="omni-channel-state"><b>'+esc(channelIcons[c.channel])+'</b>'+esc(c.label)+'<i class="'+(c.status==="configured"?"ok":"off")+'">'+(c.status==="configured"?"Configurado":"Não conectado")+'</i></span>').join("");}
  function stats(counts={}) {
    return '<div class="omni-stats">'+[
      ["Todas",counts.all_count??0,"all"],["Não visualizadas",counts.unread_count??0,"unread"],
      ["Pendentes",counts.open_count??0,"pending"],["Resolvidas",counts.resolved_count??0,"resolved"]
    ].map(([label,value,key])=>'<button class="omni-stat '+(state.filter.read==="false"&&key==="unread"?"active":"")+'" data-stat="'+key+'"><strong>'+Number(value)+'</strong><span>'+label+'</span></button>').join("")+'</div>';
  }
  function card(item) {
    const active=Number(state.selected)===Number(item.id);
    return '<button class="omni-conversation '+(active?"selected ":"")+(item.is_read?"":"unread")+'" data-open="'+item.id+'">'+
      '<div class="omni-avatar">'+esc((item.display_name||"?").trim().slice(0,1).toUpperCase())+'</div>'+
      '<div class="omni-card-main"><div class="omni-card-top"><b>'+esc(item.display_name||"Contato sem nome")+'</b><time>'+esc(dateLabel(item.last_message_at))+'</time></div>'+
      '<div class="omni-card-channel"><span>'+esc(channelIcons[item.channel]||"•")+' '+esc(channelNames[item.channel]||item.channel)+'</span>'+
      '<span class="omni-status '+esc(item.status)+'">'+esc(statusNames[item.status]||item.status)+'</span></div>'+
      '<p>'+esc(item.last_message_preview||"Sem conteúdo de mensagem")+'</p>'+
      '<div class="omni-card-bottom"><span>'+(item.is_read?"Visualizada":"Não visualizada")+'</span><span>'+Number(item.message_count||0)+' mensagens</span></div></div></button>';
  }
  function detailMarkup(detail) {
    if(!detail)return '<div class="omni-detail-empty"><div>◌</div><b>Selecione uma conversa</b><span>O histórico e as opções de atendimento aparecerão aqui.</span></div>';
    const c=detail.conversation;
    const identities=(detail.identities||[]).map(i=>'<span class="omni-identity">'+esc(channelNames[i.channel]||i.channel)+': '+esc(i.username||i.display_name||i.external_id)+'</span>').join("");
    const messages=(detail.messages||[]).map(m=>'<div class="omni-message-row '+esc(m.direction)+'"><div class="omni-message '+(m.direction==="out"?"out":"")+' '+(m.direction==="internal"?"internal":"")+'">'+
      (m.direction==="internal"?'<small>NOTA INTERNA</small>':"")+'<div>'+esc(m.body|| (m.message_type==="image"?"Imagem recebida":"Mensagem sem texto"))+'</div>'+
      '<time>'+esc(dateLabel(m.occurred_at))+' · '+esc(m.delivery_status||"")+'</time></div></div>').join("");
    return '<div class="omni-detail-head"><div><span class="omni-channel-tag">'+esc(channelIcons[c.channel]||"•")+' '+esc(channelNames[c.channel]||c.channel)+'</span><h3>'+esc(c.display_name||"Contato")+'</h3><p>'+esc(c.phone||c.email||"Identificador do canal não informado")+'</p></div>'+
      '<select id="omni-status" class="form-select">'+Object.entries(statusNames).map(([k,v])=>'<option value="'+k+'" '+(c.status===k?"selected":"")+'>'+v+'</option>').join("")+'</select></div>'+
      '<div class="omni-contact-meta"><span>Responsável: '+esc(c.assigned_to||"Não atribuído")+'</span><span>Contato unificado</span>'+identities+'</div>'+
      '<div class="omni-messages" id="omni-messages">'+(messages.length?messages:'<div class="empty-state">Ainda não há mensagens nesta conversa.</div>')+'</div>'+
      '<div class="omni-composer"><div class="omni-composer-tools"><input id="omni-assignee" class="form-input" placeholder="Atribuir a atendente" value="'+esc(c.assigned_to||"")+'"><button class="btn" id="omni-assign">Atribuir</button><button class="btn" id="omni-note-toggle">Nota interna</button></div>'+
      '<textarea id="omni-reply" class="form-textarea" rows="3" placeholder="Escreva sua resposta..."></textarea>'+
      '<div class="omni-composer-footer"><span>Canal de resposta: '+esc(channelNames[c.channel]||c.channel)+'</span><button class="btn btn-primary" id="omni-send">Enviar resposta</button></div>'+
      '<div class="omni-note-box hidden" id="omni-note-box"><textarea id="omni-note" class="form-textarea" rows="2" placeholder="Nota visível somente para a equipe"></textarea><button class="btn" id="omni-save-note">Salvar nota</button></div></div>';
  }
  async function loadInbox() {
    state.loading=true;
    const params=new URLSearchParams({limit:"150"});
    if(state.filter.search)params.set("search",state.filter.search);
    if(state.filter.channel)params.set("channel",state.filter.channel);
    if(state.filter.status)params.set("status",state.filter.status);
    if(state.filter.read!=="")params.set("read",state.filter.read);
    const data=await request("/inbox?"+params.toString());
    state.items=data.items||[];
    $("omni-stats").innerHTML=stats(data.counts);
    $("omni-list-count").textContent=data.total+" conversas";
    $("omni-list").innerHTML=state.items.length?state.items.map(card).join(""):'<div class="omni-empty"><b>Nenhuma conversa encontrada</b><span>Quando um canal receber mensagens e estiver integrado, as conversas aparecerão aqui.</span></div>';
    state.loading=false;
    if(state.selected && !state.detail) await openConversation(state.selected);
  }
  async function openConversation(id) {
    state.selected=Number(id);
    state.detail=await request("/conversations/"+id);
    const item=state.items.find(x=>Number(x.id)===Number(id));if(item)item.is_read=true;
    $("omni-list").innerHTML=state.items.map(card).join("");
    $("omni-detail").innerHTML=detailMarkup(state.detail);
    const box=$("omni-messages");if(box)box.scrollTop=box.scrollHeight;
  }
  async function updateConversation(patch) {
    if(!state.selected)return;
    await request("/conversations/"+state.selected,{method:"PATCH",body:JSON.stringify(patch)});
    await loadInbox();await openConversation(state.selected);
  }
  async function sendReply() {
    const input=$("omni-reply"),body=input?.value.trim();if(!body)return;
    const c=state.detail?.conversation;if(!c)return;
    const payload={body,consent_confirmed:c.channel==="whatsapp"?confirm("Confirma que este contato autorizou o recebimento de mensagens pelo WhatsApp?"):false};
    if(c.channel==="whatsapp"&&!payload.consent_confirmed)return;
    const button=$("omni-send");button.disabled=true;
    try{await request("/conversations/"+state.selected+"/reply",{method:"POST",body:JSON.stringify(payload)});input.value="";await openConversation(state.selected);await loadInbox();}
    catch(e){alert(e.message);}
    finally{if(button)button.disabled=false;}
  }
  async function saveNote() {
    const body=$("omni-note")?.value.trim();if(!body)return;
    await request("/conversations/"+state.selected+"/notes",{method:"POST",body:JSON.stringify({body})});
    await openConversation(state.selected);
  }
  function bind() {
    const root=$("content-area");
    root.addEventListener("click",async e=>{
      const target=e.target.closest("[data-open],[data-stat],#omni-assign,#omni-send,#omni-note-toggle,#omni-save-note");
      if(!target)return;
      try{
        if(target.dataset.open){await openConversation(target.dataset.open);return;}
        if(target.dataset.stat){state.filter.status=target.dataset.stat==="pending"?"pending":target.dataset.stat==="resolved"?"resolved":"";state.filter.read=target.dataset.stat==="unread"?"false":"";await loadInbox();return;}
        if(target.id==="omni-assign"){await updateConversation({assigned_to:$("omni-assignee").value.trim()||null});return;}
        if(target.id==="omni-send"){await sendReply();return;}
        if(target.id==="omni-note-toggle"){$("omni-note-box").classList.toggle("hidden");return;}
        if(target.id==="omni-save-note"){await saveNote();return;}
      }catch(err){alert(err.message);}
    });
    root.addEventListener("change",async e=>{
      if(e.target.id==="omni-channel"){state.filter.channel=e.target.value;await loadInbox();}
      if(e.target.id==="omni-status")await updateConversation({status:e.target.value});
      if(e.target.id==="omni-filter-status"){state.filter.status=e.target.value;await loadInbox();}
    });
    root.addEventListener("input",e=>{
      if(e.target.id==="omni-search"){clearTimeout(state.searchTimer);state.searchTimer=setTimeout(()=>{state.filter.search=e.target.value.trim();loadInbox().catch(err=>alert(err.message));},300);}
    });
  }
  async function render() {
    const root=$("content-area");if(!root)return;
    root.innerHTML='<div class="omni-shell"><div class="omni-heading"><div><h2>Central de Atendimento Omnichannel</h2><p>Uma caixa de entrada para todos os canais de relacionamento.</p></div><button class="btn" id="omni-refresh">↻ Atualizar</button></div>'+
      '<div class="omni-channel-status">'+
      '<div class="omni-section-caption">Integrações</div><div id="omni-channels">Verificando canais...</div></div>'+
      '<div id="omni-stats" class="omni-stats"></div>'+
      '<div class="omni-workspace"><section class="omni-list-panel"><div class="omni-list-toolbar"><input id="omni-search" class="search-box" placeholder="Buscar contato, telefone, e-mail ou mensagem...">'+
      '<select id="omni-channel" class="form-select"><option value="">Todos os canais</option>'+Object.entries(channelNames).map(([k,v])=>'<option value="'+k+'">'+v+'</option>').join("")+'</select>'+
      '<select id="omni-filter-status" class="form-select"><option value="">Todos os status</option>'+Object.entries(statusNames).map(([k,v])=>'<option value="'+k+'">'+v+'</option>').join("")+'</select></div>'+
      '<div class="omni-list-caption"><b>Conversas</b><span id="omni-list-count">Carregando...</span></div><div id="omni-list" class="omni-list"><div class="empty-state">Carregando conversas...</div></div></section>'+
      '<section id="omni-detail" class="omni-detail">'+detailMarkup(null)+'</section></div>'+
      '<p class="omni-disclaimer">Os canais sem conexão aparecem como não conectados. A caixa não exibe conversas fictícias. A resposta é habilitada somente para conectores disponíveis.</p></div>';
    state.channels=await request("/channels");
    $("omni-channels").innerHTML=channelStatus();
    bind();
    $("omni-refresh").addEventListener("click",()=>loadInbox().catch(err=>alert(err.message)));
    await loadInbox();
  }
  window.renderOmnichannelPage=()=>render().catch(err=>{const root=$("content-area");if(root)root.innerHTML='<div class="section"><div class="section-body">Não foi possível carregar a Central: '+esc(err.message)+'</div></div>';});
})();
