/* ================================================================
   INTEGRAÇÃO API — Agente Digital Tech
   Cole este script NO FINAL do <body> do seu index.html, depois do
   <script> principal (ele sobrescreve algumas funções do painel).
   ================================================================ */

// Mesma origem por padrão (útil se o FastAPI também servir o /static).
// Se a API rodar separada durante o desenvolvimento, troque para
// 'http://localhost:8000' (sem barra no final).
const API_BASE = '';

// ------------------------------------------------------------------
// Helpers HTTP
// ------------------------------------------------------------------
async function apiGet(path) {
    const r = await fetch(API_BASE + path, { credentials: 'same-origin', cache: 'no-store' });
    if (!r.ok) throw new Error(await r.text());
    return r.json();
}
async function apiPost(path, body = {}) {
    const r = await fetch(API_BASE + path, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body)
    });
    if (!r.ok) throw new Error(await r.text());
    return r.json();
}
async function apiPatch(path, body = {}) {
    const r = await fetch(API_BASE + path, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body)
    });
    if (!r.ok) throw new Error(await r.text());
    return r.json();
}
async function apiDelete(path) {
    const r = await fetch(API_BASE + path, { method: 'DELETE' });
    if (!r.ok) throw new Error(await r.text());
    return r.json();
}

// ------------------------------------------------------------------
// 1. SUBSTITUIÇÃO: carregamento inicial do state
// ------------------------------------------------------------------
async function loadStateFromAPI() {
    try {
        // Paginação real: carrega todos os registros sem depender do limite
        // padrão de uma única requisição e sem truncar o estado local.
        const pageSize = 500;
        const allItems = [];
        for (let offset = 0; ; offset += pageSize) {
            const page = await apiGet('/api/conteudos?limite=' + pageSize + '&offset=' + offset);
            if (!Array.isArray(page)) throw new Error('Resposta inválida ao carregar conteúdos.');
            allItems.push(...page);
            if (page.length < pageSize) break;
        }
        state.items = allItems;

        const categoriasApi = await apiGet('/api/categorias');
        state.categories = categoriasApi.map(c => typeof c === 'string' ? c : c.nome).filter(Boolean);
        const subcategoriasInvestigacao = await apiGet('/api/categorias/investigacao');
        state.investigationCategories = subcategoriasInvestigacao.map(c => c.nome);
        const tagsApi = await apiGet('/api/tags');
        state.tags = tagsApi.map(tag => tag.nome);

        await refreshDashboard();
        renderPage(state.currentPage || 'dashboard');
        showToast('Dados sincronizados com o servidor.', 'success');
    } catch (e) {
        console.error(e);
        showToast('Erro ao sincronizar com API: ' + e.message, 'error');
    }
}

// ------------------------------------------------------------------
// 2. Dashboard: NÃO sobrescrevemos renderDashboard() aqui de propósito.
//    A função original (em index.html) já lê os contadores direto de
//    state.items, que loadStateFromAPI() preenche com dados reais da API
//    -- então Artigos/Notícias/Em revisão/Publicados já saem corretos
//    sozinhos, sem precisar duplicar o template e sem risco de truncar
//    seções (Hub de Atalhos, atividade recente etc.) por engano.
//    state.dashboard fica disponível caso você queira usar as contagens
//    vindas de /api/dashboard em algum lugar específico no futuro.
// ------------------------------------------------------------------
async function refreshDashboard() {
    try {
        const stats = await apiGet('/api/dashboard');
        state.dashboard = stats;
    } catch (e) {
        console.warn('Dashboard stats não disponíveis', e);
    }
}

// ------------------------------------------------------------------
// 3. SUBSTITUIÇÃO: listagem com filtros via API
// ------------------------------------------------------------------
window.filterLibrary = async function(type) {
    const label = type === 'noticias' ? 'noticia' : 'artigo';
    const q = (document.getElementById('library-search')?.value || '').toLowerCase();
    const status = document.getElementById('library-status-filter')?.value || '';
    const cat = document.getElementById('library-category-filter')?.value || '';
    const tag = (document.getElementById('library-tag-filter')?.value || '').toLowerCase();
    const sort = document.getElementById('library-sort-filter')?.value || 'recent';

    try {
        const params = new URLSearchParams();
        params.set('tipo', label);
        if (status) params.set('status', status);
        if (cat) params.set('categoria', cat);
        if (tag) params.set('tag', tag);
        if (q) params.set('search', q);
        params.set('sort', sort);

        let filtered = await apiGet(`/api/conteudos?${params.toString()}`);
        if (type === 'investigacoes') filtered = filtered.filter(item => item.categoria_pai === 'Investigação Digital');
        const table = document.getElementById('library-table');
        if (table) table.innerHTML = filtered.length ? renderRows(filtered)
            : '<div class="empty-state">Nenhum conteúdo corresponde aos filtros atuais.</div>';
        const count = document.getElementById('library-count');
        if (count) count.textContent = filtered.length + ' itens';
    } catch (e) {
        showToast('Erro ao filtrar: ' + e.message, 'error');
    }
};

// ------------------------------------------------------------------
// 4. SUBSTITUIÇÃO: salvar conteúdo (criar ou editar)
//    Agora aceita (publish, statusOverride) -- os botões do formulário
//    chamam saveContent(false), saveContent(true,'revisao') e
//    saveContent(true,'publicado'); antes esses argumentos eram
//    ignorados e os três botões faziam a mesma coisa (usavam sempre o
//    valor do <select> de status).
// ------------------------------------------------------------------
window.saveContent = async function(publish, statusOverride) {
    const get = id => document.getElementById(id)?.value;
    const payload = {
        titulo: (get('form-titulo') || '').trim(),
        resumo: (get('form-resumo') || '').trim(),
        conteudo: get('form-conteudo') || '',
        categoria: get('form-categoria') || 'Tecnologia',
        tags: (get('form-tags') || '').split(',').map(t => t.trim()).filter(Boolean),
        status: statusOverride || get('form-status') || 'rascunho',
        tipo: (state.editingType === 'notícia' || state.activeForm === 'notícia') ? 'noticia' : 'artigo',
        imagem_url: (get('form-featured-url') || '').trim() || null,
        meta_title: (get('seo-title') || '').trim() || null,
        meta_description: (get('seo-description') || '').trim() || null,
        slug: (get('form-slug') || '').trim() || null,
        substituir_conteudo: document.getElementById('manual-replace-content')?.checked === true,
        substituir_imagem: document.getElementById('manual-replace-image')?.checked === true,
    };

    if (!payload.titulo || !payload.conteudo.trim()) {
        showToast('Título e conteúdo são obrigatórios.', 'warning');
        return;
    }

    try {
        if (publish && statusOverride === 'publicado') {
            const resultado = state.editingId
                ? await apiPost('/api/conteudos/' + encodeURIComponent(state.editingId) + '/publicar-manual', payload)
                : await apiPost('/api/conteudos/publicar-manual', payload);
            showToast('Publicado: ' + (resultado.titulo_seo || resultado.titulo), 'success');
            const origem = state.activeForm;
            state.editingId = null;
            await loadStateFromAPI();
            navigateTo(payload.tipo === 'noticia' ? 'noticias' : (origem === 'investigação' ? 'investigacoes' : 'artigos'));
            return;
        }

        if (state.editingId) {
            await apiPatch('/api/conteudos/' + encodeURIComponent(state.editingId), payload);
            showToast(statusOverride === 'revisao' ? 'Conteúdo salvo para revisão.' : 'Conteúdo atualizado.', 'success');
        } else {
            await apiPost('/api/conteudos', payload);
            showToast(statusOverride === 'revisao' ? 'Conteúdo salvo para revisão.' : 'Rascunho salvo.', 'success');
        }
        const tipoAlvo = payload.tipo;
        const origem = state.activeForm;
        state.editingId = null;
        await loadStateFromAPI();
        navigateTo(tipoAlvo === 'noticia' ? 'noticias' : (origem === 'investigação' ? 'investigacoes' : 'artigos'));
    } catch (e) {
        showToast('Erro ao salvar/publicar: ' + e.message, 'error');
    }
};

// ------------------------------------------------------------------
// 5. SUBSTITUIÇÃO: excluir item
// ------------------------------------------------------------------
window.deleteItem = async function(id) {
    if (!confirm('Tem certeza que deseja excluir este conteúdo?')) return;
    try {
        await apiDelete(`/api/conteudos/${id}`);
        showToast('Conteúdo excluído.', 'success');
        await loadStateFromAPI();
        renderPage(state.currentPage);
    } catch (e) {
        showToast('Erro ao excluir: ' + e.message, 'error');
    }
};

// ------------------------------------------------------------------
// 6. SUBSTITUIÇÃO: editar item (carrega do servidor)
//    Corrigido: antes os set() rodavam ANTES de navigateTo(), ou seja,
//    antes do formulário existir no DOM -- eram um no-op. Agora
//    navegamos primeiro (o que renderiza o formulário) e só depois
//    preenchemos os campos que o renderForm() do index.html não sabe
//    montar sozinho a partir do item vindo da API (conteudo completo,
//    imagem, SEO). Também disparamos os updates de preview, que antes
//    nunca eram chamados aqui.
// ------------------------------------------------------------------
window.editItem = async function(id) {
    try {
        const item = await apiGet(`/api/conteudos/${id}`);
        state.editingId = item.id;
        state.editingType = item.tipo === 'noticia' ? 'notícia' : (item.categoria_pai === 'Investigação Digital' ? 'investigação' : 'artigo');

        navigateTo(state.editingType === 'notícia' ? 'publicar-noticia' : (state.editingType === 'investigação' ? 'publicar-investigacao' : 'publicar'));

        const set = (elId, val) => { const el = document.getElementById(elId); if (el) el.value = val || ''; };
        set('form-titulo', item.titulo);
        set('form-resumo', item.resumo);
        set('form-conteudo', item.conteudo);
        set('form-categoria', item.categoria);
        set('form-tags', (item.tags || []).join(', '));
        set('form-status', item.status);
        set('form-slug', item.slug);
        set('form-featured-url', item.imagem_url);
        set('seo-title', item.meta_title || item.seo_title);
        set('seo-description', item.meta_description || item.seo_description);

        // O form-slug já veio preenchido: marca como "manual" para o
        // syncSlug() do index.html não sobrescrevê-lo ao focar o título.
        const slugField = document.getElementById('form-slug');
        if (slugField && item.slug) slugField.dataset.manual = '1';

        if (typeof updatePreview === 'function') updatePreview();
        if (typeof previewFeatured === 'function') previewFeatured();
        if (typeof updateSEOPreview === 'function') updateSEOPreview();
        if (typeof updateLivePublicationPreview === 'function') updateLivePublicationPreview();
    } catch (e) {
        showToast('Erro ao carregar edição: ' + e.message, 'error');
    }
};

// ------------------------------------------------------------------
// 7. SUBSTITUIÇÃO: gerar artigo com IA
//    Aciona o pipeline real de geração de artigos, com validação automática.
// ------------------------------------------------------------------
window.gerarArtigo = async function() {
    const tema = document.getElementById('artigo-tema')?.value.trim();
    if (!tema) { showToast('Informe o tema do artigo.', 'warning'); return; }
    showToast('Gerando artigo com IA...', 'info');
    try {
        await apiPost('/api/artigos/gerar', {
            tema,
            categoria: document.getElementById('artigo-categoria')?.value || 'Tecnologia',
            tom: document.getElementById('artigo-tom')?.value,
            tamanho: document.getElementById('artigo-tamanho')?.value,
            publicar_imediatamente: document.getElementById('artigo-publicar')?.checked ?? false
        });
        showToast('Geração de artigo concluída. Consulte o status retornado pelo agente.', 'success');
        await loadStateFromAPI();
        navigateTo('artigos');
    } catch (e) {
        showToast('Falha na geração com IA: ' + e.message, 'error');
    }
};

// ------------------------------------------------------------------
// 8. SUBSTITUIÇÃO: gerar notícia com IA
//    Aciona o pipeline RSS real; o tema informado restringe os candidatos.
// ------------------------------------------------------------------
window.gerarNoticia = async function() {
    const tema = document.getElementById('noticia-tema')?.value.trim();
    showToast('Gerando notícia com IA...', 'info');
    try {
        await apiPost('/api/noticias/gerar', {
            tema: tema || null,
            categoria: document.getElementById('noticia-categoria')?.value || 'Tecnologia',
            publicar_imediatamente: document.getElementById('noticia-publicar')?.checked ?? false
        });
        showToast('Geração de notícia concluída. Consulte o status retornado pelo agente.', 'success');
        await loadStateFromAPI();
        navigateTo('noticias');
    } catch (e) {
        showToast('Falha na geração com IA: ' + e.message, 'error');
    }
};

// ------------------------------------------------------------------
// 9. SUBSTITUIÇÃO: publicar conteúdo
// ------------------------------------------------------------------
window.publicarItem = async function(id) {
    try {
        const item = await apiGet('/api/conteudos/' + encodeURIComponent(id));
        const payload = {
            tipo: item.tipo,
            titulo: item.titulo,
            slug: item.slug,
            resumo: item.resumo,
            conteudo: item.conteudo,
            categoria: item.categoria,
            tags: item.tags || [],
            imagem_url: item.imagem_url || null,
            meta_title: item.seo_title || null,
            meta_description: item.seo_description || null
        };
        const resultado = await apiPost('/api/conteudos/' + encodeURIComponent(id) + '/publicar-manual', payload);
        showToast('Publicação manual concluída: ' + (resultado.titulo_seo || resultado.titulo), 'success');
        await loadStateFromAPI();
        renderPage(state.currentPage);
    } catch (e) {
        showToast('Erro ao publicar: ' + e.message, 'error');
    }
};

window.viewItem = async function(id) {
    try {
        const item = await apiGet('/api/conteudos/' + encodeURIComponent(id));
        const html = '<div class="article-viewer">' +
            '<div style="font-size:12px;color:var(--text-tertiary);margin-bottom:12px">' +
            esc(item.tipo) + ' · ' + esc(item.status) + ' · ' + esc(item.categoria || '') + '</div>' +
            (item.imagem_url ? '<img src="' + esc(item.imagem_url) + '" alt="Imagem de destaque" style="width:100%;max-height:280px;object-fit:cover;border-radius:10px;margin-bottom:16px">' : '') +
            '<h2>' + esc(item.titulo) + '</h2><p>' + esc(item.resumo || '') + '</p>' +
            '<div class="editor-preview">' + markdownToHtml(item.conteudo || '') + '</div>' +
            '<div class="seo-section"><div class="seo-section-title">SEO</div>' +
            '<p><b>Meta title:</b> ' + esc(item.seo_title || '—') + '</p>' +
            '<p><b>Meta description:</b> ' + esc(item.seo_description || '—') + '</p>' +
            '<p><b>Slug:</b> ' + esc(item.slug || '—') + '</p></div></div>';
        openModal(item.titulo || 'Conteúdo', html,
            '<button class="btn" onclick="closeModal();editItem(\'' + esc(item.id) + '\')">Editar</button>' +
            '<button class="btn btn-primary" onclick="closeModal()">Fechar</button>');
    } catch (e) {
        showToast('Erro ao carregar conteúdo: ' + e.message, 'error');
    }
};

// ------------------------------------------------------------------
// 10. SUBSTITUIÇÃO: health check real
// ------------------------------------------------------------------
window.checkHealthReal = async function() {
    try {
        const h = await apiGet('/api/health');
        updateAgentStatus(
            h.banco === 'ok' ? 'success' : 'error',
            `API: ${h.api} | Banco: ${h.banco} | IA: ${h.ia}`
        );
    } catch (e) {
        updateAgentStatus('error', 'API indisponível');
    }
};

// ------------------------------------------------------------------
// 11. INICIALIZAÇÃO: troca o load inicial (mockado) pelo real
// ------------------------------------------------------------------
window.addEventListener('crm:authenticated', async () => {
    await loadStateFromAPI();
});
window.addEventListener('DOMContentLoaded', async () => {
    if (!(await fetch('/api/auth/status',{credentials:'same-origin'}).then(r=>r.ok?r.json():{authenticated:false}).catch(()=>({authenticated:false}))).authenticated) return;
    await loadStateFromAPI();
    // Uma checagem ao abrir o painel; polling a cada 30s mantinha o Neon acordado.
    checkHealthReal();
});
/* Telas ainda sem endpoint ou integração operacional: não exibir dados de demonstração. */
async function renderDashboardFromApi() {
    state.currentPage = 'dashboard';
    document.querySelectorAll('.nav-item').forEach(n => n.classList.toggle('active', n.dataset.page === 'dashboard'));
    const title = document.getElementById('page-title');
    const subtitle = document.getElementById('page-subtitle');
    const root = document.getElementById('content-area');
    if (title) title.textContent = 'Dashboard';
    if (subtitle) subtitle.textContent = 'Indicadores consultados diretamente no Neon';
    if (!root) return;
    root.innerHTML = '<div class="section"><div class="section-body">Consultando dados reais...</div></div>';
    try {
        const [d, m, h] = await Promise.all([
            apiGet('/api/dashboard'),
            apiGet('/api/management/overview'),
            apiGet('/api/health')
        ]);
        state.dashboard = d;
        const card = (label, value, note) => '<div class="card"><div class="card-title">'+esc(label)+'</div><div class="card-value">'+esc(value)+'</div><div class="card-meta">'+esc(note)+'</div></div>';
        const recent = (state.items || []).slice(0, 6);
        const healthRows = [
            ['API', h.api || 'ok'],
            ['Banco de dados', h.banco || 'não verificado'],
            ['IA', h.ia || 'não verificado'],
            ['GitHub', h.github || 'não verificado']
        ];
        root.innerHTML =
            '<div class="cards-grid">' +
            card('Artigos', Number(d.artigos || 0).toLocaleString('pt-BR'), 'Total registrado no Neon') +
            card('Notícias', Number(d.noticias || 0).toLocaleString('pt-BR'), 'Total registrado no Neon') +
            card('Publicados', Number(d.publicados || 0).toLocaleString('pt-BR'), 'Artigos e notícias') +
            card('Em revisão', Number(d.revisao || 0).toLocaleString('pt-BR'), 'Rascunhos de artigos e notícias') +
            card('Sinais do Radar', Number(m.sinais_radar || 0).toLocaleString('pt-BR'), Number(m.atualizacoes_radar || 0).toLocaleString('pt-BR')+' atualizações registradas') +
            card('Publicações sociais', Number(m.publicacoes_sociais || 0).toLocaleString('pt-BR'), 'Registros de publicação; alcance e engajamento não conectados') +
            '</div>' +
            '<div class="cards-grid">' +
            card('Financeiro', Number(m.lancamentos_financeiros || 0).toLocaleString('pt-BR')+' lançamentos', 'Estrutura conectada; sem saldo enquanto não houver lançamentos') +
            card('Afiliados', Number(m.ofertas_afiliados || 0).toLocaleString('pt-BR')+' ofertas', Number(m.eventos_afiliados || 0).toLocaleString('pt-BR')+' eventos registrados') +
            card('Atendimento', Number(m.contatos || 0).toLocaleString('pt-BR')+' contatos', Number(m.conversas || 0).toLocaleString('pt-BR')+' conversas registradas') +
            card('Analytics / SEO', 'Não conectado', 'GA4 e Search Console sem sincronização confirmada') +
            '</div>' +
            '<div class="section"><div class="section-header"><span class="section-title">Saúde verificada</span><button class="btn" onclick="renderPage(\'dashboard\')">Atualizar</button></div><div class="section-body"><table class="data-table"><thead><tr><th>Componente</th><th>Estado</th></tr></thead><tbody>' +
            healthRows.map(x => '<tr><td>'+esc(x[0])+'</td><td>'+esc(x[1])+'</td></tr>').join('') +
            '</tbody></table></div></div>' +
            '<div class="section"><div class="section-header"><span class="section-title">Conteúdos recentes</span></div><div class="section-body">' +
            (recent.length ? '<table class="data-table"><thead><tr><th>Título</th><th>Tipo</th><th>Status</th><th>Categoria</th></tr></thead><tbody>'+recent.map(x=>'<tr><td>'+esc(x.titulo||'')+'</td><td>'+esc(x.tipo||'')+'</td><td>'+esc(x.status||'')+'</td><td>'+esc(x.categoria||'')+'</td></tr>').join('')+'</tbody></table>' : '<div class="empty-state">Nenhum conteúdo retornado pela API.</div>') +
            '</div></div>';
    } catch (e) {
        root.innerHTML = '<div class="section"><div class="section-body"><strong>Não foi possível carregar o Dashboard.</strong><p>'+esc(e.message)+'</p><button class="btn" onclick="renderPage(\'dashboard\')">Tentar novamente</button></div></div>';
    }
}

const crmUnavailablePages = {
  seo:'Configurações de SEO', 'google-tools':'Ferramentas Google', 'hub-atalhos':'Hub de Atalhos',
  'financeiro-agente':'Financeiro & Agente', afiliados:'Vendas & Afiliados',
  'redes-sociais':'Gestão de Redes', email:'E-mail', whatsapp:'WhatsApp',
  'cadastros-leitores':'Leitores Cadastrados', usuarios:'Cadastros',
  comentarios:'Comentários', monetizacao:'Monetização', marketing:'Marketing',
  social:'Redes sociais', logs:'Logs'
};
const crmOriginalRenderPage = window.renderPage;
window.renderPage = function(page) {
  if (page === 'dashboard') { renderDashboardFromApi(); return; }
  if (crmUnavailablePages[page]) {
    state.currentPage=page;
    document.querySelectorAll('.nav-item').forEach(n=>n.classList.toggle('active',n.dataset.page===page));
    const title=document.getElementById('page-title'); if(title) title.textContent=crmUnavailablePages[page];
    const subtitle=document.getElementById('page-subtitle'); if(subtitle) subtitle.textContent='Integração ainda não configurada';
    const root=document.getElementById('content-area');
    if(root) root.innerHTML='<div class="section"><div class="section-header"><span class="section-title">'+esc(crmUnavailablePages[page])+'</span></div><div class="section-body"><div class="empty-state"><strong>Módulo indisponível</strong><p>Este módulo ainda não possui integração operacional com a API. Nenhum dado de demonstração será exibido e nenhuma ação será simulada.</p></div></div></div>';
    return;
  }
  return crmOriginalRenderPage.call(this,page);
};
