"""
imagem_service.py — Busca de capas editoriais com licença verificável.

O serviço central consulta Openverse (incluindo 20 acervos/provedores adicionais),
Wikimedia Commons, Pexels e Pixabay. A seleção exige correspondência temática,
URL pública acessível, formato raster, licença e atribuição verificáveis.
Sem imagem aprovada, a publicação é bloqueada; não há fallback artificial.
"""

import os
import re
import random
import unicodedata
from urllib.parse import urlparse

import httpx

# ---------------------------------------------------------------------------
# Chaves de API
# ---------------------------------------------------------------------------
UNSPLASH_ACCESS_KEY = os.getenv("UNSPLASH_ACCESS_KEY")
PEXELS_API_KEY      = os.getenv("PEXELS_API_KEY")
PIXABAY_API_KEY     = os.getenv("PIXABAY_API_KEY")
# Openverse não exige chave para uso básico (requisições anônimas permitidas).

TIMEOUT = 15

# ---------------------------------------------------------------------------
# Mapeamento categoria -> query em inglês (fontes de imagem funcionam melhor
# com termos em inglês)
# ---------------------------------------------------------------------------
CATEGORIA_PARA_QUERY = {
    "inteligência artificial": "artificial intelligence technology",
    "ia": "artificial intelligence technology",
    "programação": "programming code screen",
    "desenvolvimento web": "web development coding",
    "engenharia de software": "software engineering code",
    "banco de dados": "database server technology",
    "dados": "data technology server",
    "cibersegurança": "cybersecurity technology",
    "cloud & devops": "cloud computing server",
    "carreira": "technology workspace office",
}


def _normalizar_termo_busca(texto: str) -> str:
    return unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode("ascii").casefold()


def _query_para_categoria(categoria: str) -> str:
    categoria_normalizada = _normalizar_termo_busca(categoria).replace("&", " ").strip()
    for nome, consulta in CATEGORIA_PARA_QUERY.items():
        if _normalizar_termo_busca(nome).replace("&", " ").strip() == categoria_normalizada:
            return consulta
    return "technology"


_TRADUCOES_IMAGEM_PT_EN = {
    "analisar": "analyze", "analise": "analysis",
    "investigar": "investigate", "investigacao": "investigation",
    "registro": "record", "registros": "records",
    "passivo": "passive", "passiva": "passive", "passivos": "passive", "passivas": "passive",
    "dominio": "domain", "dominios": "domains",
    "suspeito": "suspicious", "suspeitos": "suspicious",
    "seguranca": "security", "ciberseguranca": "cybersecurity",
    "dado": "data", "dados": "data", "banco": "database", "bancos": "databases",
    "nuvem": "cloud", "servidor": "server", "servidores": "servers",
    "rede": "network", "redes": "networks",
    "aprendizado": "learning", "maquina": "machine",
    "inteligencia": "intelligence", "artificial": "artificial",
    "autenticacao": "authentication", "senha": "password", "senhas": "passwords",
    "criptografia": "encryption", "vulnerabilidade": "vulnerability",
    "vulnerabilidades": "vulnerabilities", "monitoramento": "monitoring",
    "dispositivo": "device", "dispositivos": "devices",
    "computador": "computer", "computadores": "computers",
    "celular": "smartphone", "celulares": "smartphones",
    "ferramenta": "tool", "ferramentas": "tools",
    "tecnologia": "technology", "tecnologias": "technologies",
    "plataforma": "platform", "plataformas": "platforms",
    "ataque": "attack", "ataques": "attacks", "defesa": "defense",
    "protecao": "protection", "privacidade": "privacy", "acesso": "access",
    "conta": "account", "contas": "accounts", "usuario": "user", "usuarios": "users",
    "identidade": "identity", "identidades": "identities",
    "sistema": "system", "sistemas": "systems",
    "aplicativo": "application", "aplicativos": "applications",
    "programacao": "programming", "desenvolvimento": "development",
    "engenharia": "engineering", "forense": "forensic",
    "bicicleta": "bicycle", "bicicletas": "bicycles",
    "eletrico": "electric", "eletrica": "electric", "eletricos": "electric", "eletricas": "electric",
    "entrega": "delivery", "entregas": "deliveries",
    "projeto": "project", "projetos": "projects",
    "proximo": "upcoming", "proximos": "upcoming",
    "proxima": "upcoming", "proximas": "upcoming",
    "descubra": "discover", "conheca": "explore",
    "lancamento": "launch", "lancamentos": "launches",
    "anuncia": "announces", "anunciou": "announced",
    "revela": "reveals", "revelou": "revealed",
}
_FRASES_IMAGEM_PT_EN = {
    "registros dns passivos": "passive DNS records",
    "registro dns passivo": "passive DNS record",
    "dominios suspeitos": "suspicious domains",
    "ameacas ciberneticas": "cyber threats",
    "seguranca cibernetica": "cybersecurity",
}


def _traduzir_consulta_imagem(texto: str) -> str:
    """Traduz termos técnicos frequentes para ampliar resultados em bancos globais."""
    normalizado = _normalizar_termo_busca(texto)
    for frase_pt, frase_en in sorted(_FRASES_IMAGEM_PT_EN.items(), key=lambda item: len(item[0]), reverse=True):
        normalizado = re.sub(r"\b" + re.escape(frase_pt) + r"\b", frase_en.casefold(), normalizado)
    tokens = re.findall(r"[a-z0-9]+(?:[./+-][a-z0-9]+)*", normalizado)
    return " ".join(_TRADUCOES_IMAGEM_PT_EN.get(token, token) for token in tokens)


# ---------------------------------------------------------------------------
# Extração de palavras-chave a partir do título
# ---------------------------------------------------------------------------
STOPWORDS_PT = {
    "a", "as", "o", "os", "um", "uma", "uns", "umas", "de", "do", "da", "dos",
    "das", "em", "no", "na", "nos", "nas", "por", "para", "com", "sem", "sob",
    "sobre", "e", "ou", "que", "se", "é", "são", "foi", "ser", "sua", "seu",
    "suas", "seus", "ao", "aos", "à", "às", "como", "mais", "menos", "muito",
    "porque", "por que", "quando", "onde", "qual", "quais", "isso", "isto",
    "este", "esta", "esse", "essa", "num", "numa", "nenhum", "nenhuma",
    "descubra", "descobrir", "saiba", "entenda", "veja", "conheca", "conheça",
    "novo", "nova", "novos", "novas", "anuncia", "anunciam", "anunciou",
    "revela", "revelou", "lanca", "lança", "lancamento", "lançamento",
    "lancou", "lançou", "apresenta", "apresentou",
    "proximo", "proximos", "proxima", "proximas",
    "próximo", "próximos", "próxima", "próximas",
}


def _extrair_palavras_chave(titulo: str, max_palavras: int = 5) -> str:
    """Extrai as palavras mais relevantes do título (remove stopwords, artigos
    e preposições), preservando termos técnicos compostos (ex.: 'HTTP/3',
    "Node.js") e números de versão que normalmente seriam descartados por
    serem curtos demais (ex.: o "17" de "PostgreSQL 17")."""
    if not titulo:
        return ""

    tokens = re.findall(
        r"[A-Za-zçÇãÃõÕáéíóúÁÉÍÓÚâêîôûÂÊÎÔÛ0-9]+(?:[/\.][A-Za-zçÇãÃõÕáéíóúÁÉÍÓÚâêîôûÂÊÎÔÛ0-9]+)*", titulo
    )

    significativas = []
    for tok in tokens:
        tok_lower = tok.lower()

        if tok.isdigit():
            significativas.append(tok)
            continue

        if tok_lower in STOPWORDS_PT:
            continue

        if len(tok) <= 2 and "/" not in tok and "." not in tok:
            continue

        significativas.append(tok)

    if not significativas:
        return ""

    return " ".join(significativas[:max_palavras])


# ---------------------------------------------------------------------------
# Fontes de BUSCA (retornam None se não encontrarem nada ou em caso de erro)
# ---------------------------------------------------------------------------
def _buscar_no_openverse(query: str) -> dict | None:
    """
    Openverse (openverse.org) agrega imagens com licença aberta (Creative
    Commons) de várias fontes. Não exige chave para uso básico.

    CORREÇÃO v2 (2026-08-06):
    - Endpoint confirmado: https://api.openverse.org/v1/images/
    - Adicionado User-Agent para evitar bloqueios
    - Removido license_type que pode causar 404 em algumas queries
    - Adicionado fallback para endpoint alternativo se o primário falhar
    - Melhor tratamento de erro e validação da resposta
    """
    print(f'[Imagem] Buscando "{query}" no Openverse')

    headers = {
        "User-Agent": "DigitalTechBot/1.0 (https://www.digitaltech.digital/)",
        "Accept": "application/json",
    }

    # Tentativa 1: endpoint oficial com parâmetros mínimos
    try:
        resp = httpx.get(
            "https://api.openverse.org/v1/images/",
            params={
                "q": query,
                "page_size": 10,
            },
            headers=headers,
            timeout=TIMEOUT,
            follow_redirects=True,
        )
        print(f"[Imagem] Openverse resposta: {resp.status_code}")

        if resp.status_code == 200:
            dados = resp.json()
            resultados = dados.get("results", []) if isinstance(dados, dict) else []
            if resultados:
                foto = random.choice(resultados)
                return {
                    "url": foto.get("url") or foto.get("thumbnail") or foto.get("detail_url"),
                    "autor": foto.get("creator") or "Desconhecido",
                    "link": foto.get("foreign_landing_url") or foto.get("url") or "https://openverse.org",
                    "fonte": "Openverse",
                    "query": query,
                    "alt": foto.get("title") or query,
                }
            print(f"[Imagem] Openverse: nenhum resultado para '{query}'")
            return None

        elif resp.status_code == 404:
            print(f"[Imagem] Openverse 404 — tentando endpoint alternativo...")
        else:
            print(f"[Imagem] Openverse erro HTTP {resp.status_code}: {resp.text[:200]}")

    except httpx.TimeoutException:
        print(f"[Imagem] Openverse timeout para '{query}'")
    except Exception as e:
        print(f"[Imagem] Openverse falhou para '{query}': {e}")

    # Tentativa 2: endpoint alternativo (sem trailing slash, algumas APIs preferem)
    try:
        resp = httpx.get(
            "https://api.openverse.org/v1/images",
            params={"q": query, "page_size": 10},
            headers=headers,
            timeout=TIMEOUT,
            follow_redirects=True,
        )
        if resp.status_code == 200:
            dados = resp.json()
            resultados = dados.get("results", []) if isinstance(dados, dict) else []
            if resultados:
                foto = random.choice(resultados)
                return {
                    "url": foto.get("url") or foto.get("thumbnail"),
                    "autor": foto.get("creator") or "Desconhecido",
                    "link": foto.get("foreign_landing_url") or foto.get("url") or "https://openverse.org",
                    "fonte": "Openverse",
                    "query": query,
                    "alt": foto.get("title") or query,
                }
    except Exception:
        pass  # já logamos o erro acima

    return None


def _buscar_no_unsplash(query: str) -> dict | None:
    if not UNSPLASH_ACCESS_KEY:
        return None
    print(f'[Imagem] Buscando "{query}" no Unsplash')
    try:
        resp = httpx.get(
            "https://api.unsplash.com/search/photos",
            params={"query": query, "per_page": 10, "orientation": "landscape"},
            headers={"Authorization": f"Client-ID {UNSPLASH_ACCESS_KEY}"},
            timeout=TIMEOUT,
        )
        resp.raise_for_status()
        resultados = resp.json().get("results", [])
        if not resultados:
            return None
        foto = random.choice(resultados)
        return {
            "url": foto["urls"]["small"],
            "autor": foto["user"]["name"],
            "link": foto["user"]["links"]["html"],
            "fonte": "Unsplash",
            "query": query,
            "alt": foto.get("alt_description") or query,
        }
    except Exception as e:
        print(f"[Imagem] Unsplash falhou para '{query}': {e}")
        return None


def _buscar_no_pexels(query: str) -> dict | None:
    if not PEXELS_API_KEY:
        return None
    print(f'[Imagem] Buscando "{query}" no Pexels')
    try:
        resp = httpx.get(
            "https://api.pexels.com/v1/search",
            params={"query": query, "per_page": 10, "orientation": "landscape"},
            headers={"Authorization": PEXELS_API_KEY},
            timeout=TIMEOUT,
        )
        resp.raise_for_status()
        fotos = resp.json().get("photos", [])
        if not fotos:
            return None
        foto = random.choice(fotos)
        return {
            "url": foto["src"]["large"],
            "autor": foto["photographer"],
            "link": foto["photographer_url"],
            "fonte": "Pexels",
            "query": query,
            "alt": foto.get("alt") or query,
        }
    except Exception as e:
        print(f"[Imagem] Pexels falhou para '{query}': {e}")
        return None


def _buscar_no_pixabay(query: str, validador=None) -> dict | None:
    """Busca no Pixabay e escolhe o resultado com maior correspondência textual."""
    if not PIXABAY_API_KEY:
        return None
    print(f'[Imagem] Buscando "{query}" no Pixabay')
    try:
        resp = httpx.get(
            "https://pixabay.com/api/",
            params={
                "key": PIXABAY_API_KEY,
                "q": query,
                "image_type": "photo",
                "orientation": "horizontal",
                "safesearch": "true",
                "per_page": 30,
            },
            timeout=TIMEOUT,
        )
        resp.raise_for_status()
        fotos = resp.json().get("hits", [])
        from radar.images import _corresponde_ao_item, _tokens, _versao_explicita_conflitante
        termos = _tokens(query)
        candidatos = []
        for foto in fotos:
            if not isinstance(foto, dict):
                continue
            tags_texto = str(foto.get("tags") or "")
            encontrados = _tokens(tags_texto)
            corresponde, pontuacao = _corresponde_ao_item(
                termos, encontrados, query
            )
            conflito_versao = _versao_explicita_conflitante(termos, encontrados)
            if (
                (corresponde or (validador is not None and not conflito_versao))
                and foto.get("largeImageURL")
            ):
                candidatos.append((pontuacao if corresponde else 0, foto))
        candidatos_ordenados = sorted(
            candidatos, key=lambda item: item[0], reverse=True
        )
        if validador is not None:
            candidatos_ordenados = candidatos_ordenados[:8]
        for _, melhor in candidatos_ordenados:
            candidato = {
                "url": melhor["largeImageURL"],
                "autor": melhor.get("user") or "Pixabay contributor",
                "link": melhor.get("pageURL") or "https://pixabay.com/",
                "fonte": "Pixabay",
                "query": query,
                "alt": melhor.get("tags") or query,
            }
            detalhes_candidato = {
                "imagem_url": candidato["url"],
                "imagem_alt": candidato["alt"],
                "imagem_fonte": candidato["fonte"],
                "imagem_autor": candidato["autor"],
                "imagem_credito_url": candidato["link"],
                "imagem_licenca": "Pixabay Content License",
                "imagem_licenca_url": "https://pixabay.com/service/license-summary/",
            }
            if validador is None or validador(detalhes_candidato):
                candidato["imagem_validacao_visual"] = detalhes_candidato.get(
                    "imagem_validacao_visual"
                )
                candidato["imagem_validacao_status"] = detalhes_candidato.get(
                    "imagem_validacao_status"
                )
                candidato["imagem_validacao_motivo"] = detalhes_candidato.get(
                    "imagem_validacao_motivo"
                )
                return candidato
        return None
    except Exception as e:
        print(f"[Imagem] Pixabay falhou para '{query}': {type(e).__name__}")
        return None


# ---------------------------------------------------------------------------
# Extração de imagem do RSS (para NOTÍCIAS — prioridade máxima)
# ---------------------------------------------------------------------------
def _extrair_imagem_do_rss(url_fonte: str) -> dict | None:
    """
    Tenta extrair a imagem principal (og:image) da página da notícia original.
    Usado como PRIORIDADE 1 para notícias — foto real do evento/notícia.
    """
    if not url_fonte:
        return None
    print(f"[Imagem] Tentando extrair imagem da fonte: {url_fonte}")
    try:
        resp = httpx.get(url_fonte, timeout=10, follow_redirects=True)
        resp.raise_for_status()
        html = resp.text

        # Tenta og:image
        og_match = re.search(r"<meta[^>]+property=[\"']og:image[\"'][^>]+content=[\"']([^\"']+)[\"']", html, re.IGNORECASE)
        if og_match:
            img_url = og_match.group(1)
            return {
                "url": img_url,
                "autor": "Fonte original",
                "link": url_fonte,
                "fonte": "RSS (og:image)",
                "query": url_fonte,
                "alt": "Imagem da notícia original",
            }

        # Tenta twitter:image
        tw_match = re.search(r"<meta[^>]+name=[\"']twitter:image[\"'][^>]+content=[\"']([^\"']+)[\"']", html, re.IGNORECASE)
        if tw_match:
            img_url = tw_match.group(1)
            return {
                "url": img_url,
                "autor": "Fonte original",
                "link": url_fonte,
                "fonte": "RSS (twitter:image)",
                "query": url_fonte,
                "alt": "Imagem da notícia original",
            }

        # Tenta primeira imagem grande no corpo do artigo
        img_match = re.search(r"<img[^>]+src=[\"'](https?://[^\"']+)[\"'][^>]*>", html, re.IGNORECASE)
        if img_match:
            img_url = img_match.group(1)
            # Evita ícones e imagens pequenas
            if any(x in img_url.lower() for x in ["icon", "logo", "avatar", "button"]):
                return None
            return {
                "url": img_url,
                "autor": "Fonte original",
                "link": url_fonte,
                "fonte": "RSS (imagem no corpo)",
                "query": url_fonte,
                "alt": "Imagem da notícia original",
            }

        return None
    except Exception as e:
        print(f"[Imagem] Falha ao extrair imagem de {url_fonte}: {e}")
        return None


# ---------------------------------------------------------------------------
# Padronização
# ---------------------------------------------------------------------------
def _padronizar(resultado: dict) -> dict:
    return {
        "imagem_url": resultado.get("url"),
        "imagem_fonte": resultado.get("fonte"),
        "imagem_query": resultado.get("query"),
        "imagem_alt": resultado.get("alt"),
        "imagem_autor": resultado.get("autor"),
        "imagem_link": resultado.get("link"),
    }


def _montar_queries(titulo: str, tema: str | None, categoria: str | None = None) -> list[str]:
    """Prioriza a combinação do assunto com os termos concretos do resumo."""
    candidatos = []
    kw_titulo = _extrair_palavras_chave(titulo, max_palavras=8)
    kw_tema = _extrair_palavras_chave(tema or "", max_palavras=8)
    kw_titulo_en = _traduzir_consulta_imagem(kw_titulo)
    kw_tema_en = _traduzir_consulta_imagem(kw_tema)
    kw_categoria_en = _query_para_categoria(categoria or "")
    # Fontes globais como Openverse e Pexels retornam resultados melhores em
    # inglês. As consultas originais em português permanecem como fallback.
    if kw_tema_en and kw_categoria_en:
        candidatos.append(f"{kw_tema_en} {kw_categoria_en}"[:240])
    if kw_titulo_en and kw_categoria_en:
        candidatos.append(f"{kw_titulo_en} {kw_categoria_en}"[:240])
    if kw_tema_en:
        candidatos.append(kw_tema_en)
    if kw_tema:
        candidatos.append(kw_tema)
    if kw_titulo:
        candidatos.append(kw_titulo)
    if kw_titulo_en:
        candidatos.append(kw_titulo_en)
    vistos, queries = set(), []
    for consulta in candidatos:
        chave = consulta.casefold()
        if consulta and chave not in vistos:
            vistos.add(chave)
            queries.append(consulta)
    return queries


def _fonte_imagem_para_coluna(fonte: str, licenca: str) -> str:
    """Resume a origem/licença para caber em artigos.imagem_fonte VARCHAR(50)."""
    fonte_texto = str(fonte or "").strip()
    licenca_texto = str(licenca or "").strip()
    normalizada = fonte_texto.casefold()

    if "pexels" in normalizada:
        base = "Pexels"
        licenca_curta = "Pexels License"
    elif "pixabay" in normalizada:
        base = "Pixabay"
        licenca_curta = "Content License"
    elif "wikimedia commons" in normalizada:
        base = "Wikimedia Commons"
        licenca_curta = "CC0" if "cc0" in licenca_texto.casefold() else "CC BY" if "by" in licenca_texto.casefold() else licenca_texto
    elif "openverse" in normalizada:
        match = re.search(r"acervo\s+([^\s)]+)", fonte_texto, flags=re.IGNORECASE)
        base = f"Openverse: {match.group(1)}" if match else "Openverse"
        licenca_curta = "CC0" if "cc0" in licenca_texto.casefold() else "CC BY" if "by" in licenca_texto.casefold() else licenca_texto
    else:
        base = fonte_texto[:30] or "Banco de imagens"
        licenca_curta = licenca_texto[:16]

    resultado = f"{base} — {licenca_curta}".strip(" —")
    return resultado[:50]


def buscar_imagem_capa(
    titulo: str = "",
    tema: str | None = None,
    categoria: str | None = None,
    validador=None,
) -> dict | None:
    """Busca imagem específica com licença e atribuição verificáveis.

    Usa o mesmo validador de Openverse/Wikimedia Commons do Radar Tech.
    Se não houver correspondência licenciada, retorna None; não inventa
    imagem, autor, licença nem usa fundo genérico gerado por IA.
    """
    titulo = " ".join(str(titulo or "").split())
    # Combina título e tema: o assunto visual pode estar explicado no resumo,
    # mesmo quando o título editorial usa uma formulação abstrata.
    nome = _extrair_palavras_chave(f"{titulo} {tema or ''}", max_palavras=8) or titulo
    if not nome:
        return None

    from radar.images import RadarImageError, buscar_imagem_item

    for consulta in _montar_queries(titulo, tema, categoria)[:4]:
        try:
            imagem = buscar_imagem_item(nome=nome, consulta=consulta, validador=validador)
        except RadarImageError as erro:
            print(f"[Imagem] Sem correspondência licenciada para '{consulta}': {erro}")
            continue
        licenca = imagem.get("imagem_licenca") or "licença aberta não identificada"
        licenca_url = str(imagem.get("imagem_licenca_url") or "").strip()
        autor = str(imagem.get("imagem_autor") or "").strip()
        credito = str(imagem.get("imagem_credito_url") or "").strip()
        licenca_normalizada = str(licenca).casefold()
        sem_atribuicao_obrigatoria = any(
            marcador in licenca_normalizada for marcador in ("cc0", "pdm", "public domain", "domínio público")
        )
        autor_indefinido = autor.casefold() in {
            "", "autor não informado", "autor nao informado", "unknown",
            "unknown author", "unknown creator", "not stated", "not provided",
            "not available", "not specified", "anonymous", "no author", "n/a",
        }
        credito_generico = False
        licenca_generica = False
        try:
            credito_generico = urlparse(credito).hostname in {"openverse.org", "www.openverse.org"}
            licenca_generica = (
                urlparse(licenca_url).hostname in {"creativecommons.org", "www.creativecommons.org"}
                and urlparse(licenca_url).path.strip("/") == "licenses"
            )
        except ValueError:
            pass
        if (
            not credito
            or not licenca_url
            or licenca_generica
            or (not sem_atribuicao_obrigatoria and (autor_indefinido or credito_generico))
        ):
            print(
                f"[Imagem] Resultado sem atribuição/licença específica verificável "
                f"para '{consulta}'; descartado."
            )
            continue
        autor_publicado = (
            "Sem atribuição exigida (CC0/PDM)"
            if sem_atribuicao_obrigatoria and autor_indefinido
            else autor or "Sem atribuição exigida (CC0/PDM)"
        )
        fonte_detalhe = (
            f"{imagem.get('imagem_fonte', 'Openverse/Wikimedia Commons')} — "
            f"licença {licenca} ({licenca_url})"
        )
        return {
            "imagem_url": imagem["imagem_url"],
            "imagem_fonte": _fonte_imagem_para_coluna(
                str(imagem.get("imagem_fonte") or "Openverse/Wikimedia Commons"),
                str(licenca),
            ),
            "imagem_fonte_detalhe": fonte_detalhe,
            "imagem_query": str(consulta)[:255],
            "imagem_alt": str(imagem.get("imagem_alt") or titulo)[:255],
            "imagem_autor": autor_publicado,
            "imagem_link": credito,
            "imagem_validacao_visual": imagem.get("imagem_validacao_visual"),
            "imagem_validacao_status": imagem.get("imagem_validacao_status"),
            "imagem_validacao_motivo": imagem.get("imagem_validacao_motivo"),
            "imagem_licenca": licenca,
            "imagem_licenca_url": licenca_url,
            "imagem_credito_url": credito,
            "imagem_largura": imagem.get("imagem_largura"),
            "imagem_altura": imagem.get("imagem_altura"),
        }
    # Pixabay é uma fonte adicional já configurada; baixa e armazena a imagem
    # no repositório porque a URL temporária do provedor não deve ser hotlink permanente.
    pixabay = None
    for consulta_pixabay in _montar_queries(titulo, tema, categoria)[:4]:
        pixabay = _buscar_no_pixabay(consulta_pixabay, validador=validador)
        if pixabay and pixabay.get("url"):
            break
    if pixabay and pixabay.get("url"):
        return {
            "imagem_url": pixabay["url"],
            "imagem_fonte": _fonte_imagem_para_coluna("Pixabay", "Pixabay Content License"),
            "imagem_fonte_detalhe": "Pixabay — Pixabay Content License (https://pixabay.com/service/license-summary/)",
            "imagem_query": str(pixabay.get("query") or nome)[:255],
            "imagem_alt": str(pixabay.get("alt") or titulo)[:255],
            "imagem_autor": pixabay.get("autor") or "Pixabay contributor",
            "imagem_link": pixabay.get("link") or "https://pixabay.com/",
            "imagem_licenca": "Pixabay Content License",
            "imagem_licenca_url": "https://pixabay.com/service/license-summary/",
            "imagem_credito_url": pixabay.get("link") or "https://pixabay.com/",
            "imagem_validacao_visual": pixabay.get("imagem_validacao_visual"),
            "imagem_validacao_status": pixabay.get("imagem_validacao_status"),
            "imagem_validacao_motivo": pixabay.get("imagem_validacao_motivo"),
        }

    print(f"[Imagem] Nenhuma imagem específica com licença verificável para '{titulo}'.")
    return None


# ---------------------------------------------------------------------------
# Função pública — NOTÍCIAS (com URL da fonte RSS)
# ---------------------------------------------------------------------------
def buscar_imagem_noticia(
    titulo: str = "",
    tema: str | None = None,
    categoria: str | None = None,
    url_fonte: str | None = None,
) -> dict | None:
    """Busca imagem com licença aberta verificável; não reutiliza OG de terceiros.

    A URL da notícia não comprova direitos de republicação. Se não houver
    imagem específica licenciada, a notícia deve seguir sem imagem.
    """
    return buscar_imagem_capa(titulo=titulo, tema=tema, categoria=categoria)
