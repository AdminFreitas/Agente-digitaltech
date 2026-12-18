/* CRM Comercial DigitalTech — pipeline persistido no PostgreSQL. */
(function(){
 "use strict";
 const esc=v=>String(v==null?"":v).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
 const money=v=>Number(v||0).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
 const date=v=>v?new Intl.DateTimeFormat("pt-BR",{dateStyle:"short"}).format(new Date(v)):"—";
 const dateTime=v=>v?new Intl.DateTimeFormat("pt-BR",{dateStyle:"short",timeStyle:"short"}).format(new Date(v)):"—";
 async function api(path,options){
  const r=await fetch(path,Object.assign({credentials:"same-origin",cache:"no-store"},options||{}));
  const d=await r.json().catch(()=>({}));
  if(!r.ok)throw new Error(d.detail||d.message||("HTTP "+r.status));
  return d;
 }
 function frame(page,title,sub){
  if(typeof state!=="undefined")state.currentPage=page;
  document.querySelectorAll(".nav-item").forEach(n=>n.classList.toggle("active",n.dataset.page===page));
  const t=document.getElementById("page-title"),s=document.getElementById("page-subtitle"),root=document.getElementById("content-area");
  if(t)t.textContent=title;if(s)s.textContent=sub;
  if(root)root.innerHTML='<div class="section"><div class="section-body">Carregando CRM comercial...</div></div>';
  return root;
 }
 const input=(label,id,type="text",placeholder="",required=false)=>'<div class="form-group"><label class="form-label" for="'+id+'">'+label+'</label><input class="form-input" id="'+id+'" type="'+type+'" placeholder="'+placeholder+'" '+(required?"required":"")+'></div>';
 const select=(label,id,options)=>'<div class="form-group"><label class="form-label" for="'+id+'">'+label+'</label><select class="form-select" id="'+id+'">'+options+'</select></div>';
 const card=(label,value,detail)=>'<div class="card"><div class="card-title">'+esc(label)+'</div><div class="card-value">'+esc(value)+'</div><div class="card-meta">'+esc(detail)+'</div></div>';
 function table(headers,rows,empty){return rows.length?'<div style="overflow-x:auto"><table class="data-table"><thead><tr>'+headers.map(x=>'<th>'+esc(x)+'</th>').join("")+'</tr></thead><tbody>'+rows.join("")+'</tbody></table></div>':'<div class="empty-state">'+esc(empty)+'</div>';}
 async function renderSales(){
  const root=frame("sales-funnel","CRM Comercial","Contatos, empresas, oportunidades, etapas do funil, tarefas e histórico");
  try{
   const [summary,contacts,companies,opportunities,tasks,activities]=await Promise.all([
    api("/api/sales/overview"),api("/api/sales/contacts?limit=300"),api("/api/sales/companies?limit=300"),
    api("/api/sales/opportunities?limit=500"),api("/api/sales/tasks?limit=300"),api("/api/sales/activities?limit=100")
   ]);
   const t=summary.totals||{},stages=summary.stages||[];
   const stageOpts=stages.map(s=>'<option value="'+s.id+'">'+esc(s.name)+'</option>').join("");
   const contactOpts='<option value="">Sem contato vinculado</option>'+contacts.map(c=>'<option value="'+c.id+'">'+esc(c.display_name)+'</option>').join("");
   const companyOpts='<option value="">Sem empresa vinculada</option>'+companies.map(c=>'<option value="'+c.id+'">'+esc(c.name)+'</option>').join("");
   const oppOpts='<option value="">Sem oportunidade vinculada</option>'+opportunities.filter(o=>o.status==="open").map(o=>'<option value="'+o.id+'">'+esc(o.title)+'</option>').join("");
   const openOpps=opportunities.filter(o=>o.status==="open");
   const pipeline=stages.map(s=>{
    const items=openOpps.filter(o=>Number(o.stage_id)===Number(s.id));
    return '<section class="section" style="min-width:245px;max-width:300px;flex:1"><div class="section-header"><span class="section-title">'+esc(s.name)+'</span><span class="badge">'+items.length+'</span></div><div class="section-body" style="padding:10px"><div class="card-meta" style="margin-bottom:10px">'+money(s.pipeline_value)+' · '+s.probability+'% prob.</div>'+
     (items.length?items.map(o=>'<article class="card" style="margin-bottom:9px;padding:12px"><strong>'+esc(o.title)+'</strong><div class="card-meta">'+esc(o.contact_name||o.company_name||"Sem nome vinculado")+'</div><div style="font-weight:750;margin:8px 0">'+money(o.amount)+'</div><div class="card-meta">Previsão: '+date(o.expected_close_date)+' · '+o.probability+'%</div><select class="form-select" style="margin-top:9px" aria-label="Mover oportunidade" onchange="crmSalesMove('+o.id+',this.value)">'+stages.map(x=>'<option value="'+x.id+'" '+(x.id===o.stage_id?"selected":"")+'>'+esc(x.name)+'</option>').join("")+'</select></article>').join(""):'<div class="empty-state" style="padding:20px 5px">Nenhuma oportunidade nesta etapa.</div>')+'</div></section>';
   }).join("");
   const contactRows=contacts.map(c=>'<tr><td>'+esc(c.display_name)+'</td><td>'+esc(c.email||"—")+'</td><td>'+esc(c.phone||"—")+'</td><td>'+esc(c.company_name||"—")+'</td><td>'+esc(c.lifecycle_stage)+'</td><td>'+esc(c.source||"—")+'</td></tr>');
   const companyRows=companies.map(c=>'<tr><td>'+esc(c.name)+'</td><td>'+esc(c.industry||"—")+'</td><td>'+esc(c.email||"—")+'</td><td>'+esc(c.phone||"—")+'</td><td>'+c.contacts+'</td></tr>');
   const taskRows=tasks.map(x=>'<tr><td>'+esc(x.title)+'</td><td>'+esc(x.opportunity_title||x.contact_name||"—")+'</td><td>'+esc(x.priority)+'</td><td>'+esc(dateTime(x.due_at))+'</td><td>'+esc(x.status)+'</td><td>'+(x.status==="open"?'<button class="btn" onclick="crmSalesCompleteTask('+x.id+')">Concluir</button>':"—")+'</td></tr>');
   const activityRows=activities.map(x=>'<tr><td>'+esc(dateTime(x.created_at))+'</td><td>'+esc(x.activity_type)+'</td><td>'+esc(x.subject)+'</td><td>'+esc(x.contact_name||x.company_name||x.opportunity_title||"—")+'</td></tr>');
   root.innerHTML=
    '<div class="cards-grid">'+card("Contatos",t.contacts,"Cadastros comerciais")+
    card("Empresas",t.companies,"Organizações cadastradas")+
    card("Oportunidades abertas",t.open_opportunities,"Em andamento")+
    card("Valor do pipeline",money(t.open_value),"Soma nominal das oportunidades abertas")+
    card("Pipeline ponderado",money(t.weighted_value),"Valor × probabilidade cadastrada")+
    card("Vendas ganhas",money(t.won_value),t.won_opportunities+" oportunidades ganhas")+
    card("Tarefas abertas",t.open_tasks,"Pendências comerciais")+
    card("Tarefas atrasadas",t.overdue_tasks,"Prazo vencido e ainda aberto")+'</div>'+
    '<div class="section"><div class="section-header"><span class="section-title">Funil de vendas</span><button class="btn" onclick="crmRefreshModule()">↻ Atualizar</button></div><div class="section-body"><div style="display:flex;gap:12px;overflow-x:auto;align-items:stretch;padding-bottom:8px">'+pipeline+'</div><p class="form-hint">Arraste ainda não está habilitado: use o seletor de etapa em cada oportunidade. Ganhos e perdas são calculados a partir do estágio final.</p></div></div>'+
    '<div class="cards-grid" style="align-items:start">'+
    '<div class="section"><div class="section-header"><span class="section-title">Cadastrar contato</span></div><div class="section-body"><form id="crm-sales-contact-form" class="form-grid">'+input("Nome","sales-contact-name","text","Nome completo",true)+input("E-mail","sales-contact-email","email","contato@empresa.com")+input("Telefone","sales-contact-phone","tel","DDD + número")+select("Empresa","sales-contact-company",companyOpts)+input("Cargo","sales-contact-job")+input("Origem","sales-contact-source","text","Indicação, site, evento...")+'<div class="form-group full-width"><label class="form-label">Observações</label><textarea class="form-textarea" id="sales-contact-notes"></textarea></div><div class="form-group full-width"><button class="btn btn-primary" type="submit">Salvar contato</button></div></form></div></div>'+
    '<div class="section"><div class="section-header"><span class="section-title">Cadastrar empresa</span></div><div class="section-body"><form id="crm-sales-company-form" class="form-grid">'+input("Nome da empresa","sales-company-name","text","Razão social ou nome",true)+input("CNPJ / documento","sales-company-document")+input("Site","sales-company-website","url","https://")+input("E-mail","sales-company-email","email")+input("Telefone","sales-company-phone")+input("Segmento","sales-company-industry")+'<div class="form-group full-width"><button class="btn btn-primary" type="submit">Salvar empresa</button></div></form></div></div></div>'+
    '<div class="section"><div class="section-header"><span class="section-title">Nova oportunidade</span></div><div class="section-body"><form id="crm-sales-opportunity-form" class="form-grid">'+input("Nome da oportunidade","sales-opp-title","text","Ex.: Projeto de automação",true)+select("Contato relacionado","sales-opp-contact",contactOpts)+select("Empresa relacionada","sales-opp-company",companyOpts)+select("Etapa inicial","sales-opp-stage",stageOpts)+input("Valor estimado (R$)","sales-opp-amount","number","0")+input("Probabilidade (%)","sales-opp-probability","number","Usar probabilidade da etapa") +input("Previsão de fechamento","sales-opp-date","date")+input("Responsável","sales-opp-owner")+'<div class="form-group full-width"><label class="form-label">Descrição</label><textarea class="form-textarea" id="sales-opp-description"></textarea></div><div class="form-group full-width"><button class="btn btn-primary" type="submit">Criar oportunidade</button></div></form></div></div>'+
    '<div class="section"><div class="section-header"><span class="section-title">Nova tarefa comercial</span></div><div class="section-body"><form id="crm-sales-task-form" class="form-grid">'+input("Tarefa","sales-task-title","text","Ex.: Retornar contato",true)+input("Prazo","sales-task-due","datetime-local")+select("Oportunidade","sales-task-opp",oppOpts)+select("Contato","sales-task-contact",contactOpts)+'<div class="form-group"><label class="form-label">Prioridade</label><select class="form-select" id="sales-task-priority"><option value="normal">Normal</option><option value="high">Alta</option><option value="low">Baixa</option></select></div>'+input("Responsável","sales-task-owner")+'<div class="form-group full-width"><button class="btn btn-primary" type="submit">Criar tarefa</button></div></form></div></div>'+
    '<div class="section"><div class="section-header"><span class="section-title">Contatos</span></div><div class="section-body">'+table(["Nome","E-mail","Telefone","Empresa","Etapa","Origem"],contactRows,"Nenhum contato cadastrado ainda.")+'</div></div>'+
    '<div class="section"><div class="section-header"><span class="section-title">Empresas</span></div><div class="section-body">'+table(["Empresa","Segmento","E-mail","Telefone","Contatos"],companyRows,"Nenhuma empresa cadastrada ainda.")+'</div></div>'+
    '<div class="section"><div class="section-header"><span class="section-title">Tarefas</span></div><div class="section-body">'+table(["Tarefa","Relacionado a","Prioridade","Prazo","Status","Ação"],taskRows,"Nenhuma tarefa comercial cadastrada.")+'</div></div>'+
    '<div class="section"><div class="section-header"><span class="section-title">Histórico de atividades</span></div><div class="section-body">'+table(["Data","Tipo","Atividade","Relacionado a"],activityRows,"Nenhuma atividade registrada.")+'</div></div>'+
    '<p class="form-hint">Os formulários gravam no PostgreSQL de produção. Nenhum contato, negócio ou valor foi pré-cadastrado para simular resultados.</p>';
   const bind=(id,fn)=>document.getElementById(id)?.addEventListener("submit",async e=>{e.preventDefault();const form=e.currentTarget;const button=form.querySelector('button[type="submit"]');if(button)button.disabled=true;try{await fn();window.showToast?.("Registro salvo no CRM.","success");await renderSales();}catch(err){window.showToast?.(err.message,"error");}finally{if(button)button.disabled=false;}});
   bind("crm-sales-contact-form",async()=>{
    const company=document.getElementById("sales-contact-company").value;
    await api("/api/sales/contacts",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({display_name:document.getElementById("sales-contact-name").value,email:document.getElementById("sales-contact-email").value||null,phone:document.getElementById("sales-contact-phone").value||null,company_id:company?Number(company):null,job_title:document.getElementById("sales-contact-job").value||null,source:document.getElementById("sales-contact-source").value||null,notes:document.getElementById("sales-contact-notes").value||null})});
   });
   bind("crm-sales-company-form",async()=>{
    await api("/api/sales/companies",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({name:document.getElementById("sales-company-name").value,document:document.getElementById("sales-company-document").value||null,website:document.getElementById("sales-company-website").value||null,email:document.getElementById("sales-company-email").value||null,phone:document.getElementById("sales-company-phone").value||null,industry:document.getElementById("sales-company-industry").value||null})});
   });
   bind("crm-sales-opportunity-form",async()=>{
    const contact=document.getElementById("sales-opp-contact").value,company=document.getElementById("sales-opp-company").value;
    if(!contact&&!company)throw new Error("Selecione um contato ou uma empresa.");
    const rawProbability=document.getElementById("sales-opp-probability").value;
    await api("/api/sales/opportunities",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({title:document.getElementById("sales-opp-title").value,contact_id:contact?Number(contact):null,company_id:company?Number(company):null,stage_id:Number(document.getElementById("sales-opp-stage").value),amount:Number(document.getElementById("sales-opp-amount").value||0),probability:rawProbability===""?null:Number(rawProbability),expected_close_date:document.getElementById("sales-opp-date").value||null,owner:document.getElementById("sales-opp-owner").value||null,description:document.getElementById("sales-opp-description").value||null})});
   });
   bind("crm-sales-task-form",async()=>{
    const due=document.getElementById("sales-task-due").value,opp=document.getElementById("sales-task-opp").value,contact=document.getElementById("sales-task-contact").value;
    await api("/api/sales/tasks",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({title:document.getElementById("sales-task-title").value,due_at:due?new Date(due).toISOString():null,opportunity_id:opp?Number(opp):null,contact_id:contact?Number(contact):null,priority:document.getElementById("sales-task-priority").value,assigned_to:document.getElementById("sales-task-owner").value||null})});
   });
  }catch(e){root.innerHTML='<div class="section"><div class="section-body"><strong>Falha ao carregar o CRM comercial.</strong><p>'+esc(e.message)+'</p><button class="btn" onclick="crmRefreshModule()">Tentar novamente</button></div></div>';}
 }
 window.crmSalesMove=async function(id,stageId){try{await api("/api/sales/opportunities/"+id,{method:"PATCH",headers:{"Content-Type":"application/json"},body:JSON.stringify({stage_id:Number(stageId)})});window.showToast?.("Oportunidade movida e histórico atualizado.","success");await renderSales();}catch(e){window.showToast?.(e.message,"error");}};
 window.crmSalesCompleteTask=async function(id){try{await api("/api/sales/tasks/"+id,{method:"PATCH",headers:{"Content-Type":"application/json"},body:JSON.stringify({status:"completed"})});window.showToast?.("Tarefa concluída.","success");await renderSales();}catch(e){window.showToast?.(e.message,"error");}};
 window.crmRefreshModule=function(){if(typeof state!=="undefined"&&state.currentPage==="sales-funnel")renderSales();else if(typeof state!=="undefined"&&state.currentPage==="dashboard")renderDashboard();};
 async function renderDashboard(){
  const root=frame("dashboard","Dashboard","Indicadores consultados no banco de produção; falhas isoladas por fonte");
  const specs=[["Conteúdos","/api/dashboard"],["Módulos","/api/management/overview"],["Saúde","/api/health"],["Vendas","/api/sales/overview"]];
  const results=await Promise.allSettled(specs.map(x=>api(x[1])));
  const data={};const status=[];
  results.forEach((r,i)=>{if(r.status==="fulfilled"){data[specs[i][0]]=r.value;status.push({name:specs[i][0],ok:true,detail:"Conectado"});}else{status.push({name:specs[i][0],ok:false,detail:r.reason?.message||"Falha na consulta"});}});
  const d=data.Conteúdos||{},m=data.Módulos||{},s=data.Vendas?.totals||{};
  if(typeof state!=="undefined")state.dashboard=d;
  const value=(obj,key)=>Number(obj?.[key]||0).toLocaleString("pt-BR");
  const cards=[
   card("Artigos",value(d,"artigos"),"Registros no Neon"),
   card("Notícias",value(d,"noticias"),"Registros no Neon"),
   card("Publicados",value(d,"publicados"),"Artigos e notícias"),
   card("Em revisão",value(d,"revisao"),"Aguardando revisão"),
   card("Sinais do Radar",value(m,"sinais_radar"),value(m,"atualizacoes_radar")+" atualizações"),
   card("Publicações sociais",value(m,"publicacoes_sociais"),"Registros persistidos"),
   card("Contatos comerciais",value(s,"contacts"),"Base de contatos"),
   card("Oportunidades abertas",value(s,"open_opportunities"),"Funil de vendas"),
   card("Valor do pipeline",money(s.open_value),"Soma de oportunidades abertas"),
   card("Tarefas atrasadas",value(s,"overdue_tasks"),"Pendências comerciais")
  ];
  const healthRows=status.map(x=>'<tr><td>'+esc(x.name)+'</td><td>'+ (x.ok?'<span style="color:var(--positive)">Conectado</span>':'<span style="color:var(--warning)">Falha isolada</span>')+'</td><td>'+esc(x.detail)+'</td></tr>');
  const errCount=status.filter(x=>!x.ok).length;
  root.innerHTML='<div class="cards-grid">'+cards.join("")+'</div>'+
   (errCount?'<div class="section"><div class="section-body"><strong>Algumas fontes não responderam.</strong><p>Os indicadores disponíveis continuam visíveis; confira o diagnóstico abaixo.</p></div></div>':"")+
   '<div class="section"><div class="section-header"><span class="section-title">Diagnóstico das fontes</span><button class="btn" onclick="renderPage(\'dashboard\')">↻ Atualizar</button></div><div class="section-body"><table class="data-table"><thead><tr><th>Fonte</th><th>Estado</th><th>Detalhe</th></tr></thead><tbody>'+healthRows.join("")+'</tbody></table></div></div>'+
   '<div class="section"><div class="section-header"><span class="section-title">Visão comercial</span><button class="btn btn-primary" onclick="navigateTo(\'sales-funnel\')">Abrir funil de vendas →</button></div><div class="section-body"><p>O CRM comercial mantém contatos, empresas, oportunidades, tarefas e histórico em tabelas próprias. Valores e conversões só aparecem depois de cadastros reais.</p></div></div>'+
   '<div class="section"><div class="section-header"><span class="section-title">Estado das integrações</span></div><div class="section-body"><p>GA4, Search Console e métricas externas de redes sociais permanecem como não conectadas até que as credenciais e sincronizações oficiais sejam configuradas.</p></div></div>';
 }
 const previous=window.renderPage;
 window.renderPage=function(page){if(page==="sales-funnel"){renderSales();return;}if(page==="dashboard"){renderDashboard();return;}return previous.call(this,page);};
 window.crmRefreshModule=window.crmRefreshModule||function(){renderSales();};
})();