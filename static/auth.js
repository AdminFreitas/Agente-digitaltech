/* Sessão administrativa do CRM: cookie HttpOnly assinado pelo servidor. */
(() => {
  const overlay = document.getElementById('admin-login');
  const form = document.getElementById('admin-login-form');
  const errorBox = document.getElementById('admin-login-error');
  const app = document.querySelector('.app');
  const showLogin = (message='') => {
    if (app) app.style.visibility='hidden';
    if (overlay) overlay.hidden=false;
    if (errorBox) errorBox.textContent=message;
  };
  const showApp = () => {
    if (overlay) overlay.hidden=true;
    if (app) app.style.visibility='visible';
  };
  async function status() {
    try {
      const r=await fetch('/api/auth/status',{credentials:'same-origin',cache:'no-store'});
      if (r.ok && (await r.json()).authenticated) showApp();
      else showLogin();
    } catch (_) { showLogin('Não foi possível validar a sessão. Atualize a página.'); }
  }
  form?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const button=form.querySelector('button');
    button.disabled=true; button.textContent='Autenticando...';
    try {
      const r=await fetch('/api/auth/login',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:form.username.value,password:form.password.value})});
      const data=await r.json().catch(()=>({}));
      if (!r.ok) throw new Error(data.detail || 'Falha na autenticação.');
      form.reset(); showApp();
      window.dispatchEvent(new Event('crm:authenticated'));
    } catch (e) { showLogin(e.message); }
    finally { button.disabled=false; button.textContent='Entrar no CRM'; }
  });
  window.crmLogout=async()=>{await fetch('/api/auth/logout',{method:'POST',credentials:'same-origin'});showLogin();};
  status();
})();
