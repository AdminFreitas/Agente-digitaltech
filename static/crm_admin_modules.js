/* Módulos administrativos ligados às tabelas reais do Neon. */
(function(){
 "use strict";
 const esc=v=>String(v==null?"":v).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
 const date=v=>v?new Intl.DateTimeFormat("pt-BR",{dateStyle:"short",timeStyle:"short"}).format(new Date(v)):"—";
 async function api(path,options){
  const r=await fetch(path,Object.assign({credentials:"same-origin",cache:"no-store"},options||{}));
  const d=await r.json().catch(()=>({}));
  if(!r.ok)throw new Error(d.detail||"Falha na API");
  return d;
 }
 function start(page,title,sub){
  if(typeof state!=="undefined")state.currentPage=page;
  document.querySelectorAll(".nav-item").forEach(n=>n.classList.toggle("active",n.dataset.page===page));
  const t=document.getElementById("page-title"),s=document.getElementById("page-subtitle"),root=document.getElementById("content-area");
  if(t)t.textContent=title;if(s)s.textContent=sub;
  if(root)root.innerHTML='<div class="section"><div class="section-body"><div class="empty-state">Carregando...</div></div></div>';
  return root;
 }
 function error(root,e){if(root)root.innerHTML='<div class="section"><div class="section-body"><div class="empty-state"><strong>Erro ao carregar.</strong><p>'+esc(e.message)+'</p><button class="btn" onclick="crmRefreshModule()">Tentar novamente</button></div></div></div>';}
 function rows(headers,items,empty){return items.length?'<div style="overflow-x:auto"><table class="data-table"><thead><tr>'+headers.map(x=>'<th>'+esc(x)+'</th>').join("")+'</tr></thead><tbody>'+items.join("")+'</tbody></table></div>':'<div class="empty-state">'+esc(empty)+'</div>';}
 async function readers(){
  const root=start("cadastros-leitores","Leitores cadastrados","Assinantes e preferências de comunicação");
  try{
   const data=await api("/api/management/subscribers?limite=500");
   const list=data.map(x=>'<tr><td>'+esc(x.nome||"Sem nome")+'</td><td>'+esc(x.email||"—")+'</td><td>'+esc(x.telefone||"—")+'</td><td>'+esc(x.origem||"—")+'</td><td>'+ (x.confirmado?"Confirmado":"Pendente")+'</td><td>'+(x.ativo?"Ativo":"Inativo")+'</td><td><button class="btn" onclick="crmToggleSubscriber('+x.id+','+(!x.ativo)+')">'+(x.ativo?"Desativar":"Ativar")+'</button></td></tr>');
   root.innerHTML='<div class="cards-grid"><div class="card"><div class="card-title">Assinantes</div><div class="card-value">'+data.length.toLocaleString("pt-BR")+'</div><div class="card-meta">Registros reais no Neon</div></div><div class="card"><div class="card-title">Ativos</div><div class="card-value">'+data.filter(x=>x.ativo).length+'</div><div class="card-meta">Com cadastro ativo</div></div><div class="card"><div class="card-title">Confirmados</div><div class="card-value">'+data.filter(x=>x.confirmado).length+'</div><div class="card-meta">Confirmação de cadastro</div></div></div><div class="section"><div class="section-header"><span class="section-title">Base de leitores</span><button class="btn" onclick="crmRefreshModule()">↻ Atualizar</button></div><div class="section-body">'+rows(["Nome","E-mail","Telefone","Origem","Confirmação","Status","Ação"],list,"Nenhum leitor cadastrado.")+'</div></div>';
  }catch(e){error(root,e);}
 }
 window.crmToggleSubscriber=async function(id,ativo){
  try{await api("/api/management/subscribers/"+id,{method:"PATCH",headers:{"Content-Type":"application/json"},body:JSON.stringify({ativo})});window.showToast?.("Cadastro atualizado.","success");readers();}
  catch(e){window.showToast?.(e.message,"error");}
 };
 async function comments(){
  const root=start("comentarios","Comentários","Moderação de comentários do portal");
  try{
   const data=await api("/api/management/comments?limite=500");
   const list=data.map(x=>'<tr><td>'+esc(x.noticia_titulo)+'</td><td>'+esc(x.nome||"Anônimo")+'<div class="card-meta">'+esc(x.email||"")+'</div></td><td>'+esc(x.conteudo)+'</td><td>'+(x.aprovado?"Aprovado":"Pendente")+'</td><td>'+esc(date(x.criado_em))+'</td><td><button class="btn" onclick="crmModerateComment('+x.id+','+(!x.aprovado)+')">'+(x.aprovado?"Reprovar":"Aprovar")+'</button> <button class="btn" onclick="crmDeleteComment('+x.id+')">Excluir</button></td></tr>');
   root.innerHTML='<div class="cards-grid"><div class="card"><div class="card-title">Comentários</div><div class="card-value">'+data.length+'</div><div class="card-meta">Registros reais no banco</div></div><div class="card"><div class="card-title">Aprovados</div><div class="card-value">'+data.filter(x=>x.aprovado).length+'</div><div class="card-meta">Visíveis no portal</div></div><div class="card"><div class="card-title">Pendentes</div><div class="card-value">'+data.filter(x=>!x.aprovado).length+'</div><div class="card-meta">Aguardando moderação</div></div></div><div class="section"><div class="section-header"><span class="section-title">Fila de moderação</span><button class="btn" onclick="crmRefreshModule()">↻ Atualizar</button></div><div class="section-body">'+rows(["Notícia","Autor","Comentário","Status","Data","Ações"],list,"Nenhum comentário recebido.")+'</div></div>';
  }catch(e){error(root,e);}
 }
 window.crmModerateComment=async function(id,aprovado){try{await api("/api/management/comments/"+id,{method:"PATCH",headers:{"Content-Type":"application/json"},body:JSON.stringify({aprovado})});window.showToast?.("Moderação salva.","success");comments();}catch(e){window.showToast?.(e.message,"error");}};
 window.crmDeleteComment=async function(id){if(!confirm("Excluir definitivamente este comentário?"))return;try{await api("/api/management/comments/"+id,{method:"DELETE"});window.showToast?.("Comentário excluído.","success");comments();}catch(e){window.showToast?.(e.message,"error");}};
 async function logs(){
  const root=start("logs","Logs do sistema","Eventos de auditoria registrados no banco");
  try{const data=await api("/api/management/logs?limite=200");const list=data.map(x=>'<tr><td>'+esc(x.id)+'</td><td>'+esc(x.acao)+'</td><td><code>'+esc(JSON.stringify(x.detalhes||{}))+'</code></td><td>'+esc(date(x.criado_em))+'</td></tr>');root.innerHTML='<div class="cards-grid"><div class="card"><div class="card-title">Eventos registrados</div><div class="card-value">'+data.length+'</div><div class="card-meta">Até 200 registros recentes</div></div></div><div class="section"><div class="section-header"><span class="section-title">Auditoria</span><button class="btn" onclick="crmRefreshModule()">↻ Atualizar</button></div><div class="section-body">'+rows(["ID","Ação","Detalhes","Data"],list,"Nenhum evento de auditoria registrado.")+'</div></div>';}catch(e){error(root,e);}
 }
 async function users(){
  const root=start("usuarios","Cadastros de usuários","Usuários do portal — identidade gerenciada pelo Neon Auth");
  try{const data=await api("/api/management/users");const list=data.map(x=>'<tr><td>'+esc(x.nome)+'</td><td>'+esc(x.email)+'</td><td>'+esc(x.nivel)+'</td><td>'+(x.ativo?"Ativo":"Inativo")+'</td><td>'+esc(date(x.ultimo_login))+'</td></tr>');root.innerHTML='<div class="cards-grid"><div class="card"><div class="card-title">Usuários</div><div class="card-value">'+data.length+'</div><div class="card-meta">Registros vinculados ao portal</div></div></div><div class="section"><div class="section-header"><span class="section-title">Usuários cadastrados</span></div><div class="section-body">'+rows(["Nome","E-mail","Nível","Status","Último acesso"],list,"Nenhum usuário do portal cadastrado.")+'</div></div><p class="form-hint">Senhas e sessões não são administradas por esta tela. A identidade é responsabilidade do Neon Auth; não há senha legada disponível no CRM.</p>';}catch(e){error(root,e);}
 }
 async function seo(){
  const root=start("seo","Configurações de SEO","Configurações persistidas no Neon");
  try{
   const data=await api("/api/management/settings"),v={};data.forEach(x=>v[x.chave]=x.valor);
   root.innerHTML='<div class="section"><div class="section-header"><span class="section-title">Configurações do portal</span></div><div class="section-body"><div class="form-grid"><div class="form-group"><label class="form-label">Nome do site</label><input class="form-input" id="crm-seo-name" maxlength="80" value="'+esc(v.site_nome||"DIGITALTECH")+'"></div><div class="form-group"><label class="form-label">Newsletter ativa</label><select class="form-select" id="crm-newsletter-active"><option value="true" '+(v.newsletter_ativa==="true"?"selected":"")+'>Sim</option><option value="false" '+(v.newsletter_ativa==="false"?"selected":"")+'>Não</option></select></div><div class="form-group"><label class="form-label">Exigir confirmação de e-mail</label><select class="form-select" id="crm-double-optin"><option value="true" '+(v.double_optin==="true"?"selected":"")+'>Sim</option><option value="false" '+(v.double_optin==="false"?"selected":"")+'>Não</option></select></div></div><div style="margin-top:18px"><button class="btn btn-primary" onclick="crmSaveSettings()">Salvar configurações</button></div></div></div><p class="form-hint">Estas são as configurações existentes no banco. Metadados SEO por artigo continuam no editor de conteúdo.</p>';
  }catch(e){error(root,e);}
 }
 window.crmSaveSettings=async function(){
  const payload={site_nome:document.getElementById("crm-seo-name").value,newsletter_ativa:document.getElementById("crm-newsletter-active").value==="true",double_optin:document.getElementById("crm-double-optin").value==="true"};
  try{await api("/api/management/settings",{method:"PATCH",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});window.showToast?.("Configurações salvas no Neon.","success");seo();}catch(e){window.showToast?.(e.message,"error");}
 };
 async function marketing(){
  const root=start("marketing","Marketing","Indicadores disponíveis no banco, sem estimativas");
  try{const d=await api("/api/management/overview"),dash=await api("/api/dashboard");root.innerHTML='<div class="cards-grid"><div class="card"><div class="card-title">Artigos</div><div class="card-value">'+dash.artigos+'</div><div class="card-meta">Total no Neon</div></div><div class="card"><div class="card-title">Notícias</div><div class="card-value">'+dash.noticias+'</div><div class="card-meta">Total no Neon</div></div><div class="card"><div class="card-title">Assinantes</div><div class="card-value">'+d.assinantes+'</div><div class="card-meta">Base de leitores</div></div><div class="card"><div class="card-title">Eventos locais</div><div class="card-value">'+d.eventos_analytics+'</div><div class="card-meta">Tabela analytics</div></div></div><div class="section"><div class="section-body"><p style="color:var(--text-secondary)">Não há dados de campanhas, custo por aquisição, conversão ou receita conectados. Esses indicadores só serão exibidos após integrar fontes reais de marketing.</p></div></div>';}catch(e){error(root,e);}
 }
 async function health(){
  const root=start("saude","Saúde do sistema","Verificação de API e banco de dados");
  try{const d=await api("/api/health");const entries=Object.entries(d).map(x=>'<tr><td>'+esc(x[0])+'</td><td>'+esc(typeof x[1]==="object"?JSON.stringify(x[1]):x[1])+'</td></tr>');root.innerHTML='<div class="section"><div class="section-header"><span class="section-title">Estado do serviço</span><button class="btn" onclick="crmRefreshModule()">↻ Verificar novamente</button></div><div class="section-body">'+rows(["Componente","Estado"],entries,"Sem dados de saúde.")+'</div></div>';}catch(e){error(root,e);}
 }
 function externalStatus(page){
  const info={
   email:["E-mail","Não configurado","O repositório não possui um publicador SMTP/serviço de e-mail funcional nem credenciais verificadas. O histórico de newsletter existe, mas não há envio ativo implementado."],
   whatsapp:["WhatsApp","Não configurado","O repositório não possui um publicador da WhatsApp Business Cloud API funcional nem credenciais verificadas. Nenhuma mensagem será simulada."],
   monetizacao:["Monetização","Sem integração","Não há dados reais de AdSense, receita ou pagamentos conectados ao Neon."],
   social:["Redes sociais","Ver integrações","Use o módulo Redes sociais para consultar publicações e a integração ativa."]
  }[page];
  const root=start(page,info[0],"Estado das integrações externas");
  root.innerHTML='<div class="cards-grid"><div class="card"><div class="card-title">Status</div><div class="card-value" style="font-size:18px">'+esc(info[1])+'</div><div class="card-meta">Nenhuma operação simulada</div></div></div><div class="section"><div class="section-header"><span class="section-title">'+esc(info[0])+'</span></div><div class="section-body"><p style="color:var(--text-secondary)">'+esc(info[2])+'</p></div></div>';
 }
 const previous=window.renderPage;
 window.renderPage=function(page){
  if(page==="cadastros-leitores"){readers();return;}
  if(page==="comentarios"){comments();return;}
  if(page==="logs"){logs();return;}
  if(page==="usuarios"){users();return;}
  if(page==="seo"){seo();return;}
  if(page==="marketing"){marketing();return;}
  if(page==="saude"){health();return;}
  if(page==="email"||page==="whatsapp"||page==="monetizacao"){externalStatus(page);return;}
  return previous.call(this,page);
 };
})();