/* Diretório de Ferramentas Google do CRM DigitalTech.
   Os cards e links abrem serviços oficiais. Nenhuma integração é simulada. */
(function () {
  "use strict";

  const cards = [
    { category: "Análise e Métricas", name: "Google Analytics 4", description: "Consultar audiência, sessões e comportamento.", url: "https://analytics.google.com/analytics/web/" },
    { category: "SEO e Métricas", name: "Google Search Console", description: "Consultar cliques, impressões e indexação.", url: "https://search.google.com/search-console" },
    { category: "Rastreamento", name: "Google Tag Manager", description: "Acessar e acompanhar o contêiner de tags.", url: "https://tagmanager.google.com/" },
    { category: "Desempenho", name: "PageSpeed Insights", description: "Analisar velocidade e experiência das páginas.", url: "https://pagespeed.web.dev/" },
    { category: "Tendências", name: "Google Trends", description: "Pesquisar assuntos e tendências para o Radar Tech.", url: "https://trends.google.com/trends/" },
    { category: "Monetização", name: "Google AdSense", description: "Acompanhar monetização e desempenho dos anúncios.", url: "https://adsense.google.com/" },
    { category: "Leads e Atendimento", name: "Google Forms", description: "Abrir formulários para pesquisas e coleta de informações.", url: "https://forms.google.com/" },
    { category: "Publicidade", name: "Google Ads", description: "Acessar campanhas, anúncios e configurações de publicidade.", url: "https://ads.google.com/" }
  ];

  const links = [
    { category: "Rastreamento", name: "Tag Assistant", url: "https://tagassistant.google.com/" },
    { category: "Relatórios", name: "Data Studio", url: "https://datastudio.google.com/" },
    { category: "SEO", name: "Rich Results Test", url: "https://search.google.com/test/rich-results" },
    { category: "Pesquisa de palavras-chave", name: "Keyword Planner", url: "https://ads.google.com/home/tools/keyword-planner/" },
    { category: "Pesquisa de mercado", name: "Think with Google", url: "https://www.thinkwithgoogle.com/intl/pt-br/" },
    { category: "Monitoramento", name: "Google Alerts", url: "https://www.google.com/alerts" },
    { category: "Monetização", name: "Reader Revenue Manager", url: "https://publishercenter.google.com/" },
    { category: "Publicidade", name: "Google Ads Editor", url: "https://ads.google.com/home/tools/ads-editor/" }
  ];

  function externalLink(item, button) {
    const cls = button ? "btn btn-primary" : "btn";
    return '<a class="' + cls + '" href="' + item.url + '" target="_blank" rel="noopener noreferrer">' +
      item.name + ' ↗</a>';
  }

  function renderGoogleTools() {
    const root = document.getElementById("content-area");
    if (!root) return;
    const categories = [...new Set(cards.map(item => item.category))];
    const cardSections = categories.map(category => {
      const items = cards.filter(item => item.category === category);
      return '<section class="section"><div class="section-header"><span class="section-title">' +
        category + '</span></div><div class="section-body"><div class="cards-grid">' +
        items.map(item => '<article class="card"><div class="card-title">' + item.name +
          '</div><div class="card-meta">' + item.description +
          '</div><div class="card-meta" style="margin-top:10px">Acesso externo · API não conectada</div><div style="margin-top:14px">' +
          externalLink(item, true) + '</div></article>').join("") +
        '</div></div></section>';
    }).join("");

    const linkCategories = [...new Set(links.map(item => item.category))];
    const linkSections = linkCategories.map(category => {
      const items = links.filter(item => item.category === category);
      return '<div class="form-group"><div class="form-label">' + category +
        '</div><div class="filters-bar">' + items.map(item => externalLink(item, false)).join("") +
        '</div></div>';
    }).join("");

    root.innerHTML =
      '<div class="section"><div class="section-body"><p class="form-hint">Os cards e links abrem as ferramentas oficiais do Google em outra aba. A indicação “API não conectada” significa que o CRM ainda não consulta dados dessas contas; não há indicadores simulados.</p></div></div>' +
      cardSections +
      '<section class="section"><div class="section-header"><span class="section-title">Links externos</span></div><div class="section-body"><div class="form-grid">' +
      linkSections + '</div></div></section>';
  }

  const previousRenderPage = window.renderPage;
  if (typeof previousRenderPage !== "function") {
    console.error("Ferramentas Google: renderPage não foi encontrada.");
    return;
  }

  window.renderPage = function (page) {
    if (page === "google-tools") {
      const title = document.getElementById("page-title");
      const subtitle = document.getElementById("page-subtitle");
      if (title) title.textContent = "Ferramentas Google";
      if (subtitle) subtitle.textContent = "Acessos oficiais organizados por categoria";
      renderGoogleTools();
      return;
    }
    return previousRenderPage.apply(this, arguments);
  };
})();
