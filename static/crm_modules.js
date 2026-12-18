/* Módulos reais do CRM DigitalTech. Nenhum indicador é simulado. */
(function () {
  "use strict";
  const esc = v => String(v == null ? "" : v).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const num = v => Number(v || 0).toLocaleString("pt-BR");
  const date = v => v ? new Intl.DateTimeFormat("pt-BR",{dateStyle:"short",timeStyle:"short"}).format(new Date(v)) : "—";
  async function get(path, options) {
    const r = await fetch(path, Object.assign({credentials:"same-origin",cache:"no-store"}, options || {}));
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.detail || "Falha ao consultar o servidor.");
    return data;
  }
  function frame(page,title,subtitle) {
    if (typeof state !== "undefined") state.currentPage = page;
    document.querySelectorAll(".nav-item").forEach(n => n.classList.toggle("active",n.dataset.page === page));
    const t=document.getElementById("page-title"), s=document.getElementById("page-subtitle"), root=document.getElementById("content-area");
    if(t)t.textContent=title;
    if(s)s.textContent=subtitle;
    if(root)root.innerHTML='<div class="section"><div class="section-body"><div class="empty-state">Carregando dados do banco...</div></div></div>';
    return root;
  }
  function fail(root,e) {
    if(root)root.innerHTML='<div class="section"><div class="section-body"><div class="empty-state"><strong>Falha ao carregar o módulo.</strong><p>'+esc(e.message)+'</p><button class="btn" onclick="crmRefreshModule()">Tentar novamente</button></div></div></div>';
  }
  function stat(label,value,detail) {
    return '<div class="card"><div class="card-title">'+esc(label)+'</div><div class="card-value">'+esc(num(value))+'</div><div class="card-meta">'+esc(detail)+'</div></div>';
  }
  function table(headers,rows,empty) {
    if(!rows.length)return '<div class="empty-state">'+esc(empty)+'</div>';
    return '<div style="overflow-x:auto"><table class="data-table"><thead><tr>'+headers.map(h=>'<th>'+esc(h)+'</th>').join("")+'</tr></thead><tbody>'+rows.join("")+'</tbody></table></div>';
  }
  async function radar() {
    const root=frame("radar-tech","Radar Tech","Sinais, tendências, evidências e distribuição — dados reais do Neon");
    try {
      const results=await Promise.all([get("/api/radar/summary"),get("/api/radar/updates?limite=30"),get("/api/radar/signals?limite=20"),get("/api/radar/publications?limite=30")]);
      const s=results[0].sinais||{},u=results[0].atualizacoes||{},p=results[0].publicacoes||{};
      const updates=(results[1].items||[]).map(x=>'<tr><td><strong>'+esc(x.title)+'</strong><div class="card-meta">'+esc(x.topic)+'</div></td><td>'+esc(x.classificacao)+'</td><td>'+esc(x.status)+'</td><td>'+esc(date(x.data_atualizacao))+'</td><td>'+num(Array.isArray(x.fontes)?x.fontes.length:0)+'</td></tr>');
      const signals=(results[2].items||[]).map(x=>'<tr><td>'+esc(x.topic)+'</td><td>'+esc(x.title)+'</td><td>'+esc(x.source_name||x.source_type)+'</td><td>'+esc(date(x.observed_at))+'</td><td>'+(x.source_url?'<a href="'+esc(x.source_url)+'" target="_blank" rel="noopener">Fonte ↗</a>':"—")+'</td></tr>');
      const pubs=(results[3].items||[]).map(x=>'<tr><td>'+esc(x.radar_update_id)+'</td><td>'+esc(x.platform)+'</td><td>'+esc(x.status)+'</td><td>'+esc(x.attempts)+'</td><td>'+esc(date(x.published_at||x.created_at))+'</td><td>'+(x.external_url?'<a href="'+esc(x.external_url)+'" target="_blank" rel="noopener">Abrir ↗</a>':esc(x.error_message||"—"))+'</td></tr>');
      root.innerHTML='<div class="cards-grid">'+stat("Sinais coletados",s.total,"Tópicos: "+num(s.topicos))+stat("Atualizações",u.total,"Aprovadas: "+num(u.aprovadas))+stat("Publicações confirmadas",p.publicadas,"Reservadas: "+num(p.reservadas))+stat("Falhas de distribuição",Number(p.erros_temporarios||0)+Number(p.erros_permanentes||0),"Falhas registradas no banco")+'</div>'+
        '<div class="section"><div class="section-header"><span class="section-title">Atualizações do Radar</span><button class="btn" onclick="crmRefreshModule()">↻ Atualizar</button></div><div class="section-body">'+table(["Atualização","Classificação","Status","Data","Fontes"],updates,"Nenhuma atualização editorial registrada.")+'</div></div>'+
        '<div class="section"><div class="section-header"><span class="section-title">Sinais coletados</span></div><div class="section-body">'+table(["Tópico","Sinal","Origem","Observado em","Fonte"],signals,"Nenhum sinal coletado.")+'</div></div>'+
        '<div class="section"><div class="section-header"><span class="section-title">Distribuição social do Radar</span></div><div class="section-body">'+table(["Atualização ID","Rede","Status","Tentativas","Data","Resultado"],pubs,"Nenhuma publicação do Radar registrada.")+'</div></div>'+
        '<p class="form-hint">Última coleta: '+esc(date(s.ultima_coleta))+' · Última atualização: '+esc(date(u.ultima_atualizacao))+' · <a href="https://github.com/AdminFreitas/Agente-digitaltech/actions/workflows/gerar-radar.yml" target="_blank" rel="noopener">Abrir workflow do Radar ↗</a></p>';
    } catch(e){fail(root,e);}
  }
  async function social() {
    const root=frame("social","Redes sociais","Canais conectados, publicações confirmadas e fila do Radar");
    try {
      const results=await Promise.all([get("/api/social/overview"),get("/api/conteudos?tipo=artigo&status=publicado&limite=100")]);
      const d=results[0], articles=results[1]||[];
      const networkMeta=[
        {id:"linkedin",label:"LinkedIn",doc:"https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api"},
        {id:"facebook",label:"Facebook",doc:"https://developers.facebook.com/docs/graph-api/"},
        {id:"instagram",label:"Instagram",doc:"https://developers.facebook.com/docs/instagram-platform/"},
        {id:"x",label:"X / Twitter",doc:"https://developer.x.com/en/docs"},
        {id:"pinterest",label:"Pinterest",doc:"https://developers.pinterest.com/"},
        {id:"tiktok",label:"TikTok",doc:"https://developers.tiktok.com/"}
      ];
      const cards=networkMeta.map(n=>{
        const a=(d.article_networks||[]).find(x=>x.codigo===n.id);
        const r=(d.radar_channels||[]).find(x=>x.platform===n.id);
        let status="Não ativada",detail="Sem publicação operacional registrada",metric="—";
        if(a){status=a.ativa?"Ativa no fluxo de artigos":"Pausada no fluxo de artigos";detail="Publicadas: "+num(a.publicadas)+" · Falhas: "+num(a.com_problema)+" · Limite diário: "+num(a.teto_diario);metric=num(a.publicadas)+" publicações";}
        else if(r){status=Number(r.publicadas||0)>0?"Ativa no Radar Tech":"Configurada no Radar, sem publicação confirmada";detail="Publicadas: "+num(r.publicadas)+" · Falhas: "+num(r.com_erro)+" · Total: "+num(r.total);metric=num(r.publicadas)+" publicações Radar";}
        else if(n.id==="x"){status="Não ativada";detail="API com cobrança por publicação; fora da operação gratuita atual.";}
        else if(n.id==="pinterest"){status="Aguardando habilitação";detail="A publicação depende da aprovação do acesso Standard da API.";}
        else if(n.id==="tiktok"){status="Não automatizada";detail="A API exige consentimento e fluxo de publicação compatível; não está ativada.";}
        return '<div class="card"><div class="card-title">'+esc(n.label)+'</div><div class="card-value" style="font-size:17px">'+esc(status)+'</div><div class="card-meta">'+esc(detail)+'</div><div class="card-meta">'+esc(metric)+'</div><div class="filters-bar" style="margin-top:12px"><a class="btn" href="'+esc(n.doc)+'" target="_blank" rel="noopener">Documentação oficial ↗</a><a class="btn" href="https://github.com/AdminFreitas/Agente-digitaltech/settings/secrets/actions" target="_blank" rel="noopener">Credenciais ↗</a></div></div>';
      }).join("");
      const radarCards=["linkedin","facebook","instagram"].map(name=>{const n=(d.radar_channels||[]).find(x=>x.platform===name)||{};return '<div class="card"><div class="card-title">Radar · '+name.toUpperCase()+'</div><div class="card-value">'+num(n.publicadas)+'</div><div class="card-meta">Publicadas · Falhas: '+num(n.com_erro)+' · Total: '+num(n.total)+'</div><div class="card-meta">Última publicação: '+esc(date(n.ultima_publicacao))+'</div></div>';}).join("");
      const rows=(d.article_publications||[]).map(x=>'<tr><td>'+esc(x.titulo)+'</td><td>'+esc(x.plataforma)+'</td><td>'+esc(x.status)+'</td><td>'+esc(date(x.publicado_em||x.criado_em))+'</td><td>'+(x.url_post?'<a href="'+esc(x.url_post)+'" target="_blank" rel="noopener">Abrir post ↗</a>':"—")+'</td></tr>');
      const opts=articles.map(a=>'<option value="'+esc(String(a.id).replace(/^artigo-/,""))+'">'+esc(a.titulo)+'</option>').join("");
      root.innerHTML='<div class="cards-grid">'+cards+'</div>'+
        '<div class="section"><div class="section-header"><span class="section-title">Distribuição do Radar Tech</span></div><div class="section-body"><div class="cards-grid">'+radarCards+'</div><p class="form-hint">Facebook e Instagram têm histórico próprio de distribuição do Radar. Tokens não são exibidos pelo painel.</p></div></div>'+
        '<div class="section"><div class="section-header"><span class="section-title">Publicar artigo no LinkedIn</span></div><div class="section-body"><p style="margin-bottom:12px;color:var(--text-secondary)">Selecione um artigo já publicado. A ação fará uma publicação pública real e respeitará o controle de duplicidade e o limite diário.</p><div class="filters-bar"><select class="form-select" id="crm-linkedin-article"><option value="">Selecione um artigo publicado</option>'+opts+'</select><button class="btn btn-primary" onclick="crmPublishLinkedIn()">Publicar no LinkedIn</button></div><p class="form-hint">A publicação só ocorre após confirmação. Credenciais nunca são enviadas ao navegador.</p></div></div>'+
        '<div class="section"><div class="section-header"><span class="section-title">Histórico de publicações de artigos</span><button class="btn" onclick="crmRefreshModule()">↻ Atualizar</button></div><div class="section-body">'+table(["Artigo","Rede","Status","Data","Link"],rows,"Nenhuma publicação de artigo encontrada.")+'</div></div>'+
        '<div class="section"><div class="section-header"><span class="section-title">Canais não ativados</span></div><div class="section-body"><p style="color:var(--text-secondary)">X, Pinterest e TikTok ainda não fazem parte do fluxo operacional atual. Não serão apresentados como integrados até haver autenticação, publicação e confirmação reais.</p></div></div>';
    } catch(e){fail(root,e);}
  }
  window.crmPublishLinkedIn=async function(){
    const id=Number(document.getElementById("crm-linkedin-article")?.value);
    if(!id){window.showToast?.("Selecione um artigo publicado.","warning");return;}
    if(!window.confirm("Publicar este artigo na conta LinkedIn conectada? A publicação ficará visível publicamente."))return;
    try{const result=await get("/api/social/linkedin/publish/"+id,{method:"POST"});window.showToast?.("Publicação confirmada no LinkedIn.","success");if(result.post_url)window.open(result.post_url,"_blank","noopener");await social();}
    catch(e){window.showToast?.("Falha ao publicar: "+e.message,"error");}
  };
  async function hub() {
    const root=frame("hub-atalhos","Hub de Atalhos","Visão consolidada dos módulos e integrações");
    try {
      const d=await get("/api/management/overview");
      const items=[
        ["Radar Tech",num(d.sinais_radar)+" sinais · "+num(d.atualizacoes_radar)+" atualizações","radar-tech","Dados reais do Neon"],
        ["Redes sociais",num(d.publicacoes_sociais)+" publicações","redes-sociais","Registros; métricas de alcance não conectadas"],
        ["Leitores",num(d.assinantes)+" assinantes","cadastros-leitores","Cadastros persistidos"],
        ["Comentários",num(d.comentarios)+" comentários","comentarios","Registros persistidos"],
        ["Ferramentas Google",d.eventos_analytics?num(d.eventos_analytics)+" eventos locais":"Não conectado","google-tools","GA4 e Search Console sem integração confirmada"],
        ["Financeiro",num(d.lancamentos_financeiros)+" lançamentos","financeiro-agente",d.lancamentos_financeiros?"Dados financeiros cadastrados":"Estrutura ativa; sem lançamentos"],
        ["Vendas & Afiliados",num(d.ofertas_afiliados)+" ofertas · "+num(d.eventos_afiliados)+" eventos","afiliados","Sem importação automática de vendas"],
        ["CRM Comercial",num(d.oportunidades_abertas)+" oportunidades abertas · "+num(d.tarefas_comerciais_abertas)+" tarefas","sales-funnel","Funil, contatos, empresas e atividades"],
        ["Atendimento",num(d.contatos)+" contatos · "+num(d.conversas)+" conversas","omnichannel","Base operacional persistida"],
        ["E-mail",num(d.campanhas_email)+" campanhas","email","Envio depende de conector e credenciais"],
        ["WhatsApp",num(d.campanhas_whatsapp)+" campanhas","whatsapp","Canal depende de conector configurado"],
        ["Logs",num(d.logs)+" eventos","logs","Auditoria registrada no banco"],
        ["Cadastros",num(d.usuarios)+" usuários","usuarios","Usuários administrativos do portal"]
      ];
      root.innerHTML='<div class="cards-grid">'+items.map(c=>'<div class="card"><div class="card-title">'+esc(c[0])+'</div><div class="card-value" style="font-size:19px">'+esc(c[1])+'</div><div class="card-meta">'+esc(c[3])+'</div><button class="btn btn-primary" style="margin-top:14px" onclick="navigateTo(\''+esc(c[2])+'\')">Abrir módulo →</button></div>').join("")+'</div><div class="section"><div class="section-body"><p style="color:var(--text-secondary)">Os números representam registros consultados no Neon. Métricas externas, como sessões, impressões, alcance, CTR e receita de anúncios, só serão exibidas após integração e sincronização reais. Zero em uma tabela conectada significa ausência de registros cadastrados.</p></div></div>';
    } catch(e){fail(root,e);}
  }
  async function google() {
    const root=frame("google-tools","Ferramentas Google","Estado real das integrações de análise e aquisição");
    try {
      const d=await get("/api/management/overview");
      root.innerHTML='<div class="cards-grid">'+stat("Eventos locais",d.eventos_analytics,"Tabela analytics do Neon")+'<div class="card"><div class="card-title">Google Analytics 4</div><div class="card-value" style="font-size:18px">Não conectado</div><div class="card-meta">Nenhuma sincronização GA4 confirmada.</div><a class="btn" style="margin-top:12px" href="https://analytics.google.com/" target="_blank" rel="noopener">Abrir Analytics ↗</a></div><div class="card"><div class="card-title">Search Console</div><div class="card-value" style="font-size:18px">Não conectado</div><div class="card-meta">Consultas e cliques ainda não sincronizados.</div><a class="btn" style="margin-top:12px" href="https://search.google.com/search-console" target="_blank" rel="noopener">Abrir Search Console ↗</a></div><div class="card"><div class="card-title">Google Ads</div><div class="card-value" style="font-size:18px">Não conectado</div><div class="card-meta">Sem dados de campanhas importados.</div><a class="btn" style="margin-top:12px" href="https://ads.google.com/" target="_blank" rel="noopener">Abrir Google Ads ↗</a></div></div><div class="section"><div class="section-body"><p style="color:var(--text-secondary)">Não há métricas de sessões, cliques, impressões ou investimento disponíveis. Para exibi-las, será necessário configurar as APIs oficiais e persistir as respostas.</p></div></div>';
    } catch(e){fail(root,e);}
  }
  function noSchema(page) {
    const names={"financeiro-agente":"Financeiro & Agente","afiliados":"Vendas & Afiliados"};
    const root=frame(page,names[page],"Estrutura de gestão em recuperação");
    const msg=page==="financeiro-agente"?"O Neon ainda não possui tabelas de receitas, despesas, custos ou transações. O módulo precisa de cadastro e persistência antes de exibir saldos ou ROI.":"O Neon ainda não possui catálogo de ofertas, links rastreáveis, cliques, conversões ou comissões. O módulo precisa de persistência antes de exibir vendas ou receitas.";
    root.innerHTML='<div class="cards-grid"><div class="card"><div class="card-title">Estado do módulo</div><div class="card-value" style="font-size:18px">Em recuperação</div><div class="card-meta">Sem métricas fictícias</div></div></div><div class="section"><div class="section-header"><span class="section-title">'+esc(names[page])+'</span></div><div class="section-body"><p style="color:var(--text-secondary)">'+esc(msg)+'</p></div></div>';
  }
  const previous=window.renderPage;
  window.renderPage=function(page){
    if(page==="radar-tech"){radar();return;}
    if(page==="social"||page==="redes-sociais"){social();return;}
    if(page==="hub-atalhos"){hub();return;}
    if(page==="google-tools"){google();return;}
    if(page==="financeiro-agente"||page==="afiliados"){noSchema(page);return;}
    return previous.call(this,page);
  };
  window.crmRefreshModule=function(){const page=(typeof state!=="undefined"&&state.currentPage)||"dashboard";window.renderPage(page);};
})();