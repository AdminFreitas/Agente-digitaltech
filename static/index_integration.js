/* ================================================================
   INTEGRAÇÃO API — Agente Digital Tech
   Cole este script NO FINAL do <body> do seu index.html, depois do
   <script> principal (ele sobrescreve algumas funções do painel).
   ================================================================ */

// O painel e o FastAPI devem compartilhar a mesma origem.
 // Se forem separados, configure CORS_ORIGINS no FastAPI com a origem exata.
const API_BASE = window.location.origin;
let dtAuthClient = null;
window.dtAuthToken = null;

// ------------------------------------------------------------------
// Helpers HTTP
// ------------------------------------------------------------------
async function refreshAuthToken() {
    if (!dtAuthClient) return null;
    const result = await dtAuthClient.getSession();
    const token = result?.data?.session?.token;
    window.dtAuthToken = typeof token === 'string' && token ? token : null;
    return window.dtAuthToken;
}
async function authHeaders(extra = {}) {
    if (dtAuthClient) await refreshAuthToken();
    const headers = { ...extra };
    if (window.dtAuthToken) headers.Authorization = `Bearer ${window.dtAuthToken}`;
    return headers;
}
async function apiGet(path) {
    const r = await fetch(API_BASE + path, { headers: await authHeaders() });
    if (!r.ok) throw new Error(await r.text());
    return r.json();
}
async function apiPost(path, body = {}) {
    const r = await fetch(API_BASE + path, {
        method: 'POST',
        headers: await authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify(body)
    });
    if (!r.ok) throw new Error(await r.text());
    return r.json();
}
async function apiPatch(path, body = {}) {
    const r = await fetch(API_BASE + path, {
        method: 'PATCH',
        headers: await authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify(body)
    });
    if (!r.ok) throw new Error(await r.text());
    return r.json();
}
async function apiDelete(path) {
    const r = await fetch(API_BASE + path, { method: 'DELETE', headers: await authHeaders() });
    if (!r.ok) throw new Error(await r.text());
    return r.json();
}

// ------------------------------------------------------------------
// 1. SUBSTITUIÇÃO: carregamento inicial do state
// ------------------------------------------------------------------
async function loadStateFromAPI() {
    try {
        // Carrega todos os conteúdos (artigos + notícias)
        state.items = await apiGet('/api/conteudos');

        // /api/categorias devolve objetos completos {id,nome,slug,parent_id}
        // (útil para outras telas) -- mas os <select> do painel esperam uma
        // lista simples de strings. Extraímos o nome aqui.
        const categoriasApi = await apiGet('/api/categorias');
        state.categories = categoriasApi.map(c => c.nome).filter(Boolean);

        // Atualiza dashboard
        await refreshDashboard();
        // Renderiza página atual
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
    const label = type === 'artigos' ? 'artigo' : 'noticia';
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

        const filtered = await apiGet(`/api/conteudos?${params.toString()}`);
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
        categoria: get('form-categoria') || '',
        tags: (get('form-tags') || '').split(',').map(t => t.trim()).filter(Boolean),
        status: statusOverride || get('form-status') || 'rascunho',
        tipo: (state.editingType === 'notícia' || state.activeForm === 'notícia') ? 'noticia' : 'artigo',
        imagem_url: (get('form-featured-url') || '').trim() || null,
        seo_title: (get('seo-title') || '').trim() || null,
        seo_description: (get('seo-description') || '').trim() || null,
        slug: (get('form-slug') || '').trim() || null,
    };

    if (!payload.titulo) {
        showToast('O título é obrigatório.', 'warning');
        return;
    }

    try {
        if (state.editingId) {
            await apiPatch(`/api/conteudos/${state.editingId}`, payload);
            showToast('Conteúdo atualizado com sucesso!', 'success');
        } else {
            await apiPost('/api/conteudos', payload);
            showToast('Conteúdo criado com sucesso!', 'success');
        }
        const tipoAlvo = payload.tipo;
        state.editingId = null;
        await loadStateFromAPI();
        navigateTo(tipoAlvo === 'noticia' ? 'noticias' : 'artigos');
    } catch (e) {
        showToast('Erro ao salvar: ' + e.message, 'error');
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
        state.editingType = item.tipo === 'noticia' ? 'notícia' : 'artigo';

        navigateTo(state.editingType === 'notícia' ? 'publicar-noticia' : 'publicar');

        const set = (elId, val) => { const el = document.getElementById(elId); if (el) el.value = val || ''; };
        set('form-titulo', item.titulo);
        set('form-resumo', item.resumo);
        set('form-conteudo', item.conteudo);
        set('form-categoria', item.categoria);
        set('form-tags', (item.tags || []).join(', '));
        set('form-status', item.status);
        set('form-slug', item.slug);
        set('form-featured-url', item.imagem_url);
        set('seo-title', item.seo_title);
        set('seo-description', item.seo_description);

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
//    ATENÇÃO: /api/artigos/gerar ainda não existe no api.py (fase
//    seguinte, roteado para pipeline/gerar_artigos.py). Até lá este
//    botão específico vai mostrar um toast de erro -- o resto do
//    painel (listar/criar/editar/excluir/publicar) não depende disso.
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
        showToast('Artigo gerado e enviado para revisão!', 'success');
        await loadStateFromAPI();
        navigateTo('artigos');
    } catch (e) {
        showToast('Geração com IA ainda não disponível no backend: ' + e.message, 'error');
    }
};

// ------------------------------------------------------------------
// 8. SUBSTITUIÇÃO: gerar notícia com IA
//    Mesma ressalva: /api/noticias/gerar ainda não existe no api.py.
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
        showToast('Notícia gerada e enviada para revisão!', 'success');
        await loadStateFromAPI();
        navigateTo('noticias');
    } catch (e) {
        showToast('Geração com IA ainda não disponível no backend: ' + e.message, 'error');
    }
};

// ------------------------------------------------------------------
// 9. SUBSTITUIÇÃO: publicar conteúdo
// ------------------------------------------------------------------
window.publicarItem = async function(id) {
    try {
        await apiPost(`/api/conteudos/${id}/publicar`);
        showToast('Conteúdo publicado com sucesso!', 'success');
        await loadStateFromAPI();
        renderPage(state.currentPage);
    } catch (e) {
        showToast('Erro ao publicar: ' + e.message, 'error');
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
let dtPendingEmail = "";
let dtPendingPassword = "";

function mostrarTelaAutenticacao(mensagem = '') {
    if (document.getElementById('dt-auth-overlay')) {
        const current = document.getElementById('dt-auth-message');
        if (current) current.textContent = mensagem;
        return;
    }
    const overlay = document.createElement('div');
    overlay.id = 'dt-auth-overlay';
    overlay.style.cssText = 'position:fixed;inset:0;z-index:99999;background:#0b1220;color:#f8fafc;display:grid;place-items:center;padding:24px;font-family:Arial,sans-serif;';
    overlay.innerHTML = `
      <form id="dt-auth-form" style="width:min(420px,100%);background:#111c30;border:1px solid #334155;border-radius:16px;padding:28px;display:grid;gap:14px;box-shadow:0 20px 60px #0008">
        <h1 style="margin:0;font-size:24px">Painel DigitalTech</h1>
        <p style="margin:0;color:#cbd5e1">Entre com sua conta autorizada.</p>
        <label>Nome (somente para criar conta)<input id="dt-auth-name" autocomplete="name" style="display:block;width:100%;box-sizing:border-box;padding:12px;margin-top:6px;border-radius:8px"></label>
        <label>E-mail<input id="dt-auth-email" type="email" required autocomplete="username" style="display:block;width:100%;box-sizing:border-box;padding:12px;margin-top:6px;border-radius:8px"></label>
        <label>Senha<input id="dt-auth-password" type="password" required minlength="8" autocomplete="current-password" style="display:block;width:100%;box-sizing:border-box;padding:12px;margin-top:6px;border-radius:8px"></label>
        <label id="dt-auth-otp-wrap" style="display:none">Código enviado por e-mail<input id="dt-auth-otp" type="text" inputmode="numeric" autocomplete="one-time-code" maxlength="6" pattern="[0-9]{6}" style="display:block;width:100%;box-sizing:border-box;padding:12px;margin-top:6px;border-radius:8px"></label>
        <div style="display:flex;gap:10px;flex-wrap:wrap">
          <button id="dt-auth-signin" type="submit" value="signin" style="padding:11px 16px;border:0;border-radius:8px;cursor:pointer">Entrar</button>
          <button id="dt-auth-signup" type="submit" value="signup" style="padding:11px 16px;border:1px solid #64748b;background:transparent;color:#f8fafc;border-radius:8px;cursor:pointer">Criar conta</button>
          <button id="dt-auth-verify" type="button" style="display:none;padding:11px 16px;border:0;border-radius:8px;cursor:pointer">Verificar código</button>
          <button id="dt-auth-resend" type="button" style="display:none;padding:11px 16px;border:1px solid #64748b;background:transparent;color:#f8fafc;border-radius:8px;cursor:pointer">Reenviar código</button>
        </div>
        <p id="dt-auth-message" role="status" style="margin:0;color:#fbbf24"></p>
      </form>`;
    document.body.appendChild(overlay);
    document.getElementById('dt-auth-message').textContent = mensagem;

    const message = document.getElementById('dt-auth-message');
    const showOtp = (email, password) => {
        dtPendingEmail = email;
        dtPendingPassword = password;
        document.getElementById('dt-auth-email').value = email;
        document.getElementById('dt-auth-email').readOnly = true;
        document.getElementById('dt-auth-password').value = '';
        document.getElementById('dt-auth-password').readOnly = true;
        document.getElementById('dt-auth-otp-wrap').style.display = 'block';
        document.getElementById('dt-auth-verify').style.display = 'inline-block';
        document.getElementById('dt-auth-resend').style.display = 'inline-block';
        document.getElementById('dt-auth-signin').style.display = 'none';
        document.getElementById('dt-auth-signup').style.display = 'none';
        message.textContent = 'Digite o código de seis dígitos enviado ao seu e-mail.';
    };

    document.getElementById('dt-auth-form').addEventListener('submit', async (event) => {
        event.preventDefault();
        const action = event.submitter?.value || 'signin';
        const email = document.getElementById('dt-auth-email').value.trim().toLowerCase();
        const password = document.getElementById('dt-auth-password').value;
        const name = document.getElementById('dt-auth-name').value.trim();
        message.textContent = 'Validando...';
        try {
            if (action === 'signup') {
                if (!name) throw new Error('Informe seu nome para criar a conta.');
                const result = await dtAuthClient.signUp.email({ name, email, password });
                if (result?.error) throw new Error(result.error.message || 'Não foi possível criar a conta.');
                showOtp(email, password);
                return;
            }

            const result = await dtAuthClient.signIn.email({ email, password });
            if (result?.error) {
                const detail = result.error.message || 'Falha no login.';
                if (/email.*(not|isn't|is not).*verified/i.test(detail)) {
                    const sent = await dtAuthClient.emailOtp.sendVerificationOtp({
                        email,
                        type: 'email-verification',
                    });
                    if (sent?.error) throw new Error(sent.error.message || detail);
                    showOtp(email, password);
                    return;
                }
                throw new Error(detail);
            }
            dtPendingEmail = email;
            dtPendingPassword = '';
            window.dtAuthToken = await refreshAuthToken();
            const me = await fetch(API_BASE + '/api/me', { headers: await authHeaders() });
            if (!me.ok) throw new Error((await me.json()).detail || 'Acesso não autorizado.');
            const profile = await me.json();
            if (!profile.access) throw new Error('Conta autenticada, mas ainda sem perfil de editor/admin. Solicite a liberação administrativa.');
            overlay.remove();
            await iniciarPainelAutenticado();
        } catch (error) {
            message.textContent = error.message || 'Falha de autenticação.';
        }
    });

    document.getElementById('dt-auth-verify').addEventListener('click', async () => {
        const otp = document.getElementById('dt-auth-otp').value.trim();
        if (!/^\d{6}$/.test(otp)) {
            message.textContent = 'Informe o código de seis dígitos.';
            return;
        }
        message.textContent = 'Verificando código...';
        try {
            const result = await dtAuthClient.emailOtp.verifyEmail({
                email: dtPendingEmail,
                otp,
            });
            if (result?.error) throw new Error(result.error.message || 'Código inválido ou expirado.');
            let session = await dtAuthClient.getSession();
            if (!session?.data?.user && dtPendingPassword) {
                const login = await dtAuthClient.signIn.email({
                    email: dtPendingEmail,
                    password: dtPendingPassword,
                });
                if (login?.error) throw new Error(login.error.message || 'E-mail confirmado. Entre novamente.');
                session = await dtAuthClient.getSession();
            }
            dtPendingPassword = '';
            if (!session?.data?.user) throw new Error('E-mail confirmado. Faça login novamente.');
            window.dtAuthToken = await refreshAuthToken();
            const me = await fetch(API_BASE + '/api/me', { headers: await authHeaders() });
            if (!me.ok) throw new Error((await me.json()).detail || 'Acesso não autorizado.');
            const profile = await me.json();
            if (!profile.access) throw new Error('Conta criada como leitor. Um administrador precisa liberar o perfil.');
            overlay.remove();
            await iniciarPainelAutenticado();
        } catch (error) {
            message.textContent = error.message || 'Não foi possível validar o código.';
        }
    });

    document.getElementById('dt-auth-resend').addEventListener('click', async () => {
        try {
            const result = await dtAuthClient.emailOtp.sendVerificationOtp({
                email: dtPendingEmail,
                type: 'email-verification',
            });
            if (result?.error) throw new Error(result.error.message || 'Não foi possível reenviar o código.');
            message.textContent = 'Novo código enviado. Confira seu e-mail.';
        } catch (error) {
            message.textContent = error.message || 'Falha ao reenviar o código.';
        }
    });
}

async function iniciarPainelAutenticado() {
    const meResponse = await fetch(API_BASE + '/api/me', { headers: await authHeaders() });
    if (!meResponse.ok) {
        mostrarTelaAutenticacao('Sessão inválida. Entre novamente.');
        return;
    }
    const me = await meResponse.json();
    if (!me.access) {
        mostrarTelaAutenticacao('Seu perfil ainda não tem permissão de editor ou administrador.');
        return;
    }
    if (!document.getElementById('dt-logout')) {
        const logout = document.createElement('button');
        logout.id = 'dt-logout';
        logout.type = 'button';
        logout.textContent = 'Sair';
        logout.style.cssText = 'position:fixed;top:12px;right:16px;z-index:9998;padding:8px 12px;border-radius:8px;cursor:pointer';
        logout.addEventListener('click', async () => {
            await dtAuthClient.signOut();
            window.dtAuthToken = null;
            window.location.reload();
        });
        document.body.appendChild(logout);
    }
    await loadStateFromAPI();
    setInterval(checkHealthReal, 30000);
    checkHealthReal();
}

async function inicializarAutenticacao() {
    try {
        const configResponse = await fetch(API_BASE + '/auth/config');
        if (!configResponse.ok) throw new Error('Configuração do Neon Auth indisponível.');
        const config = await configResponse.json();
        const { createAuthClient } = await import('https://esm.sh/@neon/auth@0.8.2');
        dtAuthClient = createAuthClient(config.base_url, {\n            fetchOptions: { credentials: 'include' },\n        });
        const session = await dtAuthClient.getSession();
        if (session?.data?.user) {
            window.dtAuthToken = await refreshAuthToken();
            await iniciarPainelAutenticado();
        } else {
            mostrarTelaAutenticacao();
        }
    } catch (error) {
        mostrarTelaAutenticacao(error.message || 'Não foi possível iniciar a autenticação.');
    }
}

window.addEventListener('DOMContentLoaded', inicializarAutenticacao);

// ------------------------------------------------------------------
// Radar Tech: leitura autenticada das tabelas existentes.
// Nenhuma ação de aprovação/publicação é exposta pelo painel nesta fase.
// ------------------------------------------------------------------
window.loadRadarModule = async function() {
    const root = document.getElementById('radar-module-content');
    if (!root) return;
    root.textContent = 'Carregando dados reais do Radar Tech...';
    try {
        const [summary, updates, publications] = await Promise.all([
            apiGet('/api/radar/summary'),
            apiGet('/api/radar/updates?limit=20'),
            apiGet('/api/radar/publications?limit=20')
        ]);
        const fmtDate = value => {
            if (!value) return '—';
            const date = new Date(value);
            return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString('pt-BR');
        };
        const safeExternalUrl = value => {
            try {
                const url = new URL(value);
                return url.protocol === 'https:' ? esc(url.href) : '';
            } catch {
                return '';
            }
        };
        const updateRows = updates.length ? updates.map(item => `
            <tr>
                <td>${esc(item.title || 'Sem título')}</td>
                <td>${esc(item.topic || '—')}</td>
                <td>${esc(item.classificacao || '—')}</td>
                <td>${esc(item.status || '—')}</td>
                <td>${fmtDate(item.data_atualizacao)}</td>
            </tr>`).join('') : '<tr><td colspan="5">Nenhuma atualização encontrada no banco.</td></tr>';
        const publicationRows = publications.length ? publications.map(item => {
            const externalUrl = safeExternalUrl(item.external_url);
            return `
                <tr>
                    <td>${esc(item.title || '—')}</td>
                    <td>${esc(item.platform || '—')}</td>
                    <td>${esc(item.status || '—')}</td>
                    <td>${Number(item.attempts || 0)}</td>
                    <td>${externalUrl ? `<a href="${externalUrl}" target="_blank" rel="noopener noreferrer">Abrir publicação</a>` : '—'}</td>
                </tr>`;
        }).join('') : '<tr><td colspan="5">Nenhuma publicação registrada.</td></tr>';
        const publicationTotals = (summary.publications || []).map(item =>
            `${esc(item.platform)}: ${Number(item.total || 0)} ${esc(item.status)}`
        ).join(' · ') || 'Nenhuma publicação registrada';
        root.innerHTML = `
            <div class="cards-grid">
                <div class="card"><div class="card-title">Atualizações</div><div class="card-value">${Number(summary.updates?.total || 0)}</div><div class="card-meta">Registros reais em radar_updates</div></div>
                <div class="card"><div class="card-title">Aprovadas</div><div class="card-value">${Number(summary.updates?.aprovados || 0)}</div><div class="card-meta">Atualizações aprovadas</div></div>
                <div class="card"><div class="card-title">Rascunhos</div><div class="card-value">${Number(summary.updates?.rascunhos || 0)}</div><div class="card-meta">Aguardando validação</div></div>
                <div class="card"><div class="card-title">Sinais coletados</div><div class="card-value">${Number(summary.signals || 0)}</div><div class="card-meta">Registros em radar_signals</div></div>
            </div>
            <div class="section">
                <div class="section-header"><span class="section-title">Atualizações recentes</span><a href="https://digitaltech.digital/radar-tech" target="_blank" rel="noopener noreferrer">Abrir Radar público ↗</a></div>
                <div class="section-body"><div style="overflow-x:auto"><table class="data-table">
                    <thead><tr><th>Título</th><th>Tema</th><th>Classificação</th><th>Status</th><th>Atualização</th></tr></thead>
                    <tbody>${updateRows}</tbody>
                </table></div></div>
            </div>
            <div class="section">
                <div class="section-header"><span class="section-title">Histórico de distribuição social</span></div>
                <div class="section-body">
                    <p>${publicationTotals}</p>
                    <div style="overflow-x:auto"><table class="data-table">
                        <thead><tr><th>Atualização</th><th>Rede</th><th>Status</th><th>Tentativas</th><th>Link</th></tr></thead>
                        <tbody>${publicationRows}</tbody>
                    </table></div>
                </div>
            </div>`;
    } catch (error) {
        root.innerHTML = `<div class="empty-state"><h3>Não foi possível consultar o Radar Tech</h3><p>${esc(error.message || 'Falha na API')}</p><button class="btn btn-primary" onclick="loadRadarModule()">Tentar novamente</button></div>`;
    }
};
