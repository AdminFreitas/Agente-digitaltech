"""Seleção de pautas evergreen por cobertura do catálogo e sinais observados."""
from __future__ import annotations
import re
import unicodedata
from datetime import datetime, timezone

CLUSTERS_POR_CATEGORIA = {
    "Inteligência Artificial": [("Fundamentos e modelos", ("modelo", "llm", "fundamento", "embedding", "token")), ("Aplicações e automação", ("aplicacao", "automacao", "agente", "workflow", "integracao")), ("Avaliação e segurança", ("avaliacao", "seguranca", "privacidade", "alucinacao", "risco")), ("Dados e infraestrutura", ("dados", "vetor", "gpu", "treinamento", "inferencia"))],
    "Programação": [("Fundamentos e linguagens", ("python", "javascript", "linguagem", "estrutura", "algoritmo")), ("Arquitetura e APIs", ("arquitetura", "api", "backend", "microsservico", "design")), ("Testes e qualidade", ("teste", "qualidade", "debug", "refatoracao", "ci")), ("Performance e manutenção", ("performance", "memoria", "otimizacao", "manutencao", "escala"))],
    "Banco de Dados": [("Modelagem e integridade", ("modelagem", "normalizacao", "relacionamento", "integridade", "schema")), ("SQL e consultas", ("sql", "consulta", "join", "transacao", "cte")), ("Índices e performance", ("indice", "index", "performance", "query", "explain")), ("Backup e recuperação", ("backup", "recuperacao", "replicacao", "restore", "disaster"))],
    "Cibersegurança": [("Fundamentos e ameaças", ("ameaca", "malware", "phishing", "vulnerabilidade", "risco")), ("Segurança de aplicações", ("api", "web", "owasp", "autenticacao", "autorizacao")), ("Redes e infraestrutura", ("rede", "firewall", "dns", "vpn", "segmentacao")), ("Resposta e governança", ("incidente", "resposta", "auditoria", "backup", "governanca"))],
    "Cloud e DevOps": [("Infraestrutura e arquitetura", ("cloud", "infraestrutura", "arquitetura", "container", "kubernetes")), ("CI/CD e automação", ("pipeline", "deploy", "ci", "cd", "automacao")), ("Observabilidade e confiabilidade", ("monitoramento", "log", "metricas", "observabilidade", "disponibilidade")), ("Custos e segurança", ("custo", "seguranca", "permissao", "iam", "segredo"))],
    "Desenvolvimento Web": [("Frontend e experiência", ("frontend", "react", "css", "acessibilidade", "interface")), ("Backend e APIs", ("backend", "api", "http", "autenticacao", "rest")), ("Dados e integração", ("banco", "integracao", "cache", "fila", "webhook")), ("Performance e SEO técnico", ("performance", "seo", "renderizacao", "cache", "core web vitals"))],
    "Engenharia de Software": [("Arquitetura e design", ("arquitetura", "design", "modularidade", "ddd", "dependencia")), ("Testes e qualidade", ("teste", "qualidade", "cobertura", "regressao", "automacao")), ("Entrega e manutenção", ("deploy", "versionamento", "manutencao", "rollback", "ci")), ("Observabilidade e operação", ("observabilidade", "log", "monitoramento", "incidente", "sre"))],
    "Open Source": [("Ecossistema e licenças", ("licenca", "comunidade", "governanca", "contribuicao", "projeto")), ("Uso e integração", ("integracao", "instalacao", "configuracao", "ferramenta", "api")), ("Segurança e manutenção", ("seguranca", "dependencia", "supply chain", "atualizacao", "manutencao")), ("Contribuição técnica", ("pull request", "issue", "teste", "documentacao", "codigo"))],
    "Carreira": [("Fundamentos profissionais", ("carreira", "portfolio", "curriculo", "habilidade", "estudo")), ("Prática e projetos", ("projeto", "portfolio", "git", "pratica", "laboratorio")), ("Processos seletivos", ("entrevista", "selecao", "vaga", "recrutamento", "tecnico")), ("Aprendizagem contínua", ("aprendizagem", "curso", "certificacao", "ingles", "estudo"))],
}

def _normalizar(valor: str) -> str:
    texto = unicodedata.normalize('NFKD', str(valor or '').lower())
    texto = ''.join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r'[^a-z0-9]+', ' ', texto).strip()

def _campos(item) -> tuple[str, str]:
    if isinstance(item, dict):
        return str(item.get("categoria") or ""), str(item.get("titulo") or "")
    return str(getattr(item, "categoria", "") or ""), str(getattr(item, "titulo", "") or "")

def selecionar_categoria_evergreen(categorias: list[str], catalogo: list, now: datetime | None = None) -> str:
    """Prioriza categorias menos cobertas; usa rotação semanal quando não há catálogo."""
    if not categorias:
        raise ValueError("lista_de_categorias_vazia")
    if not catalogo:
        atual = now or datetime.now(timezone.utc)
        return categorias[atual.isocalendar().week % len(categorias)]
    contagens = {categoria: 0 for categoria in categorias}
    for item in catalogo:
        categoria, _ = _campos(item)
        chave = _normalizar(categoria)
        for candidata in categorias:
            if chave and chave == _normalizar(candidata):
                contagens[candidata] += 1
                break
    return min(enumerate(categorias), key=lambda par: (contagens[par[1]], par[0]))[1]

def construir_estrategia_evergreen(categoria: str, catalogo: list, sinais: list[dict] | None = None) -> dict:
    """Retorna cluster subcoberto, lacunas e sinais com evidência para orientar a pauta."""
    clusters = CLUSTERS_POR_CATEGORIA.get(categoria, [])
    titulos = [_campos(item)[1] for item in catalogo or []]
    contagens = []
    for nome, termos in clusters:
        total = 0
        for titulo in titulos:
            titulo_norm = _normalizar(titulo)
            if any(_normalizar(termo) and _normalizar(termo) in titulo_norm for termo in termos):
                total += 1
        contagens.append((total, nome))
    contagens.sort(key=lambda item: (item[0], item[1]))
    lacunas = [nome for total, nome in contagens if total == 0]
    prioritario = contagens[0][1] if contagens else ''
    sinais_validos = []
    for item in sinais or []:
        tema = str(item.get("topic") or "").strip()
        urls = item.get("evidence_urls") or []
        if tema and urls:
            sinais_validos.append(tema)
    return {
        "cluster_prioritario": prioritario, "lacunas_catalogo": lacunas[:5],
        "sinais_demanda": sinais_validos[:3],
        "demanda_base": "sinais_editoriais_com_evidencia; sem estimativa de volume de buscas",
        "cobertura_clusters": [{"cluster": nome, "artigos_catalogo": total} for total, nome in contagens],
    }
