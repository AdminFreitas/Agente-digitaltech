"""
agents/pesquisador.py — Agente de Pesquisa Editorial DigitalTech

Responsabilidades:
  • pesquisar_tema()    → briefing editorial rico para artigos evergreen
  • pesquisar_noticias() → candidatos de notícias com qualificação e deduplicação
  • sugerir_tema()       → sugestão de pauta específica e original

O pesquisador NUNCA escreve o artigo final. Entrega contexto
estruturado para o editor.py e candidatos de notícias para o
editor_chefe.py.

Novidades desta versão (evolução do agente):
  • Classificação de prioridade editorial por notícia
    (urgente / relevante / aceitavel / fraco), usando as constantes
    RECENCIA_URGENTE_HORAS / RECENCIA_RELEVANTE_HORAS / RECENCIA_ACEITAVEL_HORAS
    que já existiam mas não eram aplicadas.
  • Classificação de veracidade por notícia
    (fato_reportado / hipotese / especulacao / nao_verificado), com
    atenção redobrada a temas sensíveis (dark tech, OSINT, ataques,
    vazamentos, mistérios) — nunca promove rumor a fato.
  • Contagem explícita de quantas fontes cobriram a mesma história
    (total_fontes), além da lista fontes_adicionais já existente.
  • Campos totalmente aditivos e com fallback seguro: nada do briefing
    ou dos candidatos de notícia existentes foi removido.

DEPENDÊNCIA: feedparser (pip install feedparser) — inalterada.
"""

from __future__ import annotations

import json
import re
import unicodedata
from html.parser import HTMLParser
from collections import defaultdict
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any

import requests

from radar.evidence import compactar_evidencias_para_prompt
from services.llm_service import gerar_texto, gerar_texto_com_metadados, gerar_json_com_metadados
from services.source_extractor import extrair_conteudo_fonte
from services.source_reliability import classificar_confiabilidade, dominio_registravel


# ═══════════════════════════════════════════════════════════════
# Constantes
# ═══════════════════════════════════════════════════════════════

FEEDS_NOTICIAS_TECH = [
    # Fontes primárias/oficiais primeiro; veículos independentes depois.
    "https://www.microsoft.com/en-us/security/blog/feed/",
    "https://aws.amazon.com/blogs/security/feed/",
    "https://github.blog/category/security/feed/",
    "https://blog.cloudflare.com/tag/security/rss/",
    "https://projectzero.google/feed.xml",
    "https://isc.sans.edu/rssfeed.xml",
    "https://www.bellingcat.com/feed/",
    "https://osintcurio.us/feed/",
    "https://techcrunch.com/feed/",
    "https://www.theverge.com/rss/index.xml",
    "https://feeds.arstechnica.com/arstechnica/technology-lab",
    "https://hnrss.org/frontpage",
]

# Intenções de busca válidas
INTENCOES_BUSCA = frozenset(
    {
        "informacional",
        "navegacional",
        "comercial",
        "transacional",
        "tutorial",
        "pratica",
        "investigativa",
        "noticiosa",
    }
)

# Níveis técnicos válidos
NIVEIS_TECNICOS = frozenset(
    {"iniciante", "intermediario", "avancado", "misto", "nao_especificado"}
)

# Palavras-chave para identificar conteúdo de baixa qualidade/spam
SPAM_KEYWORDS = frozenset(
    {
        "click here", "subscribe now", "limited time", "act now",
        "clique aqui", "inscreva-se agora", "tempo limitado",
        "promoção", "promocao", "desconto", "compre agora",
        "ganhe dinheiro", "ganhe dinheiro", "ganhe dinheiro",
    }
)

# Limite de horas para considerar notícia "recente"
RECENCIA_URGENTE_HORAS = 6
RECENCIA_RELEVANTE_HORAS = 24
RECENCIA_ACEITAVEL_HORAS = 72

# Classificações de prioridade editorial (usadas por editor_chefe.py)
PRIORIDADES_NOTICIA = frozenset({"urgente", "relevante", "aceitavel", "fraco"})

# Classificações de veracidade/verificabilidade de uma notícia.
# O pesquisador NUNCA declara algo como "fato confirmado" de forma absoluta —
# apenas descreve o que a(s) fonte(s) reportam e o grau de certeza do texto.
CLASSIFICACOES_VERACIDADE = frozenset(
    {"fato_reportado", "hipotese", "especulacao", "nao_verificado"}
)

# Sinais textuais de especulação (mais fortes que "necessita verificação" genérico)
_SINAIS_ESPECULACAO = (
    "especula", "especulação", "especulacao", "pode ser", "possivelmente",
    "talvez", "parece que", "indica que", "sugere que", "acredita-se",
)

# Sinais textuais de hipótese/rumor não oficial
_SINAIS_HIPOTESE = (
    "rumor", "supostamente", "alegadamente", "fontes dizem", "suposto",
    "alegação", "alegacao", "não confirmado", "nao confirmado",
    "não verificado", "nao verificado", "anônimo", "anonimo",
)

# Temas sensíveis (dark tech / OSINT / segurança) que exigem cuidado redobrado
# na distinção entre fato, hipótese e especulação.
TEMAS_SENSIVEIS_VERIFICACAO = (
    "dark web", "deep web", "vazamento", "leak", "hacker", "hackers",
    "espionagem", "osint", "invasão", "invasao", "ataque", "ataques",
    "vulnerabilidade", "vulnerabilidades", "crime digital", "crimes digitais",
    "ransomware", "malware", "phishing", "exploit", "breach", "mistério",
    "misterio",
)


# ═══════════════════════════════════════════════════════════════
# Estruturas de dados
# ═══════════════════════════════════════════════════════════════

@dataclass
class BriefingEvergreen:
    """Briefing editorial completo para artigos evergreen."""

    tema: str = ""
    categoria: str = ""
    intencao_busca: str = "informacional"
    pergunta_principal: str = ""
    angulo: str = ""
    publico_alvo: str = ""
    nivel_tecnico: str = "nao_especificado"
    pontos_chave: list[str] = field(default_factory=list)
    perguntas_secundarias: list[str] = field(default_factory=list)
    entidades: list[str] = field(default_factory=list)
    termos_relacionados: list[str] = field(default_factory=list)
    fontes_sugeridas: list[dict] = field(default_factory=list)
    links_oficiais: list[dict] = field(default_factory=list)
    ferramentas: list[dict] = field(default_factory=list)
    riscos_verificacao: list[str] = field(default_factory=list)
    oportunidades_imagem: list[str] = field(default_factory=list)
    oportunidades_link: list[str] = field(default_factory=list)
    problemas: list[str] = field(default_factory=list)
    evidencias: list[dict] = field(default_factory=list)
    estado_pesquisa: str = "pendente"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CandidatoNoticia:
    """Candidato de notícia qualificado."""

    titulo: str = ""
    resumo: str = ""
    fonte: str = ""
    link: str = ""
    guid: str = ""
    publicado_em: str = ""
    atualizado_em: str = ""
    data_coleta: str = ""
    categoria: str = ""
    entidades: list[str] = field(default_factory=list)
    tipo: str = "noticia"
    recencia_horas: float = -1.0
    fonte_tipo: str = "nao_classificada"
    confiabilidade: int = 50
    necessita_verificacao: bool = False
    fontes_adicionais: list[dict] = field(default_factory=list)
    problemas: list[str] = field(default_factory=list)
    prioridade: str = "nao_classificada"
    classificacao_veracidade: str = "fato_reportado"
    total_fontes: int = 1
    tema_sensivel: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ═══════════════════════════════════════════════════════════════
# Prompts
# ═══════════════════════════════════════════════════════════════

_PROMPT_BRIEFING_RICO = """Você é um pesquisador editorial sênior de um blog brasileiro de tecnologia chamado DigitalTech.

Sua tarefa é produzir um briefing editorial completo e estruturado em JSON para o tema fornecido. O briefing será consumido por um editor de conteúdo que escreverá o artigo final.

REGRAS FUNDAMENTAIS:
1. NUNCA invente URLs, fontes, estatísticas, especialistas ou eventos.
2. NUNCA transforme rumor em fato.
3. Se não souber algo, deixe o campo vazio ou com "nao_disponivel".
4. A intenção de busca deve ser uma das: informacional, navegacional, comercial, transacional, tutorial, pratica, investigativa.
5. A pergunta principal deve ser específica e guiar o editor.
6. Entidades devem ser nomes próprios reais (empresas, produtos, tecnologias, organizações).
7. Fontes sugeridas devem ser primárias quando possível (documentação oficial, site oficial, GitHub, NIST, CVE).
8. Links oficiais: só inclua URLs que você conhece e tem certeza de que existem.
9. Ferramentas: liste ferramentas reais relacionadas ao tema.
10. Riscos de verificação: aponte informações que possam estar desatualizadas, serem especulativas ou precisarem de confirmação.
11. Oportunidades de imagem: sugira tipos de imagens ou screenshots úteis.
12. Oportunidades de link: sugira tipos de links internos/externos úteis.
13. Não seja genérico. Seja específico e útil para um redator.

FORMATO DE RESPOSTA — JSON ESTRITO, sem markdown, sem explicações:

{{
  "intencao_busca": "informacional|navegacional|comercial|transacional|tutorial|pratica|investigativa",
  "pergunta_principal": "string",
  "angulo": "string",
  "publico_alvo": "string",
  "nivel_tecnico": "iniciante|intermediario|avancado|misto|nao_especificado",
  "pontos_chave": ["string", "string"],
  "perguntas_secundarias": ["string", "string"],
  "entidades": ["string", "string"],
  "termos_relacionados": ["string", "string"],
  "fontes_sugeridas": [{{"nome": "string", "tipo": "primaria|secundaria|nao_classificada"}}],
  "links_oficiais": [{{"nome": "string", "url": "string"}}],
  "ferramentas": [{{"nome": "string", "descricao": "string"}}],
  "riscos_verificacao": ["string", "string"],
  "oportunidades_imagem": ["string", "string"],
  "oportunidades_link": ["string", "string"]
}}

TEMA: {tema}
CATEGORIA: {categoria}

Gere o JSON agora."""


_BRIEFING_TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "intencao_busca": {
            "type": "string",
            "enum": ["informacional", "navegacional", "comercial", "transacional", "tutorial", "pratica", "investigativa"],
        },
        "pergunta_principal": {"type": "string"},
        "angulo": {"type": "string"},
        "publico_alvo": {"type": "string"},
        "nivel_tecnico": {
            "type": "string",
            "enum": ["iniciante", "intermediario", "avancado", "misto", "nao_especificado"],
        },
        "pontos_chave": {"type": "array", "items": {"type": "string"}},
        "perguntas_secundarias": {"type": "array", "items": {"type": "string"}},
        "entidades": {"type": "array", "items": {"type": "string"}},
        "termos_relacionados": {"type": "array", "items": {"type": "string"}},
        "fontes_sugeridas": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "nome": {"type": "string"},
                    "tipo": {"type": "string"},
                },
                "required": ["nome", "tipo"],
                "additionalProperties": False,
            },
        },
        "links_oficiais": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"nome": {"type": "string"}, "url": {"type": "string"}},
                "required": ["nome", "url"],
                "additionalProperties": False,
            },
        },
        "ferramentas": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"nome": {"type": "string"}, "descricao": {"type": "string"}},
                "required": ["nome", "descricao"],
                "additionalProperties": False,
            },
        },
        "riscos_verificacao": {"type": "array", "items": {"type": "string"}},
        "oportunidades_imagem": {"type": "array", "items": {"type": "string"}},
        "oportunidades_link": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "intencao_busca", "pergunta_principal", "angulo", "publico_alvo",
        "nivel_tecnico", "pontos_chave", "perguntas_secundarias", "entidades",
        "termos_relacionados", "fontes_sugeridas", "links_oficiais", "ferramentas",
        "riscos_verificacao", "oportunidades_imagem", "oportunidades_link",
    ],
    "additionalProperties": False,
}


def _lista_textos_briefing(valor: Any) -> list[str]:
    if not isinstance(valor, list):
        return []
    return [item.strip() for item in valor if isinstance(item, str) and item.strip()]


def _lista_objetos_briefing(valor: Any, campos: tuple[str, ...]) -> list[dict]:
    if not isinstance(valor, list):
        return []
    saida = []
    for item in valor:
        if not isinstance(item, dict):
            continue
        objeto = {
            campo: str(item.get(campo, "")).strip()
            for campo in campos
        }
        if all(objeto.values()):
            saida.append(objeto)
    return saida


def _briefing_de_dados_estruturados(dados: dict, tema: str, categoria: str) -> BriefingEvergreen:
    if not isinstance(dados, dict):
        raise ValueError("briefing estruturado não é um objeto")

    links = _lista_objetos_briefing(dados.get("links_oficiais"), ("nome", "url"))
    links = [
        link for link in links
        if link["url"].startswith(("https://", "http://"))
    ]

    return BriefingEvergreen(
        tema=tema,
        categoria=categoria,
        intencao_busca=str(dados.get("intencao_busca") or "").strip(),
        pergunta_principal=str(dados.get("pergunta_principal") or "").strip(),
        angulo=str(dados.get("angulo") or "").strip(),
        publico_alvo=str(dados.get("publico_alvo") or "").strip(),
        nivel_tecnico=str(dados.get("nivel_tecnico") or "").strip(),
        pontos_chave=_lista_textos_briefing(dados.get("pontos_chave")),
        perguntas_secundarias=_lista_textos_briefing(dados.get("perguntas_secundarias")),
        entidades=_lista_textos_briefing(dados.get("entidades")),
        termos_relacionados=_lista_textos_briefing(dados.get("termos_relacionados")),
        fontes_sugeridas=_lista_objetos_briefing(dados.get("fontes_sugeridas"), ("nome", "tipo")),
        links_oficiais=links,
        ferramentas=_lista_objetos_briefing(dados.get("ferramentas"), ("nome", "descricao")),
        riscos_verificacao=_lista_textos_briefing(dados.get("riscos_verificacao")),
        oportunidades_imagem=_lista_textos_briefing(dados.get("oportunidades_imagem")),
        oportunidades_link=_lista_textos_briefing(dados.get("oportunidades_link")),
    )


_PROMPT_SUGERIR_TEMA = """Você é um editor de pauta sênior do blog DigitalTech, especializado em tecnologia.

Sua tarefa é sugerir UM tema específico e interessante para um artigo evergreen (atemporal) na categoria fornecida.

REGRAS:
1. O tema deve ser ESPECÍFICO, não genérico.
2. Deve ter utilidade prática para o leitor.
3. Deve ter potencial de tráfego de busca orgânica.
4. Deve ser original e não repetir temas já publicados.
5. Deve estar alinhado com a linha editorial: IA, cibersegurança, OSINT, programação, cloud, DevOps, privacidade, ferramentas.
6. A pergunta central deve guiar o conteúdo.
7. Prefira temas com documentação pública abundante, fonte primária oficial e cobertura secundária independente facilmente localizáveis.
8. Evite temas excessivamente nichados, mercados clandestinos, serviços ocultos ou assuntos que dependam de fontes inacessíveis. Não proponha um tema se não houver caminho claro para corroborá-lo publicamente.

Exemplos RUINS (genéricos):
- "Entenda a importância da inteligência artificial"
- "Como funciona a cibersegurança"
- "Tudo sobre Python"

Exemplos BONS (específicos):
- "Como um atacante pode descobrir a tecnologia usada por um site usando apenas informações públicas"
- "Como verificar se um domínio expõe tecnologias e serviços sem realizar nenhum ataque"
- "O que mudou no Python 3.14 e quem realmente precisa atualizar"
- "Como usar OSINT para identificar infraestrutura de phishing antes do ataque"

Responda APENAS com o tema sugerido, em uma única linha, sem numeração, sem aspas, sem explicação.

Categoria: {categoria}
{bloqueio}
Tema sugerido:"""


# ═══════════════════════════════════════════════════════════════
# API PÚBLICA — pesquisar_tema()
# ═══════════════════════════════════════════════════════════════

def _briefing_deterministico_de_evidencias(
    tema: str,
    categoria: str,
    evidencias: list[dict],
) -> BriefingEvergreen | None:
    """Monta briefing neutro a partir de fontes já extraídas quando o LLM falha."""
    primarias = []
    secundarias = []
    dominios_vistos = set()
    for item in evidencias:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or item.get("url_canonica_fonte") or "").strip()
        dominio = dominio_registravel(url)
        confiabilidade = item.get("confiabilidade")
        nivel = (
            confiabilidade.get("nivel")
            if isinstance(confiabilidade, dict) and confiabilidade.get("nivel")
            else classificar_confiabilidade(url).get("nivel")
        )
        if not dominio or dominio in dominios_vistos or nivel not in {"alta", "media"}:
            continue
        dominios_vistos.add(dominio)
        (primarias if nivel == "alta" else secundarias).append(item)

    if not primarias or not secundarias:
        return None

    def ponto_fonte(item: dict, tipo: str) -> str:
        titulo = str(item.get("titulo_fonte") or item.get("titulo") or item.get("site_fonte") or "Fonte consultada").strip()
        trecho = re.sub(r"\s+", " ", str(item.get("conteudo_fonte") or item.get("resumo") or "")).strip()[:220]
        return f"{tipo}: {titulo}" + (f" — trecho extraído: {trecho}" if trecho else "")

    pontos = [ponto_fonte(item, "Fonte primária") for item in primarias[:2]]
    pontos.extend(ponto_fonte(item, "Fonte independente") for item in secundarias[:2])
    pontos.append(
        "Limite editorial: distinguir o que está documentado nas fontes do que é interpretação; "
        "não acrescentar números, causalidade ou impactos sem evidência explícita."
    )
    return BriefingEvergreen(
        tema=tema,
        categoria=categoria,
        intencao_busca="informacional",
        pergunta_principal=f"O que as fontes primárias e independentes confirmam sobre {tema}?",
        angulo=(
            "Explicar o tema a partir das evidências extraídas, confrontando documentação primária "
            "com fontes independentes e explicitando os limites do que foi confirmado."
        ),
        publico_alvo="Leitores interessados em tecnologia, com conhecimentos básicos do tema.",
        nivel_tecnico="intermediario",
        pontos_chave=pontos[:5],
        perguntas_secundarias=[
            "Quais pontos são confirmados por documentação primária?",
            "Que contexto independente complementa as fontes primárias?",
            "Quais limites impedem conclusões além das evidências disponíveis?",
        ],
        termos_relacionados=_termos_busca_artigo(tema)[:8],
        riscos_verificacao=[
            "Não extrapolar números, impactos ou relações causais não explicitados nas fontes extraídas."
        ],
        problemas=["briefing_deterministico_por_indisponibilidade_ou_resposta_incompleta_do_llm"],
        evidencias=evidencias,
        estado_pesquisa="ok",
    )


def pesquisar_tema(tema: str, categoria: str) -> dict:
    """
    Expande um tema de artigo evergreen em um briefing editorial rico.

    Retorna um dict plano compatível com o pipeline existente,
    contendo todos os campos do briefing (antigos + novos).
    """
    # 1. Descobrir e extrair fontes antes de chamar o LLM. O modelo não pode
    # escolher URLs e depois transformar as próprias sugestões em evidência.
    evidencias, erros = _descobrir_e_extrair_fontes(tema)
    if not evidencias:
        return BriefingEvergreen(
            tema=tema,
            categoria=categoria,
            problemas=erros or ["pesquisa_insuficiente: nenhuma fonte encontrada"],
            evidencias=[],
            estado_pesquisa=(
                "pesquisa_insuficiente"
                if any("fontes_tematicamente_insuficientes" in erro for erro in erros)
                else "erro_extracao" if any("extracao" in erro for erro in erros)
                else "erro_descoberta"
            ),
        ).to_dict()

    # 2. O briefing só é solicitado depois de as evidências estarem prontas.
    evidencias_prompt = compactar_evidencias_para_prompt(evidencias, tema)
    prompt = (
        _montar_prompt_briefing_com_evidencias(tema, categoria, evidencias_prompt)
        + "\n\nA saída deve ser enviada pela chamada da ferramenta estruturada "
        + "registrar_briefing_investigativo. Não escreva JSON, Markdown ou explicações "
        + "no texto da resposta. Use somente as evidências fornecidas."
    )

    # 3. Tool calling em endpoint gratuito: o modelo devolve argumentos da função,
    # não texto livre. Se faltar campo essencial, solicitamos correção ao mesmo
    # conjunto de modelos gratuitos; nunca excluímos o único provedor configurado.
    briefing = BriefingEvergreen(tema=tema, categoria=categoria)
    briefing_deterministico = False
    for tentativa in range(3):
        try:
            resultado_llm = gerar_json_com_metadados(
                prompt=prompt,
                nome_funcao="registrar_briefing_investigativo",
                descricao_funcao=(
                    "Retorne o briefing editorial usando apenas as evidências já "
                    "extraídas. Não invente fontes, URLs, números ou fatos."
                ),
                schema=_BRIEFING_TOOL_SCHEMA,
                tentativas_por_modelo=1,
            )
            briefing = _briefing_de_dados_estruturados(
                resultado_llm.get("dados", {}),
                tema=tema,
                categoria=categoria,
            )
        except Exception as exc:
            # gerar_json_com_metadados já percorre a cadeia de provedores e modelos.
            # Repetir a mesma chamada após erro de disponibilidade só consome mais
            # quota; as evidências extraídas alimentam o fallback determinístico.
            erros.append(f"servico_llm_indisponivel:{type(exc).__name__}")
            break

        briefing = _validar_e_fallback_briefing(briefing)
        essenciais_ok = bool(
            briefing.pergunta_principal
            and briefing.angulo
            and len(briefing.pontos_chave) >= 3
        )
        if essenciais_ok:
            break
        if tentativa < 2:
            faltantes = []
            if not briefing.pergunta_principal:
                faltantes.append("pergunta_principal")
            if not briefing.angulo:
                faltantes.append("angulo")
            if len(briefing.pontos_chave) < 3:
                faltantes.append("pontos_chave (mínimo de três itens)")
            prompt += (
                "\n\nA chamada anterior retornou dados incompletos. Corrija os campos: "
                + ", ".join(faltantes)
                + ". Preserve os fatos exclusivamente das evidências fornecidas. "
                + "Não invente fontes, URLs, números ou afirmações. "
                + "Use a ferramenta registrar_briefing_investigativo."
            )

    # 4. Se o provedor não entregar JSON completo, usa apenas os trechos já extraídos.
    # A validação factual final e a exigência de fonte primária + secundária permanecem.
    campos_incompletos = not (
        briefing.pergunta_principal and briefing.angulo and len(briefing.pontos_chave) >= 3
    )
    servico_indisponivel = any(erro.startswith("servico_llm_indisponivel") for erro in erros)
    if servico_indisponivel or campos_incompletos:
        fallback = _briefing_deterministico_de_evidencias(tema, categoria, evidencias)
        if fallback is not None:
            briefing = fallback
            briefing_deterministico = True

    # 5. Validação final: briefing determinístico só é aceito com fontes primárias e secundárias extraídas.
    briefing.tema = tema
    briefing.categoria = categoria
    briefing = _validar_e_fallback_briefing(briefing)
    briefing.evidencias = evidencias
    urls_com_evidencia = {
        str(item.get("url") or "").strip()
        for item in evidencias
        if isinstance(item, dict) and str(item.get("url") or "").strip()
    }
    # Links oficiais sugeridos só podem sobreviver se já estiverem entre as
    # URLs efetivamente extraídas; o modelo não cria fontes por conta própria.
    briefing.links_oficiais = [
        link for link in briefing.links_oficiais
        if isinstance(link, dict) and link.get("url") in urls_com_evidencia
    ]
    campos_essenciais_ausentes = not all((
        briefing.pergunta_principal,
        briefing.angulo,
    )) or len(briefing.pontos_chave) < 3
    if any(erro.startswith("servico_llm_indisponivel") for erro in erros) and not briefing_deterministico:
        briefing.estado_pesquisa = "erro_servico"
    elif campos_essenciais_ausentes:
        briefing.estado_pesquisa = "pesquisa_insuficiente"
        briefing.problemas.append("briefing_incompleto: campos editoriais essenciais ausentes após recuperação")
    else:
        briefing.estado_pesquisa = "ok"
    if erros:
        briefing.problemas.extend(erros)
    return briefing.to_dict()


def _termos_busca_artigo(tema: str) -> list[str]:
    """Expande termos técnicos; preserva siglas curtas como S3, DNS, CI/CD e AWS."""
    stopwords = {
        "como", "para", "sobre", "qual", "quem", "com", "uma", "um",
        "das", "dos", "que", "por", "entre", "usar", "usando", "fazer",
        "guia", "pratico", "prática", "estrategias", "estratégias",
        "executar", "planejar", "implementar", "entender", "melhor",
        "mercado", "oculto", "oculta", "vale", "milhões", "milhoes",
    }
    sinonimos = {
        "migração": "migration", "migracao": "migration",
        "monólito": "monolith", "monolito": "monolith",
        "microsserviços": "microservices", "microsservicos": "microservices",
        "arquitetura": "architecture", "segurança": "security",
        "cibersegurança": "cybersecurity", "ciberseguranca": "cybersecurity",
        "nuvem": "cloud", "aprendizado": "learning",
        "desenvolvimento": "development", "banco": "database",
        "dados": "data", "vulnerabilidade": "vulnerability",
        "vulnerabilidades": "vulnerabilities", "ameaças": "threats",
        "ameacas": "threats", "criptografia": "cryptography",
        "ferramentas": "tools", "redes": "networking",
        "zero-day": "zero day", "zero_day": "zero day",
        "falha": "vulnerability", "falhas": "vulnerabilities",
        "celular": "mobile", "celulares": "mobile devices",
        "smartphone": "mobile", "smartphones": "mobile devices",
        "osint": "open source intelligence",
        "rastrear": "track", "rastreamento": "tracking",
        "anônimo": "anonymous", "anonimo": "anonymous", "anonimato": "anonymity",
        "proxy": "proxy server", "proxies": "proxy servers",
        "identidade": "identity", "privacidade": "privacy",
        "phishing": "phishing infrastructure",
        "infraestrutura": "infrastructure",
        "servidores": "servers",
        "rastrear": "track", "rastreamento": "tracking",
        "anônimo": "anonymous", "anonimo": "anonymous", "anonimato": "anonymity",
        "proxy": "proxy server", "proxies": "proxy servers",
        "identidade": "identity", "privacidade": "privacy",
        "zero-day": "zero day",
        "zero_day": "zero day",
        "falha": "vulnerability",
        "falhas": "vulnerabilities",
        "celular": "mobile",
        "celulares": "mobile devices",
        "smartphone": "mobile",
        "smartphones": "mobile devices",
    }
    termos = []
    for termo in re.findall(r"[\wÀ-ÿ][\wÀ-ÿ.+#-]{1,}", tema.lower()):
        termo = termo.strip(".+#-")
        if (len(termo) < 4 and termo not in _SIGLAS_TECNICAS_BUSCA) or termo in stopwords:
            continue
        if termo not in termos:
            termos.append(termo)
        equivalente = sinonimos.get(termo)
        if equivalente and equivalente not in termos:
            termos.append(equivalente)
    return termos


_STOPWORDS_RELEVANCIA = frozenset({
    "como", "usar", "para", "sobre", "qual", "quem", "com", "uma", "um",
    "das", "dos", "que", "por", "entre", "sem", "apenas", "pode", "podem",
    "seu", "sua", "seus", "suas", "nao", "not", "without", "de", "da", "do", "em", "no", "na",
    "nos", "nas", "e", "ou", "a", "o", "os", "as", "um", "uma",
})

_TERMOS_GENERICOS_RELEVANCIA = frozenset({
    "infraestrutura", "infrastructure", "seguranca", "security", "tecnologia", "technology",
    "digital", "publico", "public", "informacao", "information",
    "dados", "data", "sistema", "systems", "ferramenta", "tools",
    "rede", "redes", "network", "networks", "mapear", "map", "mapping", "identificar", "identify",
    "pesquisador", "pesquisadores", "baixo", "custo", "rede", "aberto", "abertos",
})

_SINONIMOS_RELEVANCIA = {
    "osint": ("osint", "open source intelligence"),
    "rastrear": ("rastrear", "rastreamento", "track", "tracking", "trace", "tracing"),
    "rastreamento": ("rastreamento", "rastrear", "tracking", "track", "trace"),
    "proxy": ("proxy", "proxies", "proxy server", "proxy servers", "anonymous proxy", "open proxy", "forward proxy", "reverse proxy"),
    "proxies": ("proxies", "proxy", "proxy server", "proxy servers", "anonymous proxy"),
    "anonimo": ("anonimo", "anonimos", "anonymous", "anonymity", "tor network"),
    "anonimos": ("anonimo", "anonimos", "anonymous", "anonymity", "tor network"),
    "anonima": ("anonima", "anonymous", "anonymity", "tor network"),
    "anonimato": ("anonimato", "anonymity", "anonymity network", "tor network", "tor"),
    "servidores": ("servidor", "servidores", "server", "servers", "relay", "relays"),
    "expostos": ("exposto", "expostos", "exposed", "exposure", "exposed services"),
    "exposto": ("exposto", "expostos", "exposed", "exposure"),
    "explorados": ("explorado", "explorados", "exploited", "exploitation"),
    "tor": ("tor", "tor project", "tor network"),
    "anônimos": ("anonimo", "anonimos", "anonymous", "anonymity"),
    "cibercrime": ("cibercrime", "cybercrime", "cyber crime"),
    "violar": ("violar", "violacao", "violate", "violating", "legal compliance"),
    "metadados": ("metadado", "metadados", "metadata", "resource record", "resource records", "dns record", "dns records"),
    "dns": ("dns", "domain name system"),
    "cabecalhos": ("cabecalho", "cabecalhos", "header", "headers"),
    "http": ("http", "hypertext transfer protocol"),
    "varredura": ("varredura", "scanning", "scan"),
    "ativa": ("ativa", "active"),
    "arquivos": ("arquivo", "arquivos", "file", "files"),
    "registros": ("registro", "registros", "record", "records"),
    "ransomware": ("ransomware",),
    "phishing": ("phishing",),
    "botnet": ("botnet", "botnets", "botnet network", "botnet infrastructure", "malware"),
    "botnets": ("botnet", "botnets", "botnet network", "botnet infrastructure", "malware"),
    "c2": ("c2", "command and control", "c2 server", "c2 infrastructure"),
    "iot": ("iot", "internet of things"),
    "dispositivos": ("dispositivo", "dispositivos", "device", "devices"),
    "vulnerabilidades": ("vulnerabilidade", "vulnerabilidades", "vulnerability", "vulnerabilities"),
    "mercado": ("mercado", "mercados", "market", "markets", "marketplace", "marketplaces", "darknet market", "dark web marketplace"),
    "mercados": ("mercado", "mercados", "market", "markets", "marketplace", "marketplaces", "darknet market", "dark web marketplace"),
    "credential": ("credential", "credentials", "credential stuffing", "credential reuse"),
    "stuffing": ("stuffing", "credential stuffing", "password stuffing"),
    "ransomware": ("ransomware", "ransomware attack", "ransom payment"),
    "credenciais": ("credenciais", "credential", "credentials", "stolen credentials", "leaked credentials", "compromised accounts"),
    "roubados": ("roubados", "roubadas", "stolen", "compromised", "exfiltrated", "leaked"),
    "roubadas": ("roubadas", "roubados", "stolen", "compromised", "exfiltrated", "leaked"),
    "vazados": ("vazados", "vazadas", "leaked", "breached", "exposed"),
    "vazadas": ("vazadas", "vazados", "leaked", "breached", "exposed"),
    "clandestinos": ("clandestino", "clandestinos", "underground", "illicit", "criminal"),
    "clandestino": ("clandestino", "clandestinos", "underground", "illicit", "criminal"),
    "forum": ("forum", "forums", "fórum", "fóruns", "underground forum", "cybercrime forum", "breach forum"),
    "foruns": ("forum", "forums", "underground forum", "cybercrime forum", "breach forum"),
    "dark": ("dark web", "darknet", "dark market", "dark web marketplace"),
    "infostealer": ("infostealer", "information stealer", "stealer logs", "malware logs"),
    "stealer": ("stealer", "infostealer", "stealer logs"),
    "marketplace": ("marketplace", "marketplaces", "darknet market", "dark web marketplace", "illegal marketplace"),
    "cryptocurrency": ("cryptocurrency", "cryptocurrencies", "crypto", "bitcoin", "blockchain"),
    "pagamentos": ("pagamento", "pagamentos", "payment", "payments", "ransom payment"),
    "opentelemetry": ("opentelemetry", "open telemetry", "observability", "distributed tracing"),
    "commonjs": ("commonjs", "common js", "common javascript", "require"),
    "esm": ("esm", "es modules", "ecmascript modules", "import"),
    "ilegal": ("ilegal", "ilegais", "illegal", "illicit", "criminal", "stolen"),
    "ilegais": ("ilegal", "ilegais", "illegal", "illicit", "criminal", "stolen"),
    "oculta": ("oculta", "oculto", "hidden", "underground", "covert"),
    "oculto": ("oculto", "oculta", "hidden", "underground", "covert"),
    "deep": ("deep", "deep web", "dark web", "darknet"),
    "escuros": ("escuro", "escuros", "dark web", "darknet", "dark market", "darknet market", "dark web marketplace"),
    "remocao": ("remocao", "remover", "takedown", "seizure", "disruption", "market takedown"),
    "remoção": ("remocao", "remover", "takedown", "seizure", "disruption", "market takedown"),
    "dns": ("dns", "domain name system"),
    "mysql": ("mysql",),
    "python": ("python",),
    "vulnerabilidade": ("vulnerabilidade", "vulnerabilidades", "vulnerability", "vulnerabilities"),
    "vulnerabilidades": ("vulnerabilidade", "vulnerabilidades", "vulnerability", "vulnerabilities"),
}


def _normalizar_texto_relevancia(valor: str) -> str:
    texto = unicodedata.normalize("NFKD", str(valor or ""))
    texto = texto.encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"\s+", " ", texto).strip()


def _contem_termo_exato(texto: str, termo: str) -> bool:
    """Evita falsos positivos por substrings como 'tor' dentro de 'monitorar'."""
    texto_normalizado = _normalizar_texto_relevancia(texto)
    termo_normalizado = _normalizar_texto_relevancia(termo)
    if not texto_normalizado or not termo_normalizado:
        return False
    return re.search(
        rf"(?<![a-z0-9]){re.escape(termo_normalizado)}(?![a-z0-9])",
        texto_normalizado,
    ) is not None


def _termos_especificos_relevancia(tema: str) -> list[str]:
    tokens = re.findall(r"[\wÀ-ÿ][\wÀ-ÿ.+#-]{1,}", str(tema or "").lower())
    return [
        token_normalizado
        for token in dict.fromkeys(tokens)
        if (len(token_normalizado := _normalizar_texto_relevancia(token)) >= 4 or token_normalizado in _SIGLAS_TECNICAS_BUSCA)
        and token_normalizado not in _STOPWORDS_RELEVANCIA
        and token_normalizado not in _TERMOS_GENERICOS_RELEVANCIA
    ]


def _minimo_conceitos_relevancia(tema: str) -> int:
    """Exige até dois conceitos; temas de um único conceito continuam pesquisáveis."""
    return min(2, len(_termos_especificos_relevancia(tema)))


def _pontuar_relevancia_tematica(tema: str, evidencia: dict) -> tuple[int, list[str]]:
    """Conta conceitos específicos do tema presentes no conteúdo realmente extraído."""
    texto_fonte = " ".join((
        str(evidencia.get("titulo_fonte") or evidencia.get("titulo") or ""),
        str(evidencia.get("resumo") or ""),
        str(evidencia.get("conteudo_fonte") or "")[:16000],
    ))
    texto_normalizado = _normalizar_texto_relevancia(texto_fonte)
    correspondencias = []

    for token_normalizado in _termos_especificos_relevancia(tema):
        variantes = _SINONIMOS_RELEVANCIA.get(token_normalizado, (token_normalizado,))
        encontrou = any(
            re.search(rf"\b{re.escape(_normalizar_texto_relevancia(variante))}\b", texto_normalizado)
            for variante in variantes
        )
        if encontrou:
            correspondencias.append(token_normalizado)

    return len(correspondencias), correspondencias


def _evidencia_tem_ancora_tematica(tema: str, evidencia: dict) -> bool:
    """Impede que termos genéricos façam uma fonte alheia parecer relevante."""
    texto_tema = _normalizar_texto_relevancia(tema)
    texto_fonte = _normalizar_texto_relevancia(" ".join((
        str(evidencia.get("titulo_fonte") or evidencia.get("titulo") or ""),
        str(evidencia.get("resumo") or ""),
        str(evidencia.get("conteudo_fonte") or "")[:16000],
    )))

    if any(
        _contem_termo_exato(texto_tema, termo)
        for termo in ("botnet", "botnets", "c2", "command and control")
    ):
        return (
            _contem_termo_exato(texto_fonte, "botnet")
            or _contem_termo_exato(texto_fonte, "botnets")
            or _contem_termo_exato(texto_fonte, "malware")
        ) and any(
            _contem_termo_exato(texto_fonte, termo)
            for termo in (
                "command and control", "c2 server", "c2 infrastructure",
                "botnet command and control", "botnet c2",
            )
        )

    if any(
        termo in texto_tema
        for termo in ("criptomoeda", "criptomoedas", "cryptocurrency", "crypto", "bitcoin", "blockchain")
    ):
        return any(
            termo in texto_fonte
            for termo in ("cryptocurrency", "crypto", "bitcoin", "blockchain")
        ) and any(
            termo in texto_fonte
            for termo in ("transaction", "transactions", "illicit", "trace",
                          "tracing", "money laundering", "blockchain analytics")
        )

    if "pact" in texto_tema and any(
        termo in texto_tema for termo in ("go", "golang", "api", "rest")
    ):
        return "pact" in texto_fonte and any(
            termo in texto_fonte
            for termo in (
                "contract testing", "consumer-driven", "provider verification",
                "golang", "go language", "pact provider",
            )
        )

    if "commonjs" in texto_tema and any(
        termo in texto_tema for termo in ("es modules", "esm", "node.js", "nodejs")
    ):
        return "commonjs" in texto_fonte and any(
            termo in texto_fonte
            for termo in ("es modules", "ecmascript modules", "node.js",
                          "nodejs", "package.json", "require", "import")
        )

    if "opentelemetry" in texto_tema:
        return "opentelemetry" in texto_fonte and any(
            termo in texto_fonte
            for termo in (
                "node.js", "nodejs", "grafana", "tempo", "loki",
                "tracing", "trace", "instrumentation", "observability",
            )
        )

    if "ransomware" in texto_tema and any(
        termo in texto_tema for termo in ("marketplace", "mercado", "osint", "dns", "domain")
    ):
        return "ransomware" in texto_fonte and any(
            termo in texto_fonte
            for termo in (
                "ransomware marketplace", "darknet market", "dark web market",
                "ransomware infrastructure", "ransomware group", "ransomware domain",
                "ransomware dns",
            )
        )

    if "ransomware" in texto_tema and any(
        termo in texto_tema for termo in ("criptomoeda", "criptomoedas", "bitcoin", "blockchain", "pagamentos")
    ):
        return "ransomware" in texto_fonte and any(
            termo in texto_fonte
            for termo in (
                "cryptocurrency", "cryptocurrencies", "bitcoin",
                "blockchain", "ransom payment", "ransomware payment",
            )
        )

    if "credential stuffing" in texto_tema or (
        "credential" in texto_tema and "stuffing" in texto_tema
    ):
        return any(
            termo in texto_fonte
            for termo in (
                "credential stuffing", "password stuffing",
                "credential reuse", "password reuse",
            )
        )

    if "phishing" in texto_tema and any(
        termo in texto_tema for termo in ("osint", "rastrear", "infraestrutura")
    ):
        tem_phishing = "phishing" in texto_fonte
        tem_ancora = any(
            termo in texto_fonte
            for termo in (
                "phishing infrastructure", "phishing domain",
                "phishing campaign", "open source intelligence",
                "osint", "domain tracking", "domain registration",
                "passive dns", "pdns", "dns data", "malicious infrastructure",
                "attacker infrastructure",
            )
        )
        return tem_phishing and tem_ancora

    if _tema_eh_darkweb(tema):
        ancoras_darkweb = (
            "darknet market", "darknet marketplace", "darknet forum",
            "dark web market", "dark web marketplace", "deep web market",
            "illegal marketplace", "illicit marketplace", "stolen data market",
            "stolen credential marketplace", "market for stolen credentials",
            "underground marketplace", "stolen credentials", "leaked credentials",
            "stolen data", "data leak marketplace", "breach forum",
            "underground forum", "cybercrime forum", "stealer logs",
            "infostealer", "credential dump", "market takedown",
            "marketplace seizure", "marketplace seized", "law enforcement operation",
            "operation dismantled", "forum takedown", "forum seized",
            "apreensao de mercado", "mercado clandestino", "credenciais roubadas",
            "dados roubados", "forum clandestino", "operacao de desmantelamento",
        )
        return any(_contem_termo_exato(texto_fonte, termo) for termo in ancoras_darkweb)

    return True


def _deduplicar_evidencias_republicadas(evidencias: list[dict]) -> list[dict]:
    """Remove cópias e republicações quase idênticas antes da análise de independência."""
    prioridade = {"alta": 0, "media": 1, "nao_verificada": 2, "baixa": 3}
    ordenadas = sorted(
        evidencias,
        key=lambda item: (
            prioridade.get(
                classificar_confiabilidade(
                    str(item.get("url_canonica_fonte") or item.get("url") or "")
                ).get("nivel", "nao_verificada"),
                4,
            ),
            -len(str(item.get("conteudo_fonte") or "")),
        ),
    )
    unicas: list[dict] = []
    for item in ordenadas:
        titulo = _normalizar_texto_relevancia(
            str(item.get("titulo_fonte") or item.get("titulo") or "")
        )
        corpo = _normalizar_texto_relevancia(
            str(item.get("conteudo_fonte") or "")[:4000]
        )
        duplicada = False
        for existente in unicas:
            titulo_existente = _normalizar_texto_relevancia(
                str(existente.get("titulo_fonte") or existente.get("titulo") or "")
            )
            corpo_existente = _normalizar_texto_relevancia(
                str(existente.get("conteudo_fonte") or "")[:4000]
            )
            titulo_similaridade = (
                SequenceMatcher(None, titulo[:2000], titulo_existente[:2000]).ratio()
                if len(titulo) >= 30 and len(titulo_existente) >= 30
                else 0.0
            )
            corpo_similaridade = (
                SequenceMatcher(None, corpo[:2000], corpo_existente[:2000]).ratio()
                if len(corpo) >= 500 and len(corpo_existente) >= 500
                else 0.0
            )
            if (
                (titulo and titulo == titulo_existente and corpo_similaridade >= 0.70)
                or corpo_similaridade >= 0.94
                or (titulo_similaridade >= 0.94 and corpo_similaridade >= 0.84)
            ):
                duplicada = True
                break
        if not duplicada:
            unicas.append(item)
    return unicas


def _filtrar_evidencias_relevantes(
    tema: str, evidencias: list[dict], minimo_conceitos: int | None = None
) -> list[dict]:
    """Descarta fontes sem correspondência temática específica e âncora verificável."""
    minimo = (
        _minimo_conceitos_relevancia(tema)
        if minimo_conceitos is None
        else max(1, int(minimo_conceitos))
    )
    if minimo == 0:
        return []
    relevantes = []
    for evidencia in evidencias:
        if not _evidencia_tem_ancora_tematica(tema, evidencia):
            continue
        pontuacao, conceitos = _pontuar_relevancia_tematica(tema, evidencia)
        if pontuacao < minimo:
            continue
        item = dict(evidencia)
        item["relevancia_tematica"] = {
            "pontuacao": pontuacao,
            "conceitos": conceitos,
        }
        relevantes.append(item)
    return relevantes


def _papel_fonte_por_url(url: str) -> str:
    """Não classifica automaticamente qualquer RSS como fonte independente."""
    nivel = classificar_confiabilidade(url).get("nivel", "nao_verificada")
    if nivel == "alta":
        return "primary"
    if nivel == "media":
        return "independent"
    return "unclassified"


def _selecionar_evidencias_diversas(evidencias: list[dict], max_fontes: int = 5) -> list[dict]:
    """Prioriza uma fonte primária e uma secundária de domínios distintos."""
    por_dominio = {}
    prioridade = {"alta": 0, "media": 1, "nao_verificada": 2, "baixa": 3}
    for evidencia in evidencias:
        url = str(evidencia.get("url_canonica_fonte") or evidencia.get("url") or "").strip()
        dominio = dominio_registravel(url)
        if not dominio:
            continue
        nivel = classificar_confiabilidade(url).get("nivel", "nao_verificada")
        atual = por_dominio.get(dominio)
        if atual is None or prioridade.get(nivel, 4) < prioridade.get(atual[2], 4):
            por_dominio[dominio] = (evidencia, dominio, nivel)
    avaliadas = list(por_dominio.values())

    primaria = next((item for item in avaliadas if item[2] == "alta"), None)
    secundaria = next(
        (item for item in avaliadas if item[2] == "media" and (not primaria or item[1] != primaria[1])),
        None,
    )
    selecionadas = []
    if primaria:
        selecionadas.append(primaria)
    if secundaria:
        selecionadas.append(secundaria)

    prioridade = {"alta": 0, "media": 1, "nao_verificada": 2, "baixa": 3}
    restantes = sorted(
        (item for item in avaliadas if item not in selecionadas),
        key=lambda item: prioridade.get(item[2], 4),
    )
    selecionadas.extend(restantes)
    return [item[0] for item in selecionadas[:max(1, int(max_fontes))]]


def _fontes_primarias_tematicas(tema: str) -> list[dict]:
    """Inclui referências técnicas oficiais quando o tema exige esse domínio."""
    texto = str(tema or "").lower()
    fontes = []
    vistos = set()

    def adicionar(url: str, titulo: str, fonte: str) -> None:
        if url not in vistos:
            vistos.add(url)
            fontes.append({
                "url": url,
                "titulo": titulo,
                "resumo": "Referência técnica primária selecionada por correspondência temática.",
                "fonte": fonte,
                "source_type": "official",
                "source_role": "primary",
            })

    termos_c2 = ("botnet", "botnets", "command and control", "c2")
    if any(_contem_termo_exato(texto, termo) for termo in termos_c2):
        adicionar(
            "https://attack.mitre.org/tactics/TA0011/",
            "MITRE ATT&CK — Command and Control",
            "MITRE ATT&CK",
        )
        adicionar(
            "https://attack.mitre.org/techniques/T1071/",
            "MITRE ATT&CK — Application Layer Protocol",
            "MITRE ATT&CK",
        )

    termos_s3 = ("s3", "amazon s3", "simple storage service")
    if any(_contem_termo_exato(texto, termo) for termo in termos_s3):
        adicionar(
            "https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html",
            "AWS — Amazon S3 User Guide",
            "Amazon Web Services",
        )
        adicionar(
            "https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html",
            "AWS — Amazon S3 Storage Classes",
            "Amazon Web Services",
        )
        adicionar(
            "https://aws.amazon.com/s3/pricing/",
            "AWS — Amazon S3 Pricing",
            "Amazon Web Services",
        )

    termos_slsa = ("sigstore", "slsa", "proveniencia de software", "software supply chain")
    if any(_contem_termo_exato(texto, termo) for termo in termos_slsa):
        adicionar(
            "https://docs.sigstore.dev/",
            "Sigstore — Official Documentation",
            "Sigstore / OpenSSF",
        )
        adicionar(
            "https://slsa.dev/spec/v1.2/about",
            "SLSA — Specification and Framework",
            "SLSA",
        )
        adicionar(
            "https://openssf.org/projects/sigstore/",
            "OpenSSF — Sigstore Project",
            "Open Source Security Foundation",
        )

    termos_osint = (
        "superfície de ataque", "superficie de ataque",
        "attack surface", "information gathering",
    )
    if any(_contem_termo_exato(texto, termo) for termo in termos_osint):
        adicionar(
            "https://owasp.github.io/www-project-web-security-testing-guide/latest/4-Web_Application_Security_Testing/01-Information_Gathering/04-Attack_Surface_Identification",
            "OWASP Web Security Testing Guide — Attack Surface Identification",
            "OWASP",
        )

    termos_zero_day = ("zero-day", "zero day", "zero_day", "zero-day vulnerability", "vulnerabilidade zero-day")
    if any(_contem_termo_exato(texto, termo) for termo in termos_zero_day):
        adicionar(
            "https://www.cisa.gov/known-exploited-vulnerabilities-catalog",
            "CISA — Known Exploited Vulnerabilities Catalog",
            "CISA",
        )
        adicionar(
            "https://nvd.nist.gov/vuln/search",
            "NIST — National Vulnerability Database",
            "NIST",
        )

    termos_mobile = ("celular", "celulares", "smartphone", "smartphones", "dispositivo móvel", "dispositivos móveis", "mobile device")
    if any(_contem_termo_exato(texto, termo) for termo in termos_mobile):
        adicionar(
            "https://source.android.com/docs/security/bulletin",
            "Android — Security Bulletins",
            "Android Security",
        )
        adicionar(
            "https://support.apple.com/en-us/100100",
            "Apple — Security Releases",
            "Apple Security",
        )

    termos_certificados = (
        "certificado", "certificados", "certificate", "certificates",
        "certificate transparency", "tls", "ssl", "x.509",
    )
    if any(_contem_termo_exato(texto, termo) for termo in termos_certificados):
        adicionar(
            "https://letsencrypt.org/docs/ct-logs/",
            "Let's Encrypt — Certificate Transparency Logs",
            "Let's Encrypt",
        )
        adicionar(
            "https://www.rfc-editor.org/rfc/rfc9162.html",
            "RFC 9162 — Certificate Transparency Version 2.0",
            "RFC Editor",
        )
        adicionar(
            "https://docs.censys.com/docs/platform-certificate-dataset",
            "Censys — Platform Certificate Dataset",
            "Censys Documentation",
        )
        adicionar(
            "https://chromium.googlesource.com/chromium/src/+/master/net/docs/certificate-transparency.md",
            "Chromium — Certificate Transparency",
            "Chromium Project",
        )
        adicionar(
            "https://developer.mozilla.org/en-US/docs/Web/Security/Defenses/Certificate_Transparency",
            "MDN — Certificate Transparency",
            "MDN Web Docs",
        )

    termos_oauth = (
        "oauth", "oauth 2.0", "oauth2", "pkce",
        "authorization code", "authorization code flow",
    )
    if any(_contem_termo_exato(texto, termo) for termo in termos_oauth):
        adicionar(
            "https://www.rfc-editor.org/rfc/rfc7636.html",
            "RFC 7636 — Proof Key for Code Exchange by OAuth Public Clients",
            "IETF",
        )
        adicionar(
            "https://www.rfc-editor.org/rfc/rfc9700.html",
            "RFC 9700 — Best Current Practice for OAuth 2.0 Security",
            "IETF",
        )
        adicionar(
            "https://www.rfc-editor.org/rfc/rfc10017.html",
            "RFC 10017 — OAuth 2.0 for Browser-Based Applications",
            "IETF",
        )
        adicionar(
            "https://cheatsheetseries.owasp.org/cheatsheets/OAuth2_Cheat_Sheet.html",
            "OWASP — OAuth 2.0 Cheat Sheet",
            "OWASP",
        )

    termos_python_tipagem = (
        "python", "tipagem estatica", "type hints", "mypy", "pyright",
    )
    if any(_contem_termo_exato(texto, termo) for termo in termos_python_tipagem):
        adicionar(
            "https://docs.python.org/3/library/typing.html",
            "Python Documentation — typing",
            "Python",
        )
        adicionar(
            "https://github.com/python/mypy",
            "mypy — static type checker",
            "Python",
        )
        adicionar(
            "https://github.com/microsoft/pyright",
            "Pyright — static type checker",
            "Microsoft",
        )

    termos_api_testes = (
        "api", "apis", "restful", "openapi", "contrato", "contratos",
        "testes de integracao", "integration tests",
    )
    if any(_contem_termo_exato(texto, termo) for termo in termos_api_testes):
        adicionar(
            "https://docs.pytest.org/en/stable/",
            "pytest Documentation",
            "pytest",
        )
        adicionar(
            "https://fastapi.tiangolo.com/tutorial/testing/",
            "FastAPI — Testing",
            "FastAPI",
        )
        adicionar(
            "https://spec.openapis.org/oas/latest.html",
            "OpenAPI Specification",
            "OpenAPI Initiative",
        )
        adicionar(
            "https://pact.io/",
            "Pact — Contract Testing",
            "Pact",
        )

    termos_iot = ("iot", "internet of things", "dispositivo iot", "dispositivos iot")
    if any(_contem_termo_exato(texto, termo) for termo in termos_iot):
        adicionar(
            "https://owasp.org/www-project-internet-of-things/",
            "OWASP — Internet of Things Project",
            "OWASP",
        )
        adicionar(
            "https://www.nist.gov/programs-projects/nist-cybersecurity-iot-program",
            "NIST — Cybersecurity for IoT",
            "NIST",
        )

    termos_anonimato = ("anonimato", "anonymity", "rede de anonimato", "tor")
    if any(_contem_termo_exato(texto, termo) for termo in termos_anonimato):
        adicionar(
            "https://support.torproject.org/",
            "Tor Project — Support Documentation",
            "Tor Project",
        )
        adicionar(
            "https://metrics.torproject.org/",
            "Tor Metrics — Network Data",
            "Tor Project",
        )

    termos_dns = ("dns", "metadados dns", "registros dns")
    if any(_contem_termo_exato(texto, termo) for termo in termos_dns):
        adicionar(
            "https://www.rfc-editor.org/rfc/rfc1035",
            "RFC 1035 — Domain Names and DNS Resource Records",
            "IETF",
        )
        adicionar(
            "https://developers.cloudflare.com/dns/",
            "Cloudflare — DNS Documentation",
            "Cloudflare",
        )
        adicionar(
            "https://attack.mitre.org/datacomponents/DC0096/",
            "MITRE ATT&CK — Passive DNS Data Component",
            "MITRE ATT&CK",
        )
        adicionar(
            "https://www.ren-isac.net/services/pDNS.html",
            "REN-ISAC — Passive DNS Service",
            "REN-ISAC",
        )
        adicionar(
            "https://www.spamhaus.com/resource-center/supporting-researchers-with-passive-dns/",
            "Spamhaus — Passive DNS and Phishing Domain Research",
            "Spamhaus",
        )
        adicionar(
            "https://unit42.paloaltonetworks.com/connecting-the-dots-in-cyber-threat-campaigns-part-2-passive-dns/",
            "Unit 42 — Connecting the Dots with Passive DNS",
            "Palo Alto Networks Unit 42",
        )
        adicionar(
            "https://blog.cloudflare.com/phishing-threat-indicators-in-zero-trust/",
            "Cloudflare — Phishing Threat Indicators",
            "Cloudflare",
        )

    termos_http = ("http", "cabeçalho", "cabecalho", "headers")
    if any(_contem_termo_exato(texto, termo) for termo in termos_http):
        adicionar(
            "https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers",
            "MDN — HTTP Headers Reference",
            "Mozilla",
        )

    return fontes


def _montar_consulta_secundaria(grupos: list[tuple[str, ...]], dominios: tuple[str, ...]) -> str:
    """Monta busca OR ampla, mas limitada a publicações secundárias reconhecidas."""
    termos = []
    for grupo in grupos[:5]:
        for variante in grupo:
            termo = str(variante or "").strip()
            if termo and termo not in termos:
                termos.append(termo)
    sites = [str(dominio).strip() for dominio in dominios if str(dominio).strip()]
    if not termos or not sites:
        return ""
    consulta_termos = " OR ".join(f'"{termo}"' for termo in termos[:12])
    consulta_sites = " OR ".join(f"site:{dominio}" for dominio in sites)
    return f"({consulta_termos}) ({consulta_sites})"


def _dominios_secundarios_por_tema(tema: str) -> tuple[str, ...]:
    """Escolhe veículos secundários compatíveis com o domínio técnico da pauta."""
    texto = _normalizar_texto_relevancia(tema)

    if _tema_eh_darkweb(tema):
        return (
            "bleepingcomputer.com", "therecord.media", "krebsonsecurity.com",
            "darkreading.com", "securityweek.com", "404media.co",
            "cyberscoop.com", "bellingcat.com", "osintcurio.us",
            "infosecurity-magazine.com", "scmagazine.com", "helpnetsecurity.com",
            "wired.com", "arstechnica.com", "occrp.org",
        )

    if any(termo in texto for termo in (
        "criptomoeda", "criptomoedas", "cryptocurrency", "crypto",
        "bitcoin", "blockchain", "transacoes ilicitas", "transacoes",
    )):
        return (
            "coindesk.com", "theblock.co", "decrypt.co", "reuters.com",
            "therecord.media", "bleepingcomputer.com", "securityweek.com",
            "arstechnica.com", "wired.com",
        )

    if any(termo in texto for termo in (
        "phishing", "ransomware", "malware", "credential", "osint",
        "cybersecurity", "ciberseguranca", "darknet", "dark web",
        "vulnerabilidade", "vulnerability", "ameaca", "threat",
        "dns", "passive dns", "registros dns", "domain", "dominio",
        "dominios", "suspeito", "suspicious",
    )):
        return (
            "bleepingcomputer.com", "therecord.media", "securityweek.com",
            "darkreading.com", "thehackernews.com", "krebsonsecurity.com",
            "helpnetsecurity.com", "infosecurity-magazine.com",
            "scmagazine.com", "csoonline.com", "arstechnica.com",
            "wired.com", "bellingcat.com", "osintcurio.us",
            "unit42.paloaltonetworks.com", "cloudflare.com", "spamhaus.com",
        )

    if any(termo in texto for termo in (
        "opentelemetry", "grafana", "tempo", "loki", "kubernetes",
        "docker", "terraform", "devops", "observability", "cloud",
    )):
        return (
            "thenewstack.io", "infoq.com", "betterstack.com", "last9.io",
            "grafana.com", "devops.com", "logrocket.com", "snyk.io",
            "theregister.com", "arstechnica.com",
        )

    if any(termo in texto for termo in (
        "pact", "golang", "commonjs", "node.js", "nodejs", "programacao",
        "programming", "api", "restful", "python", "javascript", "typescript",
        "software", "codigo", "code", "framework",
    )):
        return (
            "infoq.com", "thenewstack.io", "martinfowler.com",
            "betterstack.com", "logrocket.com", "snyk.io",
            "stackoverflow.blog", "dev.to", "freecodecamp.org",
            "sitepoint.com", "github.blog",
        )

    if any(termo in texto for termo in (
        "inteligencia artificial", "artificial intelligence", "machine learning",
        "llm", "generative ai", "agente", "agent",
    )):
        return (
            "techcrunch.com", "theverge.com", "arstechnica.com", "wired.com",
            "venturebeat.com", "thenewstack.io", "infoq.com",
            "the-decoder.com", "technologyreview.com",
        )

    return (
        "arstechnica.com", "wired.com", "techcrunch.com", "thenewstack.io",
        "infoq.com", "theverge.com", "theregister.com", "csoonline.com",
    )


_STOPWORDS_BUSCA_TEMA = frozenset({
    "como", "um", "uma", "para", "sobre", "qual", "quem", "com", "das", "dos",
    "que", "por", "entre", "usar", "usando", "fazer", "guia", "pratico",
    "prática", "estrategias", "estratégias", "executar", "planejar",
    "implementar", "entender", "melhor", "descobrir", "localização",
    "localizacao", "física", "fisica", "antes", "bloqueado", "bloqueada",
    "domínio", "dominio", "avançado", "avancado", "operação", "operacao", "oculto", "oculta", "vale", "milhões",
    "milhoes", "onde", "sem", "pode", "podem", "investigador",
    "investigadores", "pesquisador", "pesquisadores", "redes", "mapear", "mapa", "mapas", "digital", "identificar", "identificacao",
    "identificação", "perfilar", "infraestrutura",
    "ambientes", "ambiente", "nuvem", "pública", "publica", "usando",
    "segurança", "seguranca", "dados", "data", "baixo", "custo", "abertos", "aberto", "rede",
    "apenas", "ferramentas", "ferramenta", "de", "da", "do", "em", "no",
    "na", "nos", "nas", "e", "ou", "a", "o", "os", "as", "web",
})

_SIGLAS_TECNICAS_BUSCA = frozenset({
    "dns", "http", "https", "tls", "ssl", "api", "ssh", "tcp", "udp", "iot", "tor", "c2",
    "ip", "url", "osint", "sql", "iam", "s3", "ec2", "rds", "eks", "gke", "aks",
    "aws", "gcp", "ci", "cd", "go", "ai", "llm", "rag", "k8s", "mcp", "pki", "waf", "ct", "osv",
})

_SINONIMOS_BUSCA_TEMA = {
    "migração": "migration", "migracao": "migration",
    "monólito": "monolith", "monolito": "monolith",
    "microsserviços": "microservices", "microsservicos": "microservices",
    "arquitetura": "architecture", "segurança": "security",
    "cibersegurança": "cybersecurity", "ciberseguranca": "cybersecurity",
    "nuvem": "cloud", "aprendizado": "learning",
    "desenvolvimento": "development", "banco": "database",
    "dados": "data", "vulnerabilidade": "vulnerability",
    "vulnerabilidades": "vulnerabilities", "ameaças": "threats",
    "ameacas": "threats", "criptografia": "cryptography",
    "ferramentas": "tools", "redes": "networking",
    "zero-day": "zero day", "zero_day": "zero day",
    "falha": "vulnerability", "falhas": "vulnerabilities",
    "celular": "mobile", "celulares": "mobile devices",
    "smartphone": "mobile", "smartphones": "mobile devices",
    "osint": "open source intelligence",
    "rastrear": "track", "rastreamento": "tracking",
    "anônimo": "anonymous", "anonimo": "anonymous", "anonimato": "anonymity",
    "proxy": "proxy server", "proxies": "proxy servers",
    "identidade": "identity", "privacidade": "privacy",
    "metadados": "metadata", "metadado": "metadata",
    "mercados": "darknet markets", "mercado": "darknet marketplace", "escuros": "dark web", "escuro": "dark web",
    "credenciais": "stolen credentials", "roubados": "stolen data", "roubadas": "stolen credentials",
    "clandestinos": "underground forums", "clandestino": "underground forum",
    "fóruns": "underground forums", "foruns": "underground forums", "fórum": "underground forum", "forum": "underground forum",
    "vazados": "leaked data", "vazadas": "leaked credentials",
    "infostealer": "infostealer logs", "stealer": "stealer logs", "marketplace": "dark web marketplace",
    "remoção": "market takedown", "remocao": "market takedown", "apreensão": "marketplace seizure", "apreensao": "marketplace seizure",
    "iot": "internet of things", "dispositivos": "devices", "vulnerabilidades": "vulnerabilities",
    "servidores": "servers", "servidor": "server", "expostos": "exposed", "exposto": "exposed",
    "anonimato": "anonymity network", "explorados": "exploited", "tor": "Tor Project",
    "dns": "domain name system", "s3": "amazon s3", "aws": "amazon web services", "cabeçalhos": "headers",
    "cabecalhos": "headers", "http": "hypertext transfer protocol",
    "varredura": "scanning", "varreduras": "scans",
    "ativa": "active", "passiva": "passive",
    "cibercrime": "cybercrime",
}


_TERMOS_PRIORITARIOS_BUSCA = frozenset({
    "metadados", "metadado", "mercados", "mercado", "escuros", "escuro", "remoção", "remocao", "darknet", "darkweb", "marketplace", "takedown", "seizure", "credenciais", "roubados", "roubadas", "clandestinos", "clandestino", "infostealer", "stealer", "forum", "foruns", "vazados", "vazadas", "dns", "cabeçalhos", "cabecalhos", "http",
    "https", "tls", "ssl", "api", "ssh", "tcp", "udp", "iot", "tor",
    "osint", "sql", "iam", "s3", "aws", "ec2", "rds", "eks", "gke", "aks",
    "proxy", "proxies", "anonimato", "anônimo",
    "anonimo", "anonima", "anonimos", "cibercrime", "ransomware",
    "phishing", "vulnerabilidades", "vulnerabilidade", "expostos",
    "exposto", "exposta", "expostas", "varredura", "zero-day", "zero_day",
    "fingerprinting",
})


def _grupos_busca_por_tema(tema: str) -> tuple[list[tuple[str, ...]], list[tuple[str, ...]]]:
    """Prioriza termos técnicos específicos e descarta palavras genéricas da consulta."""
    tokens = [
        termo.strip(".+#-")
        for termo in re.findall(r"[\wÀ-ÿ][\wÀ-ÿ.+#-]{1,}", str(tema or "").lower())
    ]
    grupos = []
    for termo in tokens:
        if (
            len(termo) < 4
            and termo not in _SIGLAS_TECNICAS_BUSCA
        ) or termo in _STOPWORDS_BUSCA_TEMA:
            continue
        equivalente = _SINONIMOS_BUSCA_TEMA.get(termo)
        variantes = [termo]
        if equivalente and equivalente not in variantes:
            variantes.append(equivalente)
        grupo = tuple(variantes)
        if grupo not in grupos:
            grupos.append(grupo)

    prioritarios = [grupo for grupo in grupos if grupo[0] in _TERMOS_PRIORITARIOS_BUSCA]
    secundarios = [grupo for grupo in grupos if grupo not in prioritarios]
    return prioritarios, secundarios


def _tema_eh_darkweb(tema: str) -> bool:
    """Reconhece pautas sobre mercados clandestinos, dados roubados e operações."""
    texto = _normalizar_texto_relevancia(tema)
    marcadores = (
        "dark web", "darknet", "deep web", "dark market",
        "mercado clandestino", "mercados clandestinos",
        "mercado negro", "mercados negros",
        "mercado ilegal", "mercados ilegais",
        "mercado de dados", "mercados de dados",
        "mercado de credenciais", "mercados de credenciais",
        "dados roubados", "credenciais roubadas",
        "forum clandestino", "foruns clandestinos",
        "forum underground", "underground forum",
        "stolen credentials", "stolen data marketplace",
        "illegal data marketplace", "data leak marketplace",
        "breach forum", "stealer logs", "infostealer",
        "cybercrime forum", "dark web marketplace",
        "market takedown", "marketplace seizure",
    )
    return any(_contem_termo_exato(texto, termo) for termo in marcadores)


def _consultas_especializadas_darkweb(tema: str) -> dict[str, str]:
    """Consultas PT/EN separadas para imprensa especializada e órgãos oficiais."""
    if not _tema_eh_darkweb(tema):
        return {}

    dominios_imprensa = (
        "site:bleepingcomputer.com OR site:therecord.media "
        "OR site:krebsonsecurity.com OR site:darkreading.com "
        "OR site:securityweek.com OR site:404media.co "
        "OR site:cyberscoop.com OR site:bellingcat.com "
        "OR site:infosecurity-magazine.com OR site:scmagazine.com"
    )
    dominios_oficiais = (
        "site:europol.europa.eu OR site:fbi.gov "
        "OR site:justice.gov OR site:interpol.int"
    )
    return {
        "secundaria_pt": (
            '("mercado clandestino" OR "mercado ilegal" OR "dados roubados" '
            'OR "credenciais roubadas" OR "fórum clandestino" '
            'OR "fórum de cibercrime" OR "logs de infostealer" '
            'OR "marketplace da dark web" OR "operação de desmantelamento") '
            f"({dominios_imprensa})"
        ),
        "secundaria_en": (
            '("darknet market" OR "dark web marketplace" '
            'OR "underground cybercrime forum" OR "stolen credentials" '
            'OR "stolen data marketplace" OR "stealer logs" '
            'OR "infostealer logs" OR "breach forum" '
            'OR "market takedown" OR "marketplace seizure") '
            f"({dominios_imprensa})"
        ),
        "oficial_pt": (
            '("mercado clandestino" OR "credenciais roubadas" '
            'OR "marketplace darknet" OR "operação de desmantelamento" '
            'OR "apreensão de mercado ilegal") '
            f"({dominios_oficiais})"
        ),
        "oficial_en": (
            '("darknet market" OR "stolen credentials" '
            'OR "marketplace seizure" OR "market takedown" '
            'OR "law enforcement operation") '
            f"({dominios_oficiais})"
        ),
    }


def _consulta_oficial_darknet(tema: str) -> str:
    """Mantém compatibilidade com chamadores antigos e prioriza busca oficial PT."""
    consultas = _consultas_especializadas_darkweb(tema)
    return consultas.get("oficial_pt", "")


def _normalizar_contexto_pesquisa(contexto: str) -> str:
    """Remove URLs e identificadores owner/repo do contexto auxiliar."""
    texto = str(contexto or "")
    texto = re.sub(r"https?://\S+", " ", texto)
    texto = re.sub(r"(?<![\w.-])[\w.-]+/[\w.-]+(?![\w.-])", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()[:1200]


def _montar_consulta_contextual(tema: str, contexto_pesquisa: str) -> str:
    """Cria busca auxiliar com metadados; a relevância continua sendo aferida pelo tema."""
    tema_limpo = str(tema or "").strip().replace('"', " ")[:120]
    contexto_limpo = _normalizar_contexto_pesquisa(contexto_pesquisa)
    termos = _termos_busca_artigo(contexto_limpo)
    termos = [termo for termo in termos if "/" not in termo][:4]
    if not tema_limpo or not termos:
        return ""
    contexto_or = " OR ".join(f'"{termo}"' for termo in termos)
    return f'("{tema_limpo}") OR ({contexto_or})'


def _fontes_secundarias_diretas_por_tema(tema: str) -> list[dict]:
    """Adiciona fontes independentes conhecidas para pautas evergreen específicas."""
    texto = _normalizar_texto_relevancia(tema)
    fontes = []
    if _contem_termo_exato(texto, "slsa") or _contem_termo_exato(texto, "sigstore"):
        fontes.extend([
            {
                "url": "https://www.sonatype.com/blog/how-can-slsa-help-secure-your-software-supply-chain",
                "titulo": "How SLSA Enhances Software Supply Chain Security — Sonatype",
                "resumo": "Análise independente do framework SLSA e de segurança da cadeia de suprimentos de software.",
                "fonte": "Sonatype",
                "source_type": "curated_secondary",
                "source_role": "secondary",
            },
            {
                "url": "https://www.sonarsource.com/resources/library/slsa/",
                "titulo": "Supply Chain Levels for Software Artifacts — Sonar",
                "resumo": "Visão independente sobre níveis SLSA e segurança de artefatos de software.",
                "fonte": "Sonar",
                "source_type": "curated_secondary",
                "source_role": "secondary",
            },
        ])

    if _contem_termo_exato(texto, "s3") or "amazon s3" in texto:
        fontes.extend([
            {
                "url": "https://www.cloudzero.com/blog/s3-cost-optimization/",
                "titulo": "Amazon S3 Cost Optimization — CloudZero",
                "resumo": "Análise independente de custos, classes de armazenamento e otimização de S3.",
                "fonte": "CloudZero",
                "source_type": "curated_secondary",
                "source_role": "secondary",
            },
            {
                "url": "https://www.finops.org/wg/aws-s3-cost-optimization/",
                "titulo": "AWS S3 Cost Optimization — FinOps Foundation",
                "resumo": "Playbook independente para avaliar uso, classes e custos de Amazon S3.",
                "fonte": "FinOps Foundation",
                "source_type": "curated_secondary",
                "source_role": "secondary",
            },
        ])
    if (
        _contem_termo_exato(texto, "oauth")
        or _contem_termo_exato(texto, "pkce")
        or _contem_termo_exato(texto, "authorization code")
    ):
        fontes.extend([
            {
                "url": "https://curity.io/resources/learn/oauth-pkce/",
                "titulo": "Proof Key for Code Exchange Overview — Curity",
                "resumo": "Guia técnico de PKCE, code verifier, code challenge e fluxo Authorization Code.",
                "fonte": "Curity",
                "source_type": "curated_secondary",
                "source_role": "secondary",
            },
            {
                "url": "https://fusionauth.io/docs/authentication/oauth/authorization-code",
                "titulo": "OAuth Authorization Code Grant — FusionAuth",
                "resumo": "Documentação técnica de Authorization Code, PKCE, code_verifier e troca de tokens.",
                "fonte": "FusionAuth",
                "source_type": "curated_secondary",
                "source_role": "secondary",
            },
        ])

    if any(
        _contem_termo_exato(texto, termo)
        for termo in ("python", "tipagem estatica", "type hints", "mypy", "pyright")
    ):
        fontes.extend([
            {
                "url": "https://realpython.com/python-type-checking/",
                "titulo": "Python Type Checking — Real Python",
                "resumo": "Guia técnico sobre type hints, mypy, gradual typing e verificação estática em Python.",
                "fonte": "Real Python",
                "source_type": "curated_secondary",
                "source_role": "secondary",
            },
            {
                "url": "https://testdriven.io/blog/python-type-checking/",
                "titulo": "Python Type Checking — TestDriven.io",
                "resumo": "Guia de implementação de type hints e checagem estática com ferramentas do ecossistema Python.",
                "fonte": "TestDriven.io",
                "source_type": "curated_secondary",
                "source_role": "secondary",
            },
        ])

    if any(
        _contem_termo_exato(texto, termo)
        for termo in ("api", "apis", "restful", "openapi", "contrato", "contratos", "testes de integracao")
    ):
        fontes.extend([
            {
                "url": "https://martinfowler.com/articles/microservice-testing/testing-contract-introduction.html",
                "titulo": "Contract Testing — Martin Fowler",
                "resumo": "Explica testes de contrato de integração entre consumidores e provedores de APIs e serviços.",
                "fonte": "Martin Fowler",
                "source_type": "curated_secondary",
                "source_role": "secondary",
            },
            {
                "url": "https://www.infoq.com/articles/contract-driven-development/",
                "titulo": "Microservices Integration Done Right Using Contract-Driven Development — InfoQ",
                "resumo": "Analisa contratos de API como especificações executáveis e práticas de contract-driven development.",
                "fonte": "InfoQ",
                "source_type": "curated_secondary",
                "source_role": "secondary",
            },
            {
                "url": "https://betterstack.com/community/guides/testing/pytest-guide/",
                "titulo": "A Beginner's Guide to Unit Testing with Pytest — Better Stack",
                "resumo": "Guia técnico de testes automatizados com pytest, fixtures e validação de comportamento.",
                "fonte": "Better Stack",
                "source_type": "curated_secondary",
                "source_role": "secondary",
            },
        ])

    return fontes



class _ParserTextoRSS(HTMLParser):
    """Extrai texto de conteúdo integral RSS sem executar ou preservar scripts."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.partes = []
        self._ignorar = 0

    def handle_starttag(self, tag, attrs):
        if tag.lower() in {"script", "style", "noscript", "svg"}:
            self._ignorar += 1

    def handle_endtag(self, tag):
        if tag.lower() in {"script", "style", "noscript", "svg"} and self._ignorar:
            self._ignorar -= 1

    def handle_data(self, data):
        if not self._ignorar and data and data.strip():
            self.partes.append(data.strip())


def _extrair_conteudo_integral_rss(entrada: Any, limite: int = 12000) -> str:
    """Usa somente content:encoded/content integral; nunca transforma summary em evidência."""
    blocos = getattr(entrada, "content", None) or []
    if not isinstance(blocos, (list, tuple)):
        return ""
    melhor = ""
    for bloco in blocos:
        valor = bloco.get("value", "") if isinstance(bloco, dict) else getattr(bloco, "value", "")
        if not isinstance(valor, str) or len(valor.strip()) < 300:
            continue
        parser = _ParserTextoRSS()
        try:
            parser.feed(valor)
            parser.close()
        except Exception:
            continue
        texto = re.sub(r"\s+", " ", " ".join(parser.partes)).strip()
        if len(texto) > len(melhor):
            melhor = texto
    return melhor[:max(300, int(limite))] if len(melhor) >= 300 else ""


def _consultas_recuperacao_por_tema(
    tema: str,
    grupos_prioritarios: list[list[str]],
    grupos_secundarios: list[list[str]],
    dominios_secundarios: list[str],
) -> list[tuple[str, str]]:
    """Cria uma segunda pesquisa PT/EN para qualquer tema sem afrouxar a validação."""
    if _tema_eh_darkweb(tema):
        return [
            (
                '("mercado clandestino" OR "credenciais vazadas" '
                'OR "dados roubados" OR "fórum de vazamentos" '
                'OR "apreensão darknet" OR "operação dark web") '
                '(site:bleepingcomputer.com OR site:therecord.media '
                'OR site:404media.co OR site:cyberscoop.com '
                'OR site:bellingcat.com OR site:occrp.org '
                'OR site:europol.europa.eu OR site:fbi.gov)',
                "&hl=pt-BR&gl=BR&ceid=BR:pt-419",
            ),
            (
                '("cybercrime marketplace" OR "darknet forum" '
                'OR "credential leak forum" OR "stolen database marketplace" '
                'OR "infostealer logs" OR "dark web takedown" '
                'OR "marketplace seizure") '
                '(site:bleepingcomputer.com OR site:therecord.media '
                'OR site:404media.co OR site:cyberscoop.com '
                'OR site:krebsonsecurity.com OR site:bellingcat.com '
                'OR site:occrp.org OR site:europol.europa.eu '
                'OR site:fbi.gov OR site:justice.gov OR site:interpol.int)',
                "&hl=en-US&gl=US&ceid=US:en",
            ),
        ]

    variantes = []
    for grupo in (grupos_prioritarios + grupos_secundarios):
        for variante in grupo:
            termo = str(variante or "").strip()
            if termo and termo.casefold() not in {v.casefold() for v in variantes}:
                variantes.append(termo)
    if not variantes:
        variantes = _termos_busca_artigo(tema)
    termos = variantes[:10]
    if not termos:
        return []

    consulta_base = " OR ".join(f'"{termo}"' for termo in termos)
    dominios_validos = [
        str(dominio).strip().lower()
        for dominio in dominios_secundarios[:8]
        if re.fullmatch(r"[a-z0-9.-]+", str(dominio or "").strip().lower())
    ]
    filtro_dominios = (
        " (" + " OR ".join(f"site:{dominio}" for dominio in dominios_validos) + ")"
        if dominios_validos else ""
    )
    consulta = f"({consulta_base}){filtro_dominios}"
    return [
        (consulta, "&hl=pt-BR&gl=BR&ceid=BR:pt-419"),
        (consulta, "&hl=en-US&gl=US&ceid=US:en"),
    ]

def _descobrir_e_extrair_fontes(
    tema: str,
    max_fontes: int = 5,
    contexto_pesquisa: str = "",
) -> tuple[list[dict], list[str]]:
    """Coleta candidatos em lote, extrai páginas e seleciona fontes diversas."""
    try:
        import feedparser
    except ImportError:
        return [], ["servico_descoberta_indisponivel"]

    termos = _termos_busca_artigo(tema)
    candidatos = _fontes_primarias_tematicas(tema)
    fontes_primarias_tematicas = len(candidatos)
    # Fontes independentes diretas evitam depender de Google News para pautas evergreen.
    candidatos.extend(_fontes_secundarias_diretas_por_tema(tema))
    erros = []

    from urllib.parse import quote_plus
    grupos_prioritarios, grupos_secundarios = _grupos_busca_por_tema(tema)
    grupos_consulta = (grupos_prioritarios + grupos_secundarios)[:4]
    consulta_google = " ".join(
        "(" + " OR ".join(f'"{variante}"' for variante in grupo) + ")"
        if len(grupo) > 1 else f'"{grupo[0]}"'
        for grupo in grupos_consulta
    )

    consultas_google = []
    if consulta_google:
        consultas_google.append(consulta_google)

    # Fallback de recall: quando a consulta AND exata não retorna nada,
    # tenta uma consulta OR com até três conceitos específicos do tema.
    grupos_fallback = (grupos_prioritarios + grupos_secundarios)[:3]
    if grupos_fallback:
        consulta_fallback = " OR ".join(
            "(" + " OR ".join(f'"{variante}"' for variante in grupo) + ")"
            for grupo in grupos_fallback
        )
    else:
        termos_fallback = _termos_busca_artigo(tema)[:3]
        consulta_fallback = " OR ".join(f'"{termo}"' for termo in termos_fallback)
        if not consulta_fallback:
            consulta_fallback = f'"{tema.strip()[:120]}"'
    if consulta_fallback and consulta_fallback not in consultas_google:
        consultas_google.append(consulta_fallback)

    texto_tema_normalizado = _normalizar_texto_relevancia(tema)
    if any(
        _contem_termo_exato(texto_tema_normalizado, termo)
        for termo in ("botnet", "botnets", "c2", "command and control")
    ):
        consulta_c2_secundaria = (
            '("botnet command and control" OR "botnet C2 servers" '
            'OR "botnet C2 infrastructure") '
            '(site:bleepingcomputer.com OR site:therecord.media '
            'OR site:securityweek.com OR site:darkreading.com '
            'OR site:thehackernews.com OR site:arstechnica.com)'
        )
        consulta_c2_primaria = (
            '("command and control" botnet OR "C2 infrastructure" malware) '
            '(site:attack.mitre.org OR site:cisa.gov OR site:fbi.gov '
            'OR site:europol.europa.eu OR site:cloudflare.com)'
        )
        if consulta_c2_secundaria not in consultas_google:
            consultas_google.insert(0, consulta_c2_secundaria)
        if consulta_c2_primaria not in consultas_google:
            consultas_google.append(consulta_c2_primaria)

    if any(
        termo in texto_tema_normalizado
        for termo in ("criptomoeda", "criptomoedas", "cryptocurrency", "crypto", "bitcoin", "blockchain")
    ):
        consulta_crypto_secundaria = (
            '("cryptocurrency tracing" OR "crypto transactions" '
            'OR "illicit crypto transactions" OR "blockchain analytics") '
            '(site:coindesk.com OR site:theblock.co OR site:decrypt.co '
            'OR site:reuters.com OR site:therecord.media '
            'OR site:bleepingcomputer.com OR site:securityweek.com)'
        )
        consulta_crypto_primaria = (
            '("cryptocurrency tracing" OR "illicit crypto transactions" '
            'OR "blockchain analytics" OR "crypto crime investigation") '
            '(site:chainalysis.com OR site:elliptic.co OR site:trmlabs.com '
            'OR site:justice.gov OR site:fbi.gov OR site:europol.europa.eu)'
        )
        if consulta_crypto_secundaria not in consultas_google:
            consultas_google.insert(0, consulta_crypto_secundaria)
        if consulta_crypto_primaria not in consultas_google:
            consultas_google.append(consulta_crypto_primaria)

    if _contem_termo_exato(texto_tema_normalizado, "s3") or "amazon s3" in texto_tema_normalizado:
        consulta_s3_secundaria = (
            '("Amazon S3" OR "S3 storage") ("cost optimization" OR "storage costs" '
            'OR "lifecycle" OR "intelligent-tiering") '
            '(site:cloudzero.com OR site:finops.org OR site:cast.ai '
            'OR site:cloudability.com OR site:nops.io OR site:cloudforecast.io)'
        )
        consulta_s3_primaria = (
            '("Amazon S3" OR "S3") ("storage classes" OR "lifecycle" '
            'OR "pricing" OR "intelligent-tiering") '
            '(site:docs.aws.amazon.com OR site:aws.amazon.com/s3/pricing)'
        )
        if consulta_s3_secundaria not in consultas_google:
            consultas_google.insert(0, consulta_s3_secundaria)
        if consulta_s3_primaria not in consultas_google:
            consultas_google.append(consulta_s3_primaria)

    if "pact" in texto_tema_normalizado and any(
        termo in texto_tema_normalizado for termo in ("go", "golang", "api", "rest")
    ):
        consulta_pact_secundaria = (
            '"Pact" "contract testing" "Go" '
            '(site:infoq.com OR site:thenewstack.io OR site:martinfowler.com '
            'OR site:betterstack.com OR site:dev.to OR site:logrocket.com)'
        )
        consulta_pact_primaria = (
            '"Pact" "contract testing" "Go" '
            '(site:docs.pact.io OR site:github.com/pact-foundation '
            'OR site:pkg.go.dev OR site:go.dev)'
        )
        if consulta_pact_secundaria not in consultas_google:
            consultas_google.insert(0, consulta_pact_secundaria)
        if consulta_pact_primaria not in consultas_google:
            consultas_google.append(consulta_pact_primaria)

    if "commonjs" in texto_tema_normalizado and any(
        termo in texto_tema_normalizado for termo in ("es modules", "esm", "node.js", "nodejs")
    ):
        consulta_commonjs_secundaria = (
            '"Node.js" "CommonJS" "ES modules" '
            '(site:thenewstack.io OR site:infoq.com OR site:betterstack.com '
            'OR site:logrocket.com OR site:snyk.io OR site:stackoverflow.blog)'
        )
        consulta_commonjs_primaria = (
            '"Node.js" "CommonJS" "ES modules" '
            '(site:nodejs.org OR site:developer.mozilla.org '
            'OR site:github.com/nodejs)'
        )
        if consulta_commonjs_secundaria not in consultas_google:
            consultas_google.insert(0, consulta_commonjs_secundaria)
        if consulta_commonjs_primaria not in consultas_google:
            consultas_google.append(consulta_commonjs_primaria)

    if "opentelemetry" in texto_tema_normalizado:
        consulta_otel_secundaria = (
            '"OpenTelemetry" "Node.js" '
            '(site:thenewstack.io OR site:infoq.com OR site:betterstack.com '
            'OR site:logrocket.com OR site:last9.io)'
        )
        consulta_otel_primaria = (
            '"OpenTelemetry" "Node.js" '
            '(site:opentelemetry.io OR site:grafana.com '
            'OR site:nodejs.org OR site:github.com/open-telemetry)'
        )
        if consulta_otel_secundaria not in consultas_google:
            consultas_google.insert(0, consulta_otel_secundaria)
        if consulta_otel_primaria not in consultas_google:
            consultas_google.append(consulta_otel_primaria)

    if any(
        _contem_termo_exato(texto_tema_normalizado, termo)
        for termo in ("oauth", "pkce", "authorization code")
    ):
        consulta_oauth_secundaria = (
            '("OAuth 2.0" OR PKCE) ("authorization code" OR code_verifier) '
            '(site:curity.io OR site:fusionauth.io)'
        )
        consulta_oauth_primaria = (
            '("OAuth 2.0" OR PKCE) ("RFC 9700" OR "RFC 7636" OR "browser-based applications") '
            '(site:rfc-editor.org OR site:owasp.org)'
        )
        if consulta_oauth_secundaria not in consultas_google:
            consultas_google.insert(0, consulta_oauth_secundaria)
        if consulta_oauth_primaria not in consultas_google:
            consultas_google.append(consulta_oauth_primaria)

    if any(
        _contem_termo_exato(texto_tema_normalizado, termo)
        for termo in ("python", "tipagem estatica", "type hints", "mypy", "pyright")
    ):
        consulta_tipagem = (
            '("Python" OR "type hints" OR mypy OR Pyright) '
            '(site:realpython.com OR site:testdriven.io)'
        )
        if consulta_tipagem not in consultas_google:
            consultas_google.insert(0, consulta_tipagem)

    if any(
        _contem_termo_exato(texto_tema_normalizado, termo)
        for termo in ("api", "apis", "restful", "openapi", "contrato", "contratos", "testes de integracao")
    ):
        consulta_contratos_api = (
            '("API testing" OR "contract testing" OR OpenAPI OR REST) '
            '(site:martinfowler.com OR site:infoq.com OR site:betterstack.com)'
        )
        if consulta_contratos_api not in consultas_google:
            consultas_google.append(consulta_contratos_api)

    if "ransomware" in texto_tema_normalizado and any(
        termo in texto_tema_normalizado
        for termo in ("marketplace", "mercado", "osint", "dns", "domain")
    ):
        consulta_ransomware_marketplace_secundaria = (
            '("ransomware marketplace" OR "ransomware infrastructure" '
            'OR "darknet ransomware" OR "ransomware domain") '
            '(site:bleepingcomputer.com OR site:therecord.media '
            'OR site:securityweek.com OR site:darkreading.com '
            'OR site:malwarebytes.com OR site:arstechnica.com)'
        )
        consulta_ransomware_marketplace_primaria = (
            '("ransomware infrastructure" OR "ransomware domain" '
            'OR "ransomware marketplace" OR "darknet market") '
            '(site:cisa.gov OR site:fbi.gov OR site:europol.europa.eu '
            'OR site:justice.gov OR site:cloudflare.com '
            'OR site:unit42.paloaltonetworks.com)'
        )
        if consulta_ransomware_marketplace_secundaria not in consultas_google:
            consultas_google.insert(0, consulta_ransomware_marketplace_secundaria)
        if consulta_ransomware_marketplace_primaria not in consultas_google:
            consultas_google.append(consulta_ransomware_marketplace_primaria)

    if "ransomware" in texto_tema_normalizado and any(
        termo in texto_tema_normalizado
        for termo in ("criptomoeda", "criptomoedas", "bitcoin", "blockchain", "pagamentos")
    ):
        consulta_ransomware_secundaria = (
            '("ransomware cryptocurrency payments" OR "ransomware bitcoin payments" '
            'OR "ransomware blockchain payments") '
            '(site:bleepingcomputer.com OR site:therecord.media '
            'OR site:securityweek.com OR site:darkreading.com '
            'OR site:arstechnica.com OR site:coindesk.com)'
        )
        consulta_ransomware_primaria = (
            '("ransomware cryptocurrency" OR "ransomware bitcoin" '
            'OR "ransom payment tracing") '
            '(site:chainalysis.com OR site:elliptic.co OR site:justice.gov '
            'OR site:fbi.gov OR site:europol.europa.eu OR site:cisa.gov)'
        )
        if consulta_ransomware_secundaria not in consultas_google:
            consultas_google.insert(0, consulta_ransomware_secundaria)
        if consulta_ransomware_primaria not in consultas_google:
            consultas_google.append(consulta_ransomware_primaria)

    if "phishing" in texto_tema_normalizado and any(
        termo in texto_tema_normalizado for termo in ("osint", "rastrear", "infraestrutura")
    ):
        consulta_phishing_secundaria = (
            '("phishing domains" OR "phishing infrastructure" OR "passive DNS phishing") '
            '(site:bleepingcomputer.com OR site:therecord.media '
            'OR site:securityweek.com OR site:darkreading.com '
            'OR site:helpnetsecurity.com OR site:arstechnica.com)'
        )
        consulta_phishing_primaria = (
            '("passive DNS" phishing OR "phishing infrastructure") '
            '(site:spamhaus.com OR site:unit42.paloaltonetworks.com '
            'OR site:ren-isac.net OR site:mitre.org OR site:cloudflare.com)'
        )
        if consulta_phishing_secundaria not in consultas_google:
            consultas_google.insert(0, consulta_phishing_secundaria)
        if consulta_phishing_primaria not in consultas_google:
            consultas_google.append(consulta_phishing_primaria)

    if "credential stuffing" in texto_tema_normalizado or (
        "credential" in texto_tema_normalizado and "stuffing" in texto_tema_normalizado
    ):
        consulta_credential_stuffing_secundaria = (
            '"credential stuffing" '
            '(site:bleepingcomputer.com OR site:therecord.media '
            'OR site:securityweek.com OR site:darkreading.com '
            'OR site:helpnetsecurity.com OR site:arstechnica.com)'
        )
        consulta_credential_stuffing_primaria = (
            '"credential stuffing" '
            '(site:owasp.org OR site:cisa.gov OR site:cloudflare.com '
            'OR site:microsoft.com OR site:auth0.com)'
        )
        if consulta_credential_stuffing_secundaria not in consultas_google:
            consultas_google.insert(0, consulta_credential_stuffing_secundaria)
        if consulta_credential_stuffing_primaria not in consultas_google:
            consultas_google.append(consulta_credential_stuffing_primaria)

    if any(
        termo in texto_tema_normalizado
        for termo in (
            "mercado de dados", "mercados de dados", "mercado de credenciais",
            "mercados de credenciais", "dados roubados", "credenciais roubadas",
            "mercado ilegal", "mercados ilegais", "deep web",
        )
    ):
        consulta_secundaria_dados = (
            '("illegal data marketplace" OR "stolen data marketplace" '
            'OR "data leak marketplace" OR "stolen credentials market" '
            'OR "darknet market" OR "deep web marketplace") '
            '(site:bleepingcomputer.com OR site:therecord.media '
            'OR site:securityweek.com OR site:darkreading.com '
            'OR site:krebsonsecurity.com OR site:arstechnica.com)'
        )
        if consulta_secundaria_dados not in consultas_google:
            consultas_google.insert(0, consulta_secundaria_dados)

    consulta_oficial_darknet = _consulta_oficial_darknet(tema)
    if consulta_oficial_darknet and consulta_oficial_darknet not in consultas_google:
        consultas_google.append(consulta_oficial_darknet)

    # Recuperação complementar: busca fontes secundárias reconhecidas fora
    # do conjunto de resultados genéricos do Google News. A classificação
    # continua determinística e a corroboração permanece obrigatória.
    grupos_consulta_secundaria = (grupos_prioritarios + grupos_secundarios)[:5]
    dominios_secundarios_alvo = _dominios_secundarios_por_tema(tema)
    consulta_secundaria = _montar_consulta_secundaria(
        grupos_consulta_secundaria,
        dominios_secundarios_alvo,
    )
    if consulta_secundaria and consulta_secundaria not in consultas_google:
        # Prioriza a recuperação de fontes secundárias antes dos resultados genéricos.
        consultas_google.insert(0, consulta_secundaria)

    # Metadados dos projetos ampliam a descoberta em uma consulta separada.
    # Eles não alteram o tema nem os conceitos usados no filtro de relevância.
    consulta_contextual = _montar_consulta_contextual(tema, contexto_pesquisa)
    if consulta_contextual and consulta_contextual not in consultas_google:
        consultas_google.append(consulta_contextual)

    consultas_especializadas = _consultas_especializadas_darkweb(tema)
    consultas_ingles = {
        consultas_especializadas.get("secundaria_en", ""),
        consultas_especializadas.get("oficial_en", ""),
    }
    consultas_prioritarias = [
        consultas_especializadas.get("secundaria_pt", ""),
        consultas_especializadas.get("secundaria_en", ""),
        consultas_especializadas.get("oficial_pt", ""),
        consultas_especializadas.get("oficial_en", ""),
    ]
    consultas_google = [
        consulta for consulta in consultas_google
        if consulta not in set(consultas_prioritarias)
    ]
    for consulta_prioritaria in reversed(consultas_prioritarias):
        if consulta_prioritaria:
            consultas_google.insert(0, consulta_prioritaria)

    print(
        "[Investigação] "
        f"tema={tema[:180]!r}; consultas_google={len(consultas_google)}; "
        f"consultas_darkweb={len([q for q in consultas_prioritarias if q])}; "
        f"fontes_primarias_tematicas={fontes_primarias_tematicas}; "
        f"consulta_principal={consulta_google[:180]!r}; "
        f"consulta_secundaria={consulta_secundaria[:220]!r}; "
        f"consulta_contextual={consulta_contextual[:180]!r}; "
        f"consulta_oficial={consulta_oficial_darknet[:180]!r}"
    )

    # Consulta precisa e fallback são coletados em conjunto para ampliar a
    # cobertura de domínios sem substituir relevância nem os quality gates.
    for indice_consulta, consulta in enumerate(consultas_google):
        if consulta in consultas_ingles:
            parametros_idioma = "&hl=en-US&gl=US&ceid=US:en"
        else:
            parametros_idioma = "&hl=pt-BR&gl=BR&ceid=BR:pt-419"
        url_google_news = (
            "https://news.google.com/rss/search?q=" + quote_plus(consulta)
            + parametros_idioma
        )
        try:
            feed = _baixar_e_parsear_feed(url_google_news, feedparser)
        except Exception:
            erros.append("falha_na_descoberta_de_fontes")
            continue
        adicionados_feed = 0
        for entrada in getattr(feed, "entries", [])[:30]:
            if adicionados_feed >= 6:
                break
            titulo = str(getattr(entrada, "title", "") or "").strip()
            resumo = str(getattr(entrada, "summary", "") or "").strip()
            url = str(getattr(entrada, "link", "") or "").strip()
            if url.startswith(("http://", "https://")):
                fonte = str(getattr(getattr(entrada, "source", {}), "title", "") or "").strip()
                candidatos.append({
                    "url": url,
                    "titulo": titulo,
                    "resumo": resumo,
                    "fonte": fonte or "Google News RSS",
                    "source_type": "rss",
                    "source_role": _papel_fonte_por_url(url),
                })
                adicionados_feed += 1
        print(f"[Investigação] Google News {indice_consulta + 1}: {adicionados_feed} candidatas")

    # Feeds diretos: fontes oficiais/institucionais aparecem antes da imprensa.
    for url_feed in FEEDS_NOTICIAS_TECH:
        try:
            feed = _baixar_e_parsear_feed(url_feed, feedparser)
        except Exception:
            erros.append("falha_na_descoberta_de_fontes")
            continue
        adicionados_feed = 0
        for entrada in getattr(feed, "entries", [])[:20]:
            if adicionados_feed >= 3:
                break
            titulo = str(getattr(entrada, "title", "") or "").strip()
            resumo = str(getattr(entrada, "summary", "") or "").strip()
            url = str(getattr(entrada, "link", "") or "").strip()
            texto = f"{titulo} {resumo}".lower()
            if url.startswith(("http://", "https://")) and termos and any(t in texto for t in termos):
                fonte = str(getattr(getattr(entrada, "source", {}), "title", "") or "").strip()
                candidatos.append({
                    "url": url,
                    "titulo": titulo,
                    "resumo": resumo,
                    "fonte": fonte or url_feed,
                    "source_type": "rss",
                    "source_role": _papel_fonte_por_url(url),
                    "conteudo_rss": _extrair_conteudo_integral_rss(entrada),
                })
                adicionados_feed += 1

    # Não encerrar a coleta nos primeiros cinco resultados: Google News pode
    # devolver várias republicações secundárias antes da documentação oficial.
    limite_candidatos = (
        min(max(max(1, int(max_fontes)) * 6, 24), 36)
        if _tema_eh_darkweb(tema)
        else min(max(max(1, int(max_fontes)) * 5, 20), 24)
    )
    evidencias_brutas = []
    urls_tentadas = set()
    for candidato in candidatos:
        if len(evidencias_brutas) >= limite_candidatos:
            break
        url = candidato["url"]
        if url in urls_tentadas:
            continue
        urls_tentadas.add(url)
        extraido = extrair_conteudo_fonte(url)
        candidato_evidencia = {
            chave: valor for chave, valor in candidato.items()
            if chave != "conteudo_rss"
        }
        if extraido.get("fonte_extraida") and extraido.get("conteudo_fonte"):
            evidencias_brutas.append({**candidato_evidencia, **extraido})
        elif candidato.get("conteudo_rss"):
            # Alguns feeds oficiais entregam o corpo integral mesmo quando a
            # página bloqueia crawlers. O URL original e sua confiabilidade
            # continuam obrigatórios; summary/snippet nunca é usado aqui.
            evidencias_brutas.append({
                **candidato_evidencia,
                "fonte_extraida": True,
                "metodo_extracao": "rss_content_integral",
                "conteudo_fonte": candidato["conteudo_rss"],
                "titulo_fonte": candidato.get("titulo"),
                "url_canonica_fonte": url,
                "erro_extracao": None,
            })
        else:
            erro = extraido.get("erro_extracao", "desconhecida")
            erros.append(f"falha_extracao_fonte:{erro}")

    total_extraidas_brutas = len(evidencias_brutas)
    evidencias_brutas = _deduplicar_evidencias_republicadas(evidencias_brutas)
    evidencias_relevantes = _filtrar_evidencias_relevantes(tema, evidencias_brutas)

    niveis_iniciais = {
        classificar_confiabilidade(
            str(item.get("url_canonica_fonte") or item.get("url") or "")
        ).get("nivel")
        for item in evidencias_relevantes
    }
    dominios_iniciais = {
        dominio_registravel(str(item.get("url_canonica_fonte") or item.get("url") or ""))
        for item in evidencias_relevantes
    }
    precisa_segunda_tentativa = (
        len(evidencias_relevantes) < 2
        or len(dominios_iniciais) < 2
        or "alta" not in niveis_iniciais
        or "media" not in niveis_iniciais
    )

    # Segunda tentativa para qualquer pauta com evidências insuficientes.
    # Temas sensíveis mantêm consultas especializadas; os demais recebem
    # recuperação PT/EN restrita a domínios secundários reconhecidos.
    if precisa_segunda_tentativa:
        consultas_recuperacao = _consultas_recuperacao_por_tema(
            tema,
            grupos_prioritarios,
            grupos_secundarios,
            dominios_secundarios_alvo,
        )
        recuperadas = 0
        print(
            "[Investigação] Corroboração insuficiente; iniciando segunda pesquisa "
            "PT/EN com termos e fontes especializadas.",
            flush=True,
        )
        for consulta_recuperacao, parametros_idioma in consultas_recuperacao:
            try:
                url_recuperacao = (
                    "https://news.google.com/rss/search?q="
                    + quote_plus(consulta_recuperacao)
                    + parametros_idioma
                )
                feed_recuperacao = _baixar_e_parsear_feed(url_recuperacao, feedparser)
            except Exception:
                erros.append("falha_na_segunda_tentativa_de_pesquisa")
                continue

            adicionadas_consulta = 0
            for entrada in getattr(feed_recuperacao, "entries", [])[:20]:
                if adicionadas_consulta >= 8:
                    break
                url = str(getattr(entrada, "link", "") or "").strip()
                if not url.startswith(("http://", "https://")) or url in urls_tentadas:
                    continue
                urls_tentadas.add(url)
                titulo = str(getattr(entrada, "title", "") or "").strip()
                resumo = str(getattr(entrada, "summary", "") or "").strip()
                fonte = str(getattr(getattr(entrada, "source", {}), "title", "") or "").strip()
                extraido = extrair_conteudo_fonte(url)
                if extraido.get("fonte_extraida") and extraido.get("conteudo_fonte"):
                    evidencias_brutas.append({
                        "url": url,
                        "titulo": titulo,
                        "resumo": resumo,
                        "fonte": fonte or "Google News RSS — segunda pesquisa",
                        "source_type": "rss_recovery",
                        "source_role": _papel_fonte_por_url(url),
                        **extraido,
                    })
                    recuperadas += 1
                    adicionadas_consulta += 1
                else:
                    erro = extraido.get("erro_extracao", "desconhecida")
                    erros.append(f"falha_extracao_fonte_recuperacao:{erro}")

        evidencias_brutas = _deduplicar_evidencias_republicadas(evidencias_brutas)
        evidencias_relevantes = _filtrar_evidencias_relevantes(tema, evidencias_brutas)
        print(
            "[Investigação] "
            f"segunda_tentativa_extraidas={recuperadas}; "
            f"relevantes_após_recuperação={len(evidencias_relevantes)}",
            flush=True,
        )

    print(
        "[Investigação] "
        f"deduplicação de republicações: {total_extraidas_brutas} → {len(evidencias_brutas)} "
        "evidências independentes candidatas.",
        flush=True,
    )

    fontes_extraidas = []
    for item in evidencias_brutas:
        url_extraida = str(item.get("url_canonica_fonte") or item.get("url") or "")
        fontes_extraidas.append({
            "url": url_extraida,
            "nivel": classificar_confiabilidade(url_extraida).get("nivel", "nao_verificada"),
            "titulo": str(item.get("titulo_fonte") or item.get("titulo") or "")[:140],
        })
    print("[Investigação] fontes_extraidas=" + json.dumps(fontes_extraidas, ensure_ascii=False))

    print(
        "[Investigação] "
        f"relevantes={len(evidencias_relevantes)}/{len(evidencias_brutas)} "
        f"após filtro temático (mínimo de {_minimo_conceitos_relevancia(tema)} conceito(s) por fonte).",
        flush=True,
    )
    if len(evidencias_relevantes) < 2:
        erros.append(
            f"fontes_tematicamente_insuficientes:{len(evidencias_relevantes)}/2"
        )
        return [], erros

    evidencias = _selecionar_evidencias_diversas(evidencias_relevantes, max_fontes=max_fontes)
    dominios_relevantes = {
        dominio_registravel(str(item.get("url_canonica_fonte") or item.get("url") or ""))
        for item in evidencias
    }
    niveis_relevantes = {
        classificar_confiabilidade(
            str(item.get("url_canonica_fonte") or item.get("url") or "")
        ).get("nivel")
        for item in evidencias
    }
    if (
        len(dominios_relevantes) < 2
        or "alta" not in niveis_relevantes
        or "media" not in niveis_relevantes
    ):
        erros.append("fontes_tematicamente_insuficientes:corroboracao_independente")
        return [], erros

    niveis = {"alta": 0, "media": 0, "baixa": 0, "nao_verificada": 0}
    dominios_selecionados = []
    for evidencia in evidencias:
        url = str(evidencia.get("url_canonica_fonte") or evidencia.get("url") or "")
        classificacao = classificar_confiabilidade(url)
        nivel = classificacao.get("nivel", "nao_verificada")
        niveis[nivel] = niveis.get(nivel, 0) + 1
        dominios_selecionados.append(dominio_registravel(url))
    print(
        "[Investigação] "
        f"candidatas={len(candidatos)}; extraídas={len(evidencias_brutas)}; "
        f"selecionadas={len(evidencias)}; níveis={niveis}; "
        f"domínios={','.join(dominios_selecionados) or 'nenhum'}"
    )
    if not evidencias and not erros:
        erros.append("nenhuma_fonte_relevante_encontrada")
    return evidencias, erros

def _montar_prompt_briefing_com_evidencias(tema: str, categoria: str, evidencias: list[dict]) -> str:
    base = _PROMPT_BRIEFING_RICO.format(tema=tema, categoria=categoria)
    fontes = "\n\n".join(
        f"FONTE {indice}:\nURL: {e.get('url')}\nTítulo: {e.get('titulo_fonte') or e.get('titulo')}\n"
        f"Conteúdo extraído:\n{e.get('conteudo_fonte', '')[:6000]}"
        for indice, e in enumerate(evidencias, 1)
    )
    return (
        f"{base}\n\nEVIDÊNCIAS REAIS EXTRAÍDAS ANTES DESTA SOLICITAÇÃO:\n{fontes}\n\n"
        "Use somente estas evidências. Preserve as URLs em links_oficiais e não invente fontes, dados ou campos."
    )


# ═══════════════════════════════════════════════════════════════
# Parsing do briefing
# ═══════════════════════════════════════════════════════════════

def _parsear_briefing(texto: str) -> BriefingEvergreen:
    """Tenta extrair JSON; usa parser de texto simples como fallback."""
    texto = (texto or "").strip()
    if not texto:
        return BriefingEvergreen(problemas=["Resposta do LLM vazia"])

    # Tentar JSON
    json_str = _extrair_json(texto)
    if json_str:
        try:
            dados = json.loads(json_str)
            return _preencher_briefing_do_dict(dados)
        except (json.JSONDecodeError, AttributeError, TypeError, ValueError):
            pass

    # Fallback: parser de texto simples (compatibilidade legada)
    return _parsear_briefing_texto_simples(texto)


def _extrair_json(texto: str) -> str | None:
    """Extrai o primeiro objeto JSON completo sem contar chaves dentro de strings."""
    bruto = str(texto or "").strip()
    bruto = re.sub(r"^\s*```(?:json)?\s*", "", bruto, flags=re.IGNORECASE)
    bruto = re.sub(r"\s*```\s*$", "", bruto)
    inicio = bruto.find("{")
    if inicio < 0:
        return None

    profundidade = 0
    dentro_string = False
    escapado = False
    for indice in range(inicio, len(bruto)):
        caractere = bruto[indice]
        if dentro_string:
            if escapado:
                escapado = False
            elif caractere == "\\":
                escapado = True
            elif caractere == '"':
                dentro_string = False
            continue
        if caractere == '"':
            dentro_string = True
        elif caractere == "{":
            profundidade += 1
        elif caractere == "}":
            profundidade -= 1
            if profundidade == 0:
                return bruto[inicio:indice + 1]
    return None


def _preencher_briefing_do_dict(dados: dict) -> BriefingEvergreen:
    """Preenche BriefingEvergreen a partir de dict JSON."""

    def _lista(val: Any) -> list[str]:
        if isinstance(val, list):
            return [str(v).strip() for v in val if str(v).strip()]
        if isinstance(val, str):
            return [v.strip() for v in val.split(",") if v.strip()]
        return []

    def _lista_dicts(val: Any) -> list[dict]:
        if isinstance(val, list):
            return [dict(v) for v in val if isinstance(v, dict)]
        return []

    return BriefingEvergreen(
        intencao_busca=str(dados.get("intencao_busca", "informacional")).strip().lower(),
        pergunta_principal=str(
            dados.get("pergunta_principal") or dados.get("pergunta") or dados.get("main_question") or ""
        ).strip(),
        angulo=str(dados.get("angulo") or dados.get("angle") or dados.get("editorial_angle") or "").strip(),
        publico_alvo=str(dados.get("publico_alvo") or dados.get("audience") or "").strip(),
        nivel_tecnico=str(dados.get("nivel_tecnico") or dados.get("technical_level") or "nao_especificado").strip().lower(),
        pontos_chave=_lista(
            dados.get("pontos_chave") or dados.get("pontos-chave") or dados.get("key_points") or []
        ),
        perguntas_secundarias=_lista(dados.get("perguntas_secundarias", [])),
        entidades=_lista(dados.get("entidades", [])),
        termos_relacionados=_lista(dados.get("termos_relacionados", [])),
        fontes_sugeridas=_lista_dicts(dados.get("fontes_sugeridas", [])),
        links_oficiais=_lista_dicts(dados.get("links_oficiais", [])),
        ferramentas=_lista_dicts(dados.get("ferramentas", [])),
        riscos_verificacao=_lista(dados.get("riscos_verificacao", [])),
        oportunidades_imagem=_lista(dados.get("oportunidades_imagem", [])),
        oportunidades_link=_lista(dados.get("oportunidades_link", [])),
    )


def _parsear_briefing_texto_simples(texto: str) -> BriefingEvergreen:
    """Parser de fallback para formato texto simples legado."""
    resultado = BriefingEvergreen(
        problemas=["Resposta do LLM não foi JSON válido; usado parser de fallback"]
    )

    for linha in texto.splitlines():
        linha = linha.strip()
        if not linha or ":" not in linha:
            continue
        chave, _, valor = linha.partition(":")
        chave_norm = chave.strip().upper().replace(" ", "_")
        valor = valor.strip()
        if not valor:
            continue

        if chave_norm == "ANGULO":
            resultado.angulo = valor
        elif chave_norm in ("PONTOS_CHAVE", "PONTOS-CHAVE"):
            resultado.pontos_chave = [p.strip() for p in valor.split(";") if p.strip()]
        elif chave_norm in ("TERMOS_RELACIONADOS", "TERMOS"):
            resultado.termos_relacionados = [t.strip() for t in valor.split(",") if t.strip()]
        elif chave_norm in ("PERGUNTA_PRINCIPAL", "PERGUNTA"):
            resultado.pergunta_principal = valor
        elif chave_norm in ("INTENCAO_BUSCA", "INTENCAO"):
            resultado.intencao_busca = valor.lower()
        elif chave_norm in ("PUBLICO_ALVO", "PUBLICO"):
            resultado.publico_alvo = valor
        elif chave_norm in ("NIVEL_TECNICO", "NIVEL"):
            resultado.nivel_tecnico = valor.lower()
        elif chave_norm in ("PERGUNTAS_SECUNDARIAS", "PERGUNTAS"):
            resultado.perguntas_secundarias = [p.strip() for p in valor.split(";") if p.strip()]
        elif chave_norm in ("ENTIDADES", "ENTITY"):
            resultado.entidades = [t.strip() for t in valor.split(",") if t.strip()]

    return resultado


# ═══════════════════════════════════════════════════════════════
# Validação e fallbacks do briefing
# ═══════════════════════════════════════════════════════════════

def _validar_e_fallback_briefing(b: BriefingEvergreen) -> BriefingEvergreen:
    """Aplica fallbacks e validações ao briefing."""
    problemas = list(b.problemas)

    # Intenção de busca
    if b.intencao_busca not in INTENCOES_BUSCA:
        b.intencao_busca = "informacional"
        problemas.append("intencao_busca inválida; usado fallback 'informacional'")

    # Nível técnico
    if b.nivel_tecnico not in NIVEIS_TECNICOS:
        b.nivel_tecnico = "nao_especificado"
        problemas.append("nivel_tecnico inválido; usado fallback")

    # Campos editoriais ausentes permanecem ausentes: não são fatos e não
    # podem ser fabricados para fazer a pesquisa parecer completa.
    if not b.pergunta_principal:
        problemas.append("pergunta_principal ausente")
    if not b.angulo:
        problemas.append("angulo ausente")
    if not b.pontos_chave:
        problemas.append("pontos_chave ausentes")
    elif len(b.pontos_chave) < 3:
        problemas.append("pontos_chave insuficientes: mínimo de três itens")

    # Entidades mínimas
    if not b.entidades:
        b.entidades = []

    # Fontes sugeridas
    if not b.fontes_sugeridas:
        b.fontes_sugeridas = []

    # Links oficiais — remover URLs vazias ou suspeitas
    links_validos = []
    for link in b.links_oficiais:
        if isinstance(link, dict):
            url = str(link.get("url", "")).strip()
            nome = str(link.get("nome", "")).strip()
            if url and url.startswith(("http://", "https://")):
                links_validos.append({"nome": nome or "Fonte", "url": url})
    b.links_oficiais = links_validos

    # Ferramentas
    if not b.ferramentas:
        b.ferramentas = []

    b.problemas = problemas
    return b


# ═══════════════════════════════════════════════════════════════
# API PÚBLICA — pesquisar_noticias()
# ═══════════════════════════════════════════════════════════════

def _buscar_candidatos_hacker_news(max_itens: int = 25) -> list[CandidatoNoticia]:
    """Coleta notícias tecnológicas pela API pública oficial do Hacker News.

    Usa as listas newstories/topstories e os detalhes /v0/item/<id>.json.
    A API é pública, somente leitura e não exige token.
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    base_url = "https://hacker-news.firebaseio.com/v0"
    ids: list[int] = []
    for lista in ("newstories", "topstories"):
        try:
            resposta = requests.get(
                f"{base_url}/{lista}.json",
                timeout=8,
                headers={"Accept": "application/json", "User-Agent": "DigitalTechNewsBot/1.0"},
            )
            resposta.raise_for_status()
            payload = resposta.json()
            if isinstance(payload, list):
                ids.extend(item_id for item_id in payload[:20] if isinstance(item_id, int))
        except Exception as exc:
            print(f"[Noticias] Hacker News {lista} indisponível: {type(exc).__name__}")

    ids_unicos = list(dict.fromkeys(ids))[:max(1, min(int(max_itens), 30))]
    if not ids_unicos:
        return []

    def buscar_item(item_id: int) -> dict | None:
        try:
            resposta = requests.get(
                f"{base_url}/item/{item_id}.json",
                timeout=8,
                headers={"Accept": "application/json", "User-Agent": "DigitalTechNewsBot/1.0"},
            )
            resposta.raise_for_status()
            item = resposta.json()
            if not isinstance(item, dict) or item.get("type") != "story":
                return None
            if item.get("deleted") or item.get("dead"):
                return None
            return item
        except Exception as exc:
            print(f"[Noticias] Hacker News item indisponível ({item_id}): {type(exc).__name__}")
            return None

    itens: list[dict] = []
    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = [executor.submit(buscar_item, item_id) for item_id in ids_unicos]
        for future in as_completed(futures):
            item = future.result()
            if item:
                itens.append(item)

    candidatos: list[CandidatoNoticia] = []
    agora = datetime.now(timezone.utc).isoformat()
    for item in itens:
        titulo = str(item.get("title") or "").strip()
        if not titulo:
            continue
        item_id = str(item.get("id") or "").strip()
        url = str(item.get("url") or "").strip()
        if not url.startswith(("https://", "http://")):
            url = f"https://news.ycombinator.com/item?id={item_id}"
        publicado = datetime.fromtimestamp(int(item.get("time") or 0), timezone.utc).isoformat()
        recencia = _calcular_recencia_horas(publicado)
        if recencia < 0 or recencia > RECENCIA_ACEITAVEL_HORAS:
            continue
        pontos = item.get("score")
        comentarios = item.get("descendants")
        detalhes = []
        if isinstance(pontos, int):
            detalhes.append(f"{pontos} pontos")
        if isinstance(comentarios, int):
            detalhes.append(f"{comentarios} comentários")
        resumo = "Discussão no Hacker News"
        if detalhes:
            resumo += ": " + ", ".join(detalhes) + "."
        candidatos.append(CandidatoNoticia(
            titulo=titulo,
            resumo=resumo,
            fonte="Hacker News",
            link=url,
            guid=f"hn:{item_id}",
            publicado_em=publicado,
            data_coleta=agora,
            categoria="tecnologia",
            entidades=_extrair_entidades_do_texto(titulo),
            tipo="noticia",
            recencia_horas=recencia,
            fonte_tipo="secundaria",
            confiabilidade=60,
            necessita_verificacao=_detectar_necessidade_verificacao(titulo, resumo),
            classificacao_veracidade=_classificar_veracidade(titulo, resumo),
            tema_sensivel=_eh_tema_sensivel(titulo, resumo),
        ))
    return candidatos


def pesquisar_noticias(max_itens: int | None = 8) -> list[dict]:
    """
    Busca itens recentes nos feeds RSS configurados.

    Retorna lista de dicts qualificados, deduplicados e filtrados.
    Cada item contém metadados enriquecidos para o editor_chefe.py.
    Quando max_itens=None, retorna todo o conjunto para que o EditorChefe
    aplique o score editorial antes de qualquer limitação de tentativas.
    """
    try:
        import feedparser
    except ImportError:
        return []

    # 1. Fontes complementares: Hacker News (API oficial) e GDELT.
    todos_candidatos: list[CandidatoNoticia] = []
    try:
        todos_candidatos.extend(_buscar_candidatos_hacker_news())
    except Exception as exc:
        print(f"[Noticias] Hacker News indisponível: {type(exc).__name__}")
    try:
        todos_candidatos.extend(_buscar_candidatos_gdelt())
    except Exception as exc:
        print(f"[Noticias] GDELT indisponível: {type(exc).__name__}")

    # 2. Coletar candidatos dos feeds RSS
    for url_feed in FEEDS_NOTICIAS_TECH:
        try:
            feed = _baixar_e_parsear_feed(url_feed, feedparser)
            fonte_nome = feed.feed.get("title", url_feed)
            for entrada in feed.entries[:15]:
                candidato = _extrair_candidato_do_feed(entrada, fonte_nome, url_feed)
                if candidato:
                    todos_candidatos.append(candidato)
            if not getattr(feed, "entries", []):
                print(f"[Noticias] Feed sem resultados: {url_feed}")
        except Exception as exc:
            print(f"[Noticias] Falha no feed {url_feed}: {type(exc).__name__}")

    coletados = len(todos_candidatos)

    # 2. Deduplicar por similaridade
    todos_candidatos = _deduplicar_por_similaridade(todos_candidatos)
    apos_deduplicacao = len(todos_candidatos)

    # 3. Filtrar e classificar por qualidade/recência
    todos_candidatos = _classificar_e_filtrar(todos_candidatos)
    apos_filtragem = len(todos_candidatos)

    # 4. Agrupar múltiplas fontes para mesma história
    todos_candidatos = _agrupar_fontes(todos_candidatos)
    candidatos_para_pauta = (
        todos_candidatos
        if max_itens is None
        else todos_candidatos[:max(0, int(max_itens))]
    )
    print(
        f"[Noticias] candidatos coletados={coletados} "
        f"deduplicados={apos_deduplicacao} filtrados={apos_filtragem} "
        f"pauta={len(candidatos_para_pauta)}"
    )

    # 5. Limitar somente quando o consumidor solicitar explicitamente.
    return [c.to_dict() for c in candidatos_para_pauta]


def _buscar_candidatos_gdelt(max_itens: int = 25) -> list[CandidatoNoticia]:
    """Busca cobertura recente em português pela API pública do GDELT."""
    from urllib.parse import urlsplit

    params = {
        "query": "(technology OR artificial intelligence OR cybersecurity OR software OR cloud) sourcelang:por",
        "mode": "ArtList",
        "format": "json",
        "maxrecords": max(1, min(int(max_itens), 50)),
        "sort": "DateDesc",
        "timespan": "72h",
    }
    resposta = requests.get(
        "https://api.gdeltproject.org/api/v2/doc/doc",
        params=params,
        timeout=10,
        headers={"User-Agent": "DigitalTechNewsBot/1.0", "Accept": "application/json"},
    )
    resposta.raise_for_status()
    artigos = resposta.json().get("articles", [])
    candidatos: list[CandidatoNoticia] = []
    agora = datetime.now(timezone.utc).isoformat()

    for item in artigos if isinstance(artigos, list) else []:
        if not isinstance(item, dict):
            continue
        titulo = str(item.get("title") or "").strip()
        link = str(item.get("url") or "").strip()
        if not titulo or not link.startswith("https://"):
            continue
        publicado = str(item.get("seendate") or item.get("published") or "")
        recencia = _calcular_recencia_horas(publicado)
        if recencia < 0 or recencia > RECENCIA_ACEITAVEL_HORAS:
            continue
        dominio = str(item.get("domain") or urlsplit(link).hostname or "GDELT").strip()
        resumo = _limpar_resumo(str(item.get("title") or ""), 300)
        candidatos.append(CandidatoNoticia(
            titulo=titulo,
            resumo=resumo,
            fonte=dominio,
            link=link,
            guid=link,
            publicado_em=publicado,
            data_coleta=agora,
            categoria="tecnologia",
            entidades=_extrair_entidades_do_texto(titulo),
            tipo="noticia",
            recencia_horas=recencia,
            fonte_tipo="secundaria",
            confiabilidade=65,
            necessita_verificacao=False,
            prioridade="nao_classificada",
            classificacao_veracidade="fato_reportado",
            total_fontes=1,
            tema_sensivel=_eh_tema_sensivel(titulo, resumo),
        ))
    return candidatos


def _baixar_e_parsear_feed(url_feed: str, feedparser: Any) -> Any:
    resposta = requests.get(
        url_feed,
        timeout=10,
        headers={"User-Agent": "DigitalTechNewsBot/1.0"},
    )
    resposta.raise_for_status()
    return feedparser.parse(resposta.content)


def _extrair_candidato_do_feed(entrada: Any, fonte_nome: str, url_feed: str) -> CandidatoNoticia | None:
    """Extrai um CandidatoNoticia de uma entrada de feedparser."""
    titulo = str(entrada.get("title", "")).strip()
    if not titulo:
        return None

    resumo_raw = str(entrada.get("summary", ""))
    resumo = _limpar_resumo(resumo_raw)
    link = str(entrada.get("link", "")).strip()
    guid = str(entrada.get("id", "")).strip() or link

    # Tentar extrair data
    publicado_em = str(entrada.get("published", "") or entrada.get("created", "") or "")
    atualizado_em = str(entrada.get("updated", "") or "")
    data_recencia = publicado_em or atualizado_em
    recencia_horas = _calcular_recencia_horas(data_recencia) if data_recencia else -1.0
    data_coleta = datetime.now(timezone.utc).isoformat()

    # Detectar entidades no título
    entidades = _extrair_entidades_do_texto(titulo + " " + resumo)

    # Classificar fonte
    fonte_tipo = _classificar_tipo_fonte(fonte_nome, url_feed)

    # Confiabilidade base
    confiabilidade = _calcular_confiabilidade_base(fonte_nome)

    # Verificar necessidade de verificação
    necessita_verificacao = _detectar_necessidade_verificacao(titulo, resumo)

    # Classificar veracidade e tema sensível (dark tech / OSINT / ataques)
    classificacao_veracidade = _classificar_veracidade(titulo, resumo)
    tema_sensivel = _eh_tema_sensivel(titulo, resumo)

    return CandidatoNoticia(
        titulo=titulo,
        resumo=resumo,
        fonte=fonte_nome,
        link=link,
        guid=guid,
        publicado_em=publicado_em,
        atualizado_em=atualizado_em,
        data_coleta=data_coleta,
        categoria="tecnologia",
        entidades=entidades,
        tipo="noticia",
        recencia_horas=recencia_horas,
        fonte_tipo=fonte_tipo,
        confiabilidade=confiabilidade,
        necessita_verificacao=necessita_verificacao,
        classificacao_veracidade=classificacao_veracidade,
        tema_sensivel=tema_sensivel,
    )


def _limpar_resumo(html_ou_texto: str, max_chars: int = 300) -> str:
    """Remove tags HTML e normaliza espaços."""
    texto = re.sub(r"<[^>]+>", " ", html_ou_texto)
    texto = re.sub(r"\s+", " ", texto).strip()
    return texto[:max_chars]


def _calcular_recencia_horas(data_str: str) -> float:
    """Calcula horas desde a publicação. Retorna -1 se não conseguir parsear."""
    formatos_comuns = [
        "%a, %d %b %Y %H:%M:%S %Z",
        "%a, %d %b %Y %H:%M:%S %z",
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%d %H:%M:%S",
        "%d %b %Y %H:%M:%S %Z",
        "%Y%m%dT%H%M%SZ",
    ]
    for fmt in formatos_comuns:
        try:
            dt = datetime.strptime(data_str, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            agora = datetime.now(timezone.utc)
            diff = (agora - dt).total_seconds() / 3600
            return round(diff, 1)
        except ValueError:
            continue
    # A API do Hacker News retorna timestamps ISO 8601 com frações de segundo.
    try:
        dt = datetime.fromisoformat(data_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return round((datetime.now(timezone.utc) - dt).total_seconds() / 3600, 1)
    except (TypeError, ValueError):
        return -1.0


def _extrair_entidades_do_texto(texto: str) -> list[str]:
    """Extrai entidades candidatas do texto (nomes próprios, siglas, marcas)."""
    entidades: list[str] = []

    # CamelCase e nomes compostos
    padrao_camel = re.findall(r"[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*|\b[A-Z]{2,}\b", texto)
    for e in padrao_camel:
        e = e.strip()
        if len(e) > 2 and e not in entidades:
            entidades.append(e)

    # Nomes de empresas/ferramentas conhecidas
    conhecidas = [
        "OpenAI", "Google", "Microsoft", "Apple", "Meta", "Amazon",
        "Tesla", "NVIDIA", "Intel", "AMD", "Samsung", "Sony",
        "Python", "JavaScript", "TypeScript", "Rust", "Go", "Java",
        "Docker", "Kubernetes", "AWS", "Azure", "GCP",
        "Linux", "Windows", "macOS", "Ubuntu", "Debian",
        "GitHub", "GitLab", "Git", "VS Code", "IntelliJ",
        "PostgreSQL", "MySQL", "MongoDB", "Redis", "Elasticsearch",
        "React", "Vue", "Angular", "Next.js", "Django", "Flask",
        "ChatGPT", "GPT", "Claude", "Gemini", "Llama", "Mistral",
        "CVE", "NIST", "CISA", "FBI", "NSA", "Interpol",
        "Bitcoin", "Ethereum", "Solana", "Blockchain",
        "Tor", "VPN", "Firewall", "IDS", "IPS",
        "Canva", "Figma", "Notion", "Slack", "Discord",
        "WhatsApp", "Telegram", "Signal", "Matrix",
    ]
    for nome in conhecidas:
        if re.search(rf"\b{re.escape(nome)}\b", texto, re.IGNORECASE) and nome not in entidades:
            entidades.append(nome)

    return entidades[:10]


def _classificar_tipo_fonte(fonte_nome: str, url_feed: str) -> str:
    """Classifica a fonte como primária, secundária ou não classificada."""
    fonte_lower = (fonte_nome + " " + url_feed).lower()
    primarias = [
        "blog.", "official", "docs.", "documentation",
        "github.com", "gitlab.com", "apache.org", "mozilla.org",
        "nist.gov", "cisa.gov", "cve.mitre", "cert.",
        "python.org", "nodejs.org", "react.dev", "angular.io",
    ]
    for p in primarias:
        if p in fonte_lower:
            return "primaria"
    return "secundaria"


def _calcular_confiabilidade_base(fonte_nome: str) -> int:
    """Atribui score base de confiabilidade (0–100)."""
    fonte_lower = fonte_nome.lower()
    alta = ["techcrunch", "the verge", "arstechnica", "wired", "reuters", "bloomberg"]
    media = ["hackernews", "hacker news", "reddit", "medium"]
    for f in alta:
        if f in fonte_lower:
            return 80
    for f in media:
        if f in fonte_lower:
            return 60
    return 50


def _detectar_necessidade_verificacao(titulo: str, resumo: str) -> bool:
    """Detecta se a notícia precisa de verificação adicional."""
    texto = (titulo + " " + resumo).lower()
    sinais = [
        "rumor", "supostamente", "alegadamente", "fontes dizem",
        "não confirmado", "não verificado", "anônimo", "anonimo",
        "especula", "especulação", "especulacao", "pode ser",
        "possivelmente", "talvez", "parece que", "indica que",
        "vazamento", "leak", "suposto", "alegação", "alegacao",
    ]
    return any(s in texto for s in sinais)


def _eh_tema_sensivel(titulo: str, resumo: str) -> bool:
    """
    Identifica se o candidato toca em temas sensíveis (dark tech, OSINT,
    ataques, vazamentos, mistérios), que exigem separação rigorosa entre
    fato, hipótese e especulação — nunca transformar rumor em fato.
    """
    texto = (titulo + " " + resumo).lower()
    return any(t in texto for t in TEMAS_SENSIVEIS_VERIFICACAO)


def _classificar_veracidade(titulo: str, resumo: str) -> str:
    """
    Classifica o grau de certeza do que está sendo reportado.

    O pesquisador nunca afirma algo como "confirmado" de forma absoluta —
    apenas descreve o que a fonte relata:

      - "especulacao": o texto usa linguagem claramente especulativa.
      - "hipotese": o texto menciona rumor, fonte anônima ou algo "supostamente".
      - "nao_verificado": sinais genéricos de incerteza, sem se enquadrar
        claramente como rumor nem especulação.
      - "fato_reportado": a fonte relata o acontecimento sem qualificadores
        de incerteza (isso NÃO é uma confirmação independente do pesquisador,
        apenas o registro de que a fonte não sinalizou dúvida).
    """
    texto = (titulo + " " + resumo).lower()

    if any(s in texto for s in _SINAIS_ESPECULACAO):
        return "especulacao"
    if any(s in texto for s in _SINAIS_HIPOTESE):
        return "hipotese"
    if _detectar_necessidade_verificacao(titulo, resumo):
        return "nao_verificado"
    return "fato_reportado"


def _classificar_prioridade(candidato: "CandidatoNoticia") -> str:
    """
    Classifica a notícia em urgente / relevante / aceitavel / fraco,
    combinando recência e confiabilidade da fonte. A decisão final de
    pauta continua sendo do editor_chefe.py — esta é apenas uma
    classificação objetiva de apoio.
    """
    recencia = candidato.recencia_horas
    confiavel = candidato.confiabilidade

    if candidato.problemas:
        # Qualquer problema relevante (spam, fora de escopo, sem link) já é
        # tratado em _classificar_e_filtrar; aqui só rebaixamos prioridade
        # quando a data não pôde ser interpretada.
        if "data não interpretável" in candidato.problemas:
            return "aceitavel" if confiavel >= 60 else "fraco"

    if recencia < 0:
        return "aceitavel" if confiavel >= 60 else "fraco"
    if recencia <= RECENCIA_URGENTE_HORAS and confiavel >= 50:
        return "urgente"
    if recencia <= RECENCIA_RELEVANTE_HORAS:
        return "relevante"
    if recencia <= RECENCIA_ACEITAVEL_HORAS:
        return "aceitavel"
    return "fraco"


# ═══════════════════════════════════════════════════════════════
# Deduplicação por similaridade
# ═══════════════════════════════════════════════════════════════

def _deduplicar_por_similaridade(candidatos: list[CandidatoNoticia]) -> list[CandidatoNoticia]:
    """
    Remove duplicatas por similaridade textual, não apenas título exato.
    Preserva o candidato com melhor qualidade quando há duplicatas.
    """
    if not candidatos:
        return []

    # Ordenar por qualidade (confiabilidade desc, recência asc)
    candidatos_ordenados = sorted(
        candidatos,
        key=lambda c: (c.confiabilidade, -c.recencia_horas if c.recencia_horas >= 0 else 9999),
        reverse=True,
    )

    unicos: list[CandidatoNoticia] = []
    for candidato in candidatos_ordenados:
        correspondente = next(
            (
                existente for existente in unicos
                if _eh_duplicata(candidato, [existente])
            ),
            None,
        )
        if correspondente is None:
            unicos.append(candidato)
            continue

        # A deduplicação escolhe um representante, mas não pode descartar
        # a cobertura independente. Preservar a URL da outra publicação
        # para que o pipeline possa extrair e revisar a evidência real.
        url_nova = str(candidato.link or "").strip()
        url_principal = str(correspondente.link or "").strip()
        dominio_novo = dominio_registravel(url_nova)
        dominio_principal = dominio_registravel(url_principal)
        if (
            url_nova.startswith(("https://", "http://"))
            and url_nova != url_principal
            and dominio_novo
            and dominio_principal
            and dominio_novo != dominio_principal
        ):
            adicionais = list(correspondente.fontes_adicionais or [])
            urls_existentes = {
                str(item.get("link") or "").strip()
                for item in adicionais
                if isinstance(item, dict)
            }
            if url_nova not in urls_existentes:
                adicionais.append({
                    "fonte": str(candidato.fonte or "").strip(),
                    "titulo": str(candidato.titulo or "").strip(),
                    "link": url_nova,
                })
                correspondente.fontes_adicionais = adicionais
                correspondente.total_fontes = 1 + len(adicionais)

    return unicos


def _eh_duplicata(candidato: CandidatoNoticia, existentes: list[CandidatoNoticia]) -> bool:
    """Verifica se o candidato é duplicata de algum existente."""
    titulo_norm = _normalizar_texto(candidato.titulo)

    for existente in existentes:
        # Mesmo GUID ou link
        if candidato.guid and candidato.guid == existente.guid:
            return True
        if candidato.link and candidato.link == existente.link:
            return True

        # Similaridade de título
        existente_norm = _normalizar_texto(existente.titulo)
        similaridade = _calcular_similaridade_jaccard(titulo_norm, existente_norm)
        if similaridade >= 0.65:
            return True

        # Mesma entidade principal + recência próxima
        if candidato.entidades and existente.entidades:
            entidades_comuns = set(c.lower() for c in candidato.entidades) & set(e.lower() for e in existente.entidades)
            if len(entidades_comuns) >= 2:
                # Se tiverem 2+ entidades em comum e recência próxima (< 12h), considerar duplicata
                if candidato.recencia_horas >= 0 and existente.recencia_horas >= 0:
                    if abs(candidato.recencia_horas - existente.recencia_horas) < 12:
                        return True

    return False


def _normalizar_texto(texto: str) -> set[str]:
    """Normaliza texto para comparação: minúsculas, remove stopwords, extrai tokens."""
    stopwords = {
        "o", "a", "os", "as", "um", "uma", "de", "do", "da", "dos", "das",
        "em", "no", "na", "nos", "nas", "por", "para", "com", "sem", "sobre",
        "entre", "e", "ou", "mas", "que", "como", "quando", "onde", "quem",
        "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
        "of", "with", "by", "from", "is", "are", "was", "were", "be", "been",
        "new", "novo", "nova", "novos", "novas", "latest", "latest", "update",
        "announces", "announced", "launch", "launches", "releases", "released",
    }
    texto = texto.lower()
    texto = re.sub(r"[^\w\s]", " ", texto)
    tokens = [t for t in texto.split() if len(t) > 2 and t not in stopwords]
    return set(tokens)


def _calcular_similaridade_jaccard(set_a: set[str], set_b: set[str]) -> float:
    """Calcula similaridade de Jaccard entre dois conjuntos de tokens."""
    if not set_a or not set_b:
        return 0.0
    intersecao = len(set_a & set_b)
    uniao = len(set_a | set_b)
    return intersecao / uniao if uniao > 0 else 0.0


# ═══════════════════════════════════════════════════════════════
# Classificação e filtragem
# ═══════════════════════════════════════════════════════════════

def _classificar_e_filtrar(candidatos: list[CandidatoNoticia]) -> list[CandidatoNoticia]:
    """Filtra candidatos de baixa qualidade e classifica por prioridade."""
    filtrados: list[CandidatoNoticia] = []

    for c in candidatos:
        problemas: list[str] = []

        # Rejeitar candidatos sem título
        if not c.titulo or len(c.titulo) < 10:
            continue

        # Rejeitar candidatos sem link
        if not c.link:
            continue

        # Rejeitar spam
        if _eh_spam(c.titulo, c.resumo):
            problemas.append("detectado como spam/publicidade")
            continue

        # Verificar recência
        if c.recencia_horas >= 0:
            if c.recencia_horas > RECENCIA_ACEITAVEL_HORAS:
                continue
        else:
            continue

        # Verificar relação com tecnologia
        if not _eh_tecnologia(c.titulo, c.resumo, c.entidades):
            continue

        c.problemas = problemas
        c.prioridade = _classificar_prioridade(c)
        filtrados.append(c)

    # Ordenar: mais recentes primeiro, depois por confiabilidade
    filtrados.sort(key=lambda c: (
        c.recencia_horas if c.recencia_horas >= 0 else 9999,
        -c.confiabilidade,
    ))

    return filtrados


def _eh_spam(titulo: str, resumo: str) -> bool:
    """Detecta conteúdo spam ou publicidade disfarçada."""
    texto = (titulo + " " + resumo).lower()
    for kw in SPAM_KEYWORDS:
        if kw in texto:
            return True
    # Muitos pontos de exclamação ou CAPS excessivo
    if titulo.count("!") > 2 or sum(1 for c in titulo if c.isupper()) > len(titulo) * 0.5:
        return True
    return False


def _eh_tecnologia(titulo: str, resumo: str, entidades: list[str]) -> bool:
    """Verifica se o candidato está relacionado a tecnologia."""
    texto = (titulo + " " + resumo).lower()
    tech_keywords = {
        "tech", "technology", "software", "hardware", "ai", "artificial intelligence",
        "machine learning", "deep learning", "neural", "algorithm", "code",
        "programming", "developer", "app", "application", "web", "internet",
        "cloud", "server", "database", "security", "cyber", "hacker",
        "vulnerability", "exploit", "patch", "update", "release", "launch",
        "python", "javascript", "java", "rust", "go", "typescript",
        "linux", "windows", "macos", "android", "ios",
        "docker", "kubernetes", "aws", "azure", "gcp",
        "github", "gitlab", "git", "api", "framework",
        "blockchain", "crypto", "bitcoin", "ethereum",
        "robot", "drone", "iot", "sensor", "chip", "processor",
        "gpu", "cpu", "ram", "ssd", "display", "screen",
        "5g", "wifi", "bluetooth", "network", "protocol",
        "privacy", "encryption", "vpn", "firewall", "malware",
        "ransomware", "phishing", "osint", "dark web", "deep web",
        "data", "analytics", "big data", "data science",
    }
    for kw in tech_keywords:
        if kw in texto:
            return True
    # Se tem entidades conhecidas de tech
    tech_entities = {
        "OpenAI", "Google", "Microsoft", "Apple", "Meta", "Amazon", "NVIDIA",
        "Python", "JavaScript", "Docker", "Kubernetes", "GitHub", "AWS",
        "ChatGPT", "GPT", "Claude", "Gemini", "Linux", "PostgreSQL",
    }
    for e in entidades:
        if e in tech_entities:
            return True
    return False


# ═══════════════════════════════════════════════════════════════
# Agrupamento de múltiplas fontes
# ═══════════════════════════════════════════════════════════════

def _agrupar_fontes(candidatos: list[CandidatoNoticia]) -> list[CandidatoNoticia]:
    """
    Quando várias fontes cobrem a mesma história, agrupa as fontes
    adicionais no candidato principal (o mais confiável/recente).
    """
    if len(candidatos) <= 1:
        return candidatos

    agrupados: list[CandidatoNoticia] = []
    processados: set[int] = set()

    for i, principal in enumerate(candidatos):
        if i in processados:
            continue

        fontes_adicionais: list[dict] = [
            dict(item)
            for item in (principal.fontes_adicionais or [])
            if isinstance(item, dict)
        ]
        urls_adicionais = {
            str(item.get("link") or "").strip()
            for item in fontes_adicionais
        }
        for j, outro in enumerate(candidatos):
            if i == j or j in processados:
                continue
            if _sao_mesma_historia(principal, outro):
                url_outro = str(outro.link or "").strip()
                if url_outro and url_outro not in urls_adicionais:
                    fontes_adicionais.append({
                        "fonte": outro.fonte,
                        "titulo": outro.titulo,
                        "link": url_outro,
                    })
                    urls_adicionais.add(url_outro)
                processados.add(j)

        if fontes_adicionais:
            principal.fontes_adicionais = fontes_adicionais
            # Cobertura independente aumenta a corroboração disponível,
            # mas não transforma automaticamente uma alegação não verificada
            # em fato reportado. A classificação original é preservada.

        principal.total_fontes = 1 + len(fontes_adicionais)

        agrupados.append(principal)
        processados.add(i)

    return agrupados


def _sao_mesma_historia(a: CandidatoNoticia, b: CandidatoNoticia) -> bool:
    """Verifica se dois candidatos cobrem a mesma história."""
    # Mesmo GUID ou link
    if a.guid and a.guid == b.guid:
        return True
    if a.link and a.link == b.link:
        return True

    # Similaridade de título alta
    sim = _calcular_similaridade_jaccard(
        _normalizar_texto(a.titulo),
        _normalizar_texto(b.titulo),
    )
    if sim >= 0.55:
        return True

    # Entidades em comum + recência próxima
    if a.entidades and b.entidades:
        comuns = set(e.lower() for e in a.entidades) & set(e.lower() for e in b.entidades)
        if len(comuns) >= 2:
            if a.recencia_horas >= 0 and b.recencia_horas >= 0:
                if abs(a.recencia_horas - b.recencia_horas) < 24:
                    return True

    return False


# ═══════════════════════════════════════════════════════════════
# API PÚBLICA — sugerir_tema()
# ═══════════════════════════════════════════════════════════════

def sugerir_tema(categoria: str, temas_recentes: list[str] | None = None, tendencias: list[dict] | None = None) -> str:
    """
    Sugere um tema novo e específico de artigo evergreen dentro da
    categoria, evitando repetir temas recentes. Sem sinais alinhados,
    usa pauta determinística para não iniciar pesquisa com tema inventado.
    """
    bloqueio = ""
    if temas_recentes:
        lista = "\n".join(f"- {t}" for t in temas_recentes[:15])
        bloqueio = f"\nNÃO repita (nem algo muito parecido com) nenhum destes temas já publicados:\n{lista}\n"

    prompt = _PROMPT_SUGERIR_TEMA.format(categoria=categoria, bloqueio=bloqueio)

    if tendencias:
        linhas = []
        for item in tendencias[:5]:
            tema_atual = str(item.get("topic") or "").strip()
            motivo = str(item.get("why_spiking") or "").strip()
            urls = item.get("evidence_urls") or []
            fontes = ", ".join(str(x) for x in (item.get("sources") or [])[:3])
            if tema_atual:
                linhas.append(f"- {tema_atual}: {motivo[:260]} Fontes: {fontes or 'não informadas'}. Evidência: {urls[0] if urls else 'não disponível'}")
        if linhas:
            prompt += (
                "\nSINAIS RECENTES PARA DESCOBRIR OPORTUNIDADES EVERGREEN:\n"
                + "\n".join(linhas)
                + "\nUse esses sinais apenas para identificar assuntos que despertam interesse. "
                "Escolha um ângulo educativo, prático e duradouro para a categoria. "
                "Não escreva uma notícia, não afirme volume de buscas e não apresente o sinal como tendência comprovada. "
                "Se nenhum sinal combinar com a categoria, proponha outro tema evergreen relevante.\n"
            )

    # Sem sinais atuais alinhados, não inventar uma pauta de nicho por LLM.
    # Usa um tema evergreen previamente definido para a categoria.
    if tendencias:
        try:
            tema = gerar_texto(prompt)
        except Exception:
            tema = ""
    else:
        tema = ""

    # Remove caracteres de controle (incluindo NUL) antes de pesquisar fontes.
    tema = "".join(caractere for caractere in str(tema or "") if caractere.isprintable())
    tema = tema.strip().strip('"').strip("'")

    # Fallback quando não há sinal alinhado, o LLM falha ou retorna texto inválido.
    if not tema or len(tema) < 15:
        tema = _fallback_sugerir_tema(categoria, temas_recentes)

    return tema


def _fallback_sugerir_tema(
    categoria: str,
    temas_recentes: list[str] | None = None,
) -> str:
    """Escolhe pauta evergreen da categoria sem repetir títulos já publicados."""
    fallbacks_por_categoria = {
        "investigação digital — submundo digital": [
            "Como identificar domínios de phishing usando registros DNS públicos e Certificate Transparency",
            "Como investigar domínios suspeitos usando DNS passivo e certificados TLS públicos",
            "Como verificar subdomínios e certificados suspeitos com Certificate Transparency",
        ],
        "investigação digital — arquivos ocultos": [
            "Como verificar a autenticidade de documentos digitais usando metadados, hashes e registros públicos",
            "Como validar a integridade de arquivos digitais com SHA-256 e assinaturas digitais",
            "Como consultar arquivos da web e registros públicos para reconstruir a origem de um documento",
        ],
        "investigação digital — teorias sob investigação": [
            "Como verificar alegações sobre incidentes cibernéticos usando documentos oficiais e fontes independentes",
            "Como verificar imagens e vídeos de incidentes usando geolocalização e busca reversa",
            "Como diferenciar rumor, hipótese e fato em relatos de incidentes tecnológicos",
        ],
        "investigação digital — laboratório hacker": [
            "Como mapear a superfície de ataque de um domínio próprio usando fontes públicas e OWASP",
            "Como configurar um laboratório local para testar a segurança de APIs próprias",
            "Como usar OWASP ZAP para identificar problemas comuns em aplicações web próprias",
        ],
        "investigação digital — fronteiras da tecnologia": [
            "Como funciona a criptografia pós-quântica e quais padrões do NIST já foram publicados",
            "Como funciona a computação confidencial e quais riscos ela reduz",
            "Como passkeys e WebAuthn reduzem a dependência de senhas",
        ],
        "engenharia de software": [
            "Como aplicar testes de contrato com Pact em APIs Node.js e Go",
            "Como aplicar versionamento semântico e compatibilidade em APIs REST",
            "Como usar arquitetura hexagonal para separar domínio e infraestrutura em aplicações backend",
        ],
        "desenvolvimento web": [
            "Como proteger APIs web com OAuth 2.0 e PKCE",
            "Como implementar autenticação por passkeys com WebAuthn",
            "Como proteger cookies de sessão com HttpOnly, Secure e SameSite",
        ],
        "open source": [
            "Como auditar dependências open source usando SBOM e o banco de vulnerabilidades OSV",
            "Como verificar assinaturas e proveniência de pacotes open source com Sigstore e SLSA",
            "Como identificar vulnerabilidades em dependências JavaScript usando o GitHub Advisory Database e npm audit",
        ],
        "carreira": [
            "Como montar um portfólio backend com projetos documentados e APIs funcionais",
            "Como documentar APIs backend com OpenAPI e exemplos de uso",
            "Como estruturar projetos de portfólio com testes automatizados e deploy contínuo",
        ],
        "inteligencia artificial": [
            "Como avaliar respostas de IA generativa com conjuntos de testes e critérios reproduzíveis",
            "Como implementar RAG com documentos internos e medir a qualidade das respostas",
            "Como comparar modelos de linguagem usando benchmarks e tarefas reproduzíveis",
        ],
        "ciberseguranca": [
            "Como identificar phishing usando análise de cabeçalhos de e-mail",
            "Como usar DMARC, DKIM e SPF para reduzir falsificação de e-mails",
            "Como analisar registros DNS passivos para investigar domínios suspeitos",
        ],
        "programacao": [
            "Como estruturar testes de integração para APIs RESTful",
            "Como validar contratos de APIs com OpenAPI e ferramentas de teste",
            "Como usar tipagem estática no Python para reduzir erros em APIs",
        ],
        "cloud": [
            "Como reduzir custos de armazenamento S3 sem perder performance",
            "Como implementar políticas de ciclo de vida no Amazon S3 para reduzir custos de armazenamento",
            "Como medir custos de infraestrutura cloud usando tags e práticas FinOps",
        ],
        "devops": [
            "Como implementar rollback automático em pipelines de CI/CD",
            "Como automatizar releases com aprovação e rollback usando GitHub Actions",
            "Como aplicar GitOps com Argo CD para manter ambientes Kubernetes sincronizados",
        ],
        "privacidade": [
            "Como verificar se seus dados vazaram em breaches conhecidos",
            "Como reduzir rastreamento entre sites usando controles de privacidade do navegador",
            "Como avaliar permissões de aplicativos e limitar coleta desnecessária de dados",
        ],
        "osint": [
            "Como mapear infraestrutura de um domínio usando ferramentas públicas",
            "Como correlacionar DNS passivo e Certificate Transparency em pesquisas OSINT",
            "Como validar imagens públicas com busca reversa e metadados verificáveis",
        ],
        "dark tech": [
            "Como identificar domínios de phishing usando registros DNS públicos e fontes independentes",
            "Como analisar sinais públicos de infraestrutura maliciosa sem interagir com sistemas de terceiros",
            "Como verificar certificados TLS suspeitos usando fontes públicas",
        ],
        "hardware": [
            "Como escolher SSD NVMe para workstations de desenvolvimento",
            "Como comparar memória RAM e armazenamento para cargas de desenvolvimento local",
            "Como monitorar temperatura e saúde de SSDs em workstations",
        ],
        "banco de dados": [
            "Como otimizar índices PostgreSQL para consultas analíticas",
            "Como analisar planos de execução no PostgreSQL usando EXPLAIN ANALYZE",
            "Como configurar backups e recuperação point-in-time no PostgreSQL",
        ],
        "infraestrutura": [
            "Como configurar failover DNS para alta disponibilidade",
            "Como monitorar disponibilidade de serviços com health checks e alertas",
            "Como planejar redundância de rede para serviços críticos",
        ],
        "ferramentas": [
            "Como automatizar relatórios de segurança com Python e APIs gratuitas",
            "Como gerar documentação de APIs automaticamente com OpenAPI",
            "Como automatizar tarefas repetitivas de infraestrutura com Python",
        ],
    }
    def normalizar_categoria(valor: str) -> str:
        sem_acentos = unicodedata.normalize("NFKD", str(valor or "").casefold())
        return "".join(
            caractere for caractere in sem_acentos
            if not unicodedata.combining(caractere)
        )

    cat_normalizada = normalizar_categoria(categoria)
    candidatos = next(
        (
            valores for chave, valores in fallbacks_por_categoria.items()
            if normalizar_categoria(chave) in cat_normalizada
        ),
        [f"Como {categoria.lower()} pode melhorar a produtividade de equipes técnicas"],
    )
    recentes = [_normalizar_texto(titulo) for titulo in (temas_recentes or []) if str(titulo).strip()]
    pontuados = []
    for candidato in candidatos:
        tokens = _normalizar_texto(candidato)
        similaridade = max(
            (_calcular_similaridade_jaccard(tokens, titulo) for titulo in recentes),
            default=0.0,
        )
        pontuados.append((similaridade, candidato))
        if similaridade < 0.30:
            return candidato
    return min(pontuados, key=lambda item: item[0])[1]
