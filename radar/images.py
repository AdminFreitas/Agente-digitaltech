"""Imagens editoriais do Radar Tech, com busca específica por item visual.

Este módulo fornece a busca central de imagens editoriais usada pelo Radar Tech, Artigos e Notícias. Consulta Openverse (incluindo 20 fontes adicionais), Wikimedia Commons e Pexels. Cada imagem exige validação de relevância, acessibilidade, formato e licença; quando nenhum banco retorna imagem aprovada, a publicação é bloqueada, sem geração artificial.
"""
from __future__ import annotations

import hashlib
import math
import os
import re
import time
import unicodedata
from typing import Any
from urllib.parse import urljoin, urlsplit

import requests

OPENVERSE_API = "https://api.openverse.org/v1/images/"
OPENVERSE_STATS_API = "https://api.openverse.org/v1/images/stats/"
FONTES_IMAGEM_ADICIONAIS = (
    ("Animal Diversity Web", "animaldiversity.org"),
    ("Biodiversity Heritage Library", "biodiversitylibrary.org"),
    ("Brooklyn Museum", "brooklynmuseum.org"),
    ("Cleveland Museum of Art", "clevelandart.org"),
    ("Digitalt Museum", "digitaltmuseum.no"),
    ("Europeana", "europeana.eu"),
    ("Smithsonian National Portrait Gallery", "npg.si.edu"),
    ("Smithsonian National Postal Museum", "postalmuseum.si.edu"),
    ("Smithsonian National Zoo", "nationalzoo.si.edu"),
    ("Smithsonian American Art Museum", "americanart.si.edu"),
    ("Smithsonian Gardens", "gardens.si.edu"),
    ("Smithsonian Libraries", "library.si.edu"),
    ("SpaceX", "spacex.com"),
    ("StockSnap", "stocksnap.io"),
    ("SVG Silh", "svgsilh.com"),
    ("Thingiverse", "thingiverse.com"),
    ("Wellcome Collection", "wellcomecollection.org"),
    ("WOCinTech Chat", "wocintechchat.com"),
    ("World Register of Marine Species", "marinespecies.org"),
    ("WP Photo Directory", "wordpress.org"),
)
_OPENVERSE_SOURCES_CACHE: str | None = None
_OPENVERSE_SOURCES_EXPIRES_AT = 0.0
TIMEOUT = 12
MAX_VISUAL_ITEMS = 8
USER_AGENT = "DigitalTechRadar/1.3 (https://digitaltech.digital/contato; digitaltech.digital@zohomail.com)"
OPENVERSE_CLIENT_ID = os.getenv("OPENVERSE_CLIENT_ID", "").strip()
OPENVERSE_CLIENT_SECRET = os.getenv("OPENVERSE_CLIENT_SECRET", "").strip()
_OPENVERSE_TOKEN = None
_OPENVERSE_TOKEN_EXPIRES_AT = 0.0
_OPENVERSE_COOLDOWN_UNTIL = 0.0
_OPENVERSE_COOLDOWN_REASON = ""
LICENCAS_PERMITIDAS = {"cc0", "pdm", "by"}
STOPWORDS = {
    "de", "da", "do", "das", "dos", "e", "com", "para", "modelo",
    "celular", "smartphone", "produto", "foto", "imagem", "oficial",
    "the", "and", "for", "with", "photo", "image",
}


class RadarImageError(ValueError):
    """Imagem específica não encontrada ou não validável."""


def _normalizar_texto(value: str) -> str:
    texto = unicodedata.normalize("NFKD", str(value or ""))
    return "".join(char for char in texto if not unicodedata.combining(char)).casefold()


def _tokens(value: str) -> set[str]:
    texto = _normalizar_texto(value)
    # Separa letras e números em identificadores como Pi5, S26 e iPhone16.
    texto = re.sub(r"([a-z])([0-9])", r"\1 \2", texto)
    texto = re.sub(r"([0-9])([a-z])", r"\1 \2", texto)
    return {
        token
        for token in re.findall(r"[\w]+", texto, flags=re.UNICODE)
        if (len(token) > 1 or token.isdigit()) and token not in STOPWORDS
    }


# Canonicalização leve de termos técnicos em pt-BR/inglês. Mantém o texto
# original para auditoria, mas compara conceitos equivalentes sem exigir
# correspondência literal de cada palavra do título.
_CANONICAL_VISUAL_TOKENS = {
    "ia": "ai", "artificial": "ai", "intelligence": "ai",
    "inteligencia": "ai", "ai": "ai",
    "ciberseguranca": "cybersecurity", "cyber": "cybersecurity",
    "cybersecurity": "cybersecurity", "seguranca": "cybersecurity",
    "security": "cybersecurity",
    "programacao": "programming", "programming": "programming",
    "coding": "programming", "code": "programming",
    "banco": "database", "database": "database", "databases": "database",
    "postgresql": "database", "mysql": "database", "sqlite": "database",
    "mongodb": "database",
    "rede": "network", "network": "network",
    "nuvem": "cloud", "cloud": "cloud",
    "servidor": "server", "server": "server",
    "agentes": "agent", "agents": "agent", "agent": "agent",
    "aplicativo": "app", "application": "app", "app": "app",
    "computador": "computer", "laptop": "computer", "notebook": "computer",
    "smartphone": "phone", "celular": "phone", "phone": "phone",
    "maquina": "machine", "machine": "machine",
    "aprendizado": "learning", "aprendizagem": "learning",
    "learning": "learning",
    "vulnerabilidade": "vulnerability", "vulnerability": "vulnerability",
    "analisar": "analysis", "analise": "analysis", "analysis": "analysis", "analyze": "analysis",
    "investigar": "investigate", "investigate": "investigate", "investigation": "investigate",
    "registro": "logs", "registros": "logs", "record": "logs",
    "records": "logs", "log": "logs", "logs": "logs",
    "passivo": "passive", "passiva": "passive", "passivos": "passive",
    "passivas": "passive", "passive": "passive",
    "dns": "network", "domain": "domain", "domains": "domain",
    "dominio": "domain", "dominios": "domain",
    "suspeito": "suspicious", "suspeitos": "suspicious",
    "suspicious": "suspicious",
}
_GENERIC_VISUAL_TOKENS = {"technology", "technologies", "tech", "digital", "online", "photo", "image", "picture"}


def _tokens_canonicos(tokens: set[str]) -> set[str]:
    return {
        _CANONICAL_VISUAL_TOKENS.get(token, token)
        for token in tokens
        if token not in _GENERIC_VISUAL_TOKENS and not token.isdigit()
    }


def _versao_explicita_conflitante(tokens: set[str], encontrados: set[str]) -> bool:
    """Impede que a validação visual substitua um identificador de versão conflitante."""
    alvo = {token for token in tokens if token.isdigit()}
    visto = {token for token in encontrados if token.isdigit()}
    return bool(alvo and visto and not alvo.intersection(visto))


def _corresponde_ao_item(
    tokens: set[str],
    encontrados: set[str],
    consulta_contexto: str = "",
) -> tuple[bool, int]:
    """Exige o nome do item e, quando indicado, contexto visual compatível."""
    if not tokens:
        return False, 0
    # Se os metadados declaram explicitamente outra versão/modelo, não usar
    # a imagem. Se não declaram versão alguma, a ausência do número não reprova.
    identificadores = {token for token in tokens if token.isdigit()}
    identificadores_encontrados = {token for token in encontrados if token.isdigit()}
    if identificadores and identificadores_encontrados and not identificadores.intersection(identificadores_encontrados):
        return False, 0
    contexto = _tokens(consulta_contexto)
    # Prompt injection é um conceito de segurança de agentes de IA; bancos de
    # imagens raramente usam essa expressão literal nos metadados. Aceita sinais
    # visuais equivalentes, mas exige contexto de segurança + IA/tecnologia.
    if {"prompt", "injection"}.issubset(tokens):
        sinais_ia = {"ai", "ia", "artificial", "intelligence", "agent", "agents", "robot", "machine"}
        sinais_seguranca = {
            "security", "cybersecurity", "cyber", "secure", "protection",
            "shield", "lock", "privacy", "hacker", "attack", "malware", "firewall",
        }
        sinais_tecnicos = {
            "computer", "laptop", "screen", "code", "software", "browser",
            "network", "digital", "server", "technology", "data",
        }
        ia_encontrada = sinais_ia.intersection(encontrados)
        seguranca_encontrada = sinais_seguranca.intersection(encontrados)
        tecnologia_encontrada = sinais_tecnicos.intersection(encontrados)
        if seguranca_encontrada and (ia_encontrada or tecnologia_encontrada):
            correspondencias = ia_encontrada | seguranca_encontrada | tecnologia_encontrada
            return True, len(correspondencias)
    # Temas de tecnologia com vocabulário visual diferente do título editorial.
    # Cada regra exige sinais semânticos concretos; não libera fotografias genéricas.
    if "starlink" in tokens or "spacex" in tokens:
        sinais_satellite = {"starlink", "spacex", "satellite", "dish", "antenna", "internet"}
        if (
            "starlink" in encontrados
            or "spacex" in encontrados
            or {"satellite", "dish"}.issubset(encontrados)
            or {"satellite", "internet"}.issubset(encontrados)
        ):
            return True, len(sinais_satellite.intersection(encontrados))
    if "rivian" in tokens:
        sinais_mobilidade = {"rivian", "electric", "vehicle", "truck", "bike", "bicycle", "delivery", "amazon"}
        busca_bicicleta = bool({"bike", "bicycle", "bicicleta", "bicicletas", "ebike", "e-bike"}.intersection(contexto))
        sinais_bicicleta = {"bike", "bicycle", "bicycles", "ebike", "electric", "cargo", "delivery"}
        if busca_bicicleta:
            if (
                "bicycle" in encontrados
                or "bicycles" in encontrados
                or "ebike" in encontrados
                or "bike" in encontrados
                or {"electric", "cargo", "bike"}.issubset(encontrados)
            ):
                return True, len(sinais_bicicleta.intersection(encontrados))
            return False, 0
        if (
            "rivian" in encontrados
            or ("electric" in encontrados and sinais_mobilidade.intersection(encontrados & {"vehicle", "truck", "bike", "bicycle", "delivery"}))
        ):
            return True, len(sinais_mobilidade.intersection(encontrados))
    if any(token.startswith("twitterwebviewer") for token in tokens) or {"twitter", "viewer"}.issubset(tokens):
        sinais_social = {
            "twitter", "social", "media", "logo", "platform", "network",
            "bird", "phone", "smartphone", "app", "browser", "screen", "website",
        }
        if (
            ("twitter" in encontrados and sinais_social.intersection(encontrados - {"twitter"}))
            or (
                {"social", "media"}.issubset(encontrados)
                and sinais_social.intersection(encontrados & {"phone", "smartphone", "app", "platform", "browser", "screen", "website"})
            )
        ):
            return True, len(sinais_social.intersection(encontrados))
    if ({"gerador", "senhas"}.issubset(tokens) or {"password", "generator"}.issubset(tokens)):
        sinais_senha = {"password", "senha", "security", "privacy", "lock", "browser", "computer", "keyboard", "encryption"}
        if sinais_senha.intersection(encontrados) and (
            {"lock", "browser", "computer", "keyboard", "encryption"}.intersection(encontrados)
        ):
            return True, len(sinais_senha.intersection(encontrados))
    if any(token in tokens for token in {"agi64", "c64", "commodore", "sierra"}):
        sinais_retro = {"commodore", "c64", "retro", "computer", "game", "gaming", "sierra", "adventure"}
        if (
            "commodore" in encontrados
            or "c64" in encontrados
            or {"retro", "computer", "game"}.issubset(encontrados)
        ):
            return True, len(sinais_retro.intersection(encontrados))
    if {"cartazes", "design"}.issubset(tokens) or {"poster", "design"}.issubset(tokens):
        sinais_poster = {"poster", "posters", "design", "graphic", "art", "event", "ai", "artificial", "intelligence"}
        if (
            {"poster", "design"}.issubset(encontrados)
            or ({"artificial", "intelligence"}.issubset(encontrados) and sinais_poster.intersection(encontrados & {"poster", "posters", "design", "graphic", "art", "event"}))
            or ("ai" in encontrados and sinais_poster.intersection(encontrados & {"poster", "posters", "design", "graphic", "art", "event"}))
        ):
            return True, len(sinais_poster.intersection(encontrados))
    if "openai" in tokens or any(token.startswith("gpt") for token in tokens):
        sinais_modelo = {
            "openai", "gpt", "artificial", "intelligence", "ai", "chatbot",
            "computer", "robot", "multimodal", "brain", "network", "model", "technology",
        }
        sinais_visuais_ia = {"chatbot", "computer", "robot", "multimodal", "brain", "network", "model", "technology"}
        if (
            "openai" in encontrados
            or any(token.startswith("gpt") for token in encontrados)
            or (
                {"artificial", "intelligence"}.issubset(encontrados)
                and sinais_visuais_ia.intersection(encontrados)
            )
            or ("ai" in encontrados and sinais_visuais_ia.intersection(encontrados))
        ):
            return True, len(sinais_modelo.intersection(encontrados))
    # Nome de ferramenta pouco conhecido pode não aparecer no catálogo de imagens.
    # Para pesquisa de canal lateral de GPU, exige ao menos dois sinais técnicos
    # coincidentes; uma foto genérica de placa de vídeo não é suficiente.
    if len(tokens) == 1 and {"gpu", "side", "channel"}.issubset(contexto) and {"attack", "exploit"}.intersection(contexto):
        sinais_gpu = {"gpu", "side", "channel", "attack", "browser", "exploit"}
        correspondencias_gpu = sinais_gpu.intersection(encontrados)
        if len(correspondencias_gpu) >= 2:
            return True, len(correspondencias_gpu)
    # Números de versão são um sinal de precisão, não uma exigência absoluta:
    # bancos de imagens raramente incluem "17", "5" etc. em título/alt.
    # Se o candidato declarar outra versão numérica, porém, ele é descartado.
    alvo_semantico = _tokens_canonicos(tokens)
    encontrado_semantico = _tokens_canonicos(encontrados)
    if not alvo_semantico:
        return False, 0
    cobertura = len(alvo_semantico.intersection(encontrado_semantico))
    # Títulos editoriais podem ser longos, enquanto bancos de imagens usam
    # tags curtas. Exige ao menos dois conceitos relevantes; em títulos longos,
    # usa 35% dos conceitos, sem o antigo corte literal de 75%.
    minimo = (
        1 if len(alvo_semantico) <= 2
        else 2 if len(alvo_semantico) <= 5
        else max(2, math.floor(len(alvo_semantico) * 0.35))
    )
    if cobertura < minimo:
        return False, cobertura

    termos_contextuais = contexto & {
        "software", "interface", "app", "application", "dashboard",
        "editor", "design", "graphic", "screenshot", "screen", "ui",
        "code", "framework", "library", "api", "sdk", "board",
        "chip", "hardware", "development", "robot", "robotics",
        "sensor", "camera", "phone", "smartphone", "tablet",
        "computer", "laptop", "monitor", "device",
    }
    encontrados_contextuais = _tokens_canonicos(encontrados)
    contexto_canonico = _tokens_canonicos(termos_contextuais)
    contexto_compativel = bool(contexto_canonico.intersection(encontrados_contextuais))
    # Uma interface de software pode ser representada por tela, computador
    # ou smartphone; não exige que a descrição use a mesma palavra do prompt.
    if not contexto_compativel and termos_contextuais.intersection({"software", "interface", "app", "application", "dashboard", "ui"}):
        contexto_compativel = bool(encontrados_contextuais.intersection({"computer", "phone", "screen", "app"}))
    if "logo" in contexto:
        if "logo" not in encontrados and not contexto_compativel:
            return False, cobertura
    elif termos_contextuais and not contexto_compativel:
        return False, cobertura
    return True, cobertura


def _https_publica(value: Any) -> str | None:
    if not isinstance(value, str) or len(value) > 4096:
        return None
    try:
        parsed = urlsplit(value.strip())
        if parsed.scheme.lower() != "https" or not parsed.hostname:
            return None
        if parsed.username or parsed.password or parsed.port not in (None, 443):
            return None
    except ValueError:
        return None
    return value.strip()


def _licenca_commons(value: Any) -> str | None:
    texto = _normalizar_texto(str(value or ""))
    if "noncommercial" in texto or "-nc" in texto:
        return None
    if "cc0" in texto or "public domain" in texto or texto in {"pdm", "pd"}:
        return "cc0" if "cc0" in texto else "pdm"
    if "by-sa" in texto or "attribution share alike" in texto:
        return "by-sa"
    if "by-nd" in texto or "attribution no derivatives" in texto:
        return "by-nd"
    if "cc by" in texto or texto.startswith("by "):
        return "by"
    return None


def _texto_metadata(value: Any) -> str:
    bruto = str(value or "")
    bruto = re.sub(r"<[^>]+>", " ", bruto)
    return " ".join(unicodedata.normalize("NFKC", bruto).split())


def _buscar_imagem_commons(
    nome: str,
    consultas: list[str],
    http_get=requests.get,
    consulta_contexto: str = "",
    validador=None,
    validar_url: bool = True,
) -> dict[str, str] | None:
    """Fallback gratuito do Wikimedia Commons, com licença e crédito explícitos."""
    tokens = _tokens(nome)
    avaliados_visualmente = 0
    for termo in consultas:
        try:
            response = http_get(
                "https://commons.wikimedia.org/w/api.php",
                params={
                    "action": "query",
                    "format": "json",
                    "maxlag": 5,
                    "generator": "search",
                    "gsrsearch": termo,
                    "gsrnamespace": 6,
                    "gsrlimit": 40,
                    "prop": "imageinfo",
                    "iiprop": "url|size|mime|extmetadata",
                    "iiurlwidth": 1200,
                },
                headers={"Accept": "application/json", "User-Agent": USER_AGENT},
                timeout=TIMEOUT,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            print(
                f"[Radar Images] Wikimedia Commons falhou | consulta={termo[:100]} | "
                f"erro={type(exc).__name__}: {str(exc)[:180]}",
                flush=True,
            )
            continue

        pages = payload.get("query", {}).get("pages", {}) if isinstance(payload, dict) else {}
        if not pages:
            print(
                f"[Radar Images] Wikimedia Commons sem resultados | consulta={termo[:100]}",
                flush=True,
            )
        for page in pages.values() if isinstance(pages, dict) else []:
            if validador is not None and avaliados_visualmente >= 8:
                return None
            if not isinstance(page, dict):
                continue
            info_list = page.get("imageinfo") or []
            if not info_list or not isinstance(info_list[0], dict):
                continue
            info = info_list[0]
            largura, altura = int(info.get("width") or 0), int(info.get("height") or 0)
            if min(largura, altura) < 320:
                continue
            mime = str(info.get("mime") or "").lower()
            if mime and not mime.startswith("image/"):
                continue
            metadata = info.get("extmetadata") or {}
            titulo = _texto_metadata(page.get("title", "").removeprefix("File:"))
            descricao = _texto_metadata(
                (metadata.get("ImageDescription") or {}).get("value")
                or (metadata.get("ObjectName") or {}).get("value")
                or ""
            )
            encontrados = _tokens(titulo + " " + descricao)
            corresponde, _ = _corresponde_ao_item(tokens, encontrados, consulta_contexto)
            if not corresponde and (
                validador is None or _versao_explicita_conflitante(tokens, encontrados)
            ):
                continue

            licenca = _licenca_commons((metadata.get("LicenseShortName") or {}).get("value"))
            if licenca not in LICENCAS_PERMITIDAS:
                continue
            image_url = _https_publica(info.get("thumburl") or info.get("url"))
            if not image_url:
                continue
            credito_url = _https_publica(info.get("descriptionurl"))
            licenca_url = _https_publica((metadata.get("LicenseUrl") or {}).get("value"))
            autor = _texto_metadata((metadata.get("Artist") or {}).get("value")) or "Autor não informado"
            candidato = {
                "produto": nome,
                "nome": nome,
                "consulta": consulta_contexto,
                "imagem_url": image_url,
                "imagem_alt": (descricao or titulo or nome)[:300],
                "imagem_fonte": "Wikimedia Commons",
                "imagem_autor": autor[:180],
                "imagem_credito_url": credito_url or "https://commons.wikimedia.org/",
                "imagem_licenca": licenca,
                "imagem_licenca_url": licenca_url or "https://creativecommons.org/licenses/",
                "imagem_largura": str(largura),
                "imagem_altura": str(altura),
                "imagem_validacao_status": (
                    "pendente_validacao_visual" if validador is not None and not corresponde else "aprovada"
                ),
                "imagem_validacao_motivo": (
                    "metadados_sem_correspondencia; exige_validacao_visual_CLIP"
                    if validador is not None and not corresponde
                    else "correspondencia_semantica; HTTPS; formato_raster; dimensoes_minimas; licenca_permitida"
                ),
            }
            # Confirma a URL antes de baixar a imagem completa no validador.
            if validar_url and not _validar_url_imagem(image_url):
                continue
            if validador is not None:
                avaliados_visualmente += 1
            if validador is None or validador(candidato):
                return candidato
    return None



def _openverse_headers(usar_oauth: bool = True) -> dict[str, str]:
    """Usa OAuth2 opcional; sem credenciais ou após rejeição usa acesso anônimo."""
    global _OPENVERSE_TOKEN, _OPENVERSE_TOKEN_EXPIRES_AT
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    if not usar_oauth or not (OPENVERSE_CLIENT_ID and OPENVERSE_CLIENT_SECRET):
        return headers
    if _OPENVERSE_TOKEN and time.time() < _OPENVERSE_TOKEN_EXPIRES_AT - 60:
        headers["Authorization"] = f"Bearer {_OPENVERSE_TOKEN}"
        return headers
    try:
        response = requests.post(
            "https://api.openverse.org/v1/auth_tokens/token/",
            data={"grant_type": "client_credentials", "client_id": OPENVERSE_CLIENT_ID,
                  "client_secret": OPENVERSE_CLIENT_SECRET},
            headers={"Accept": "application/json", "User-Agent": USER_AGENT},
            timeout=TIMEOUT,
        )
        response.raise_for_status()
        payload = response.json()
        token = payload.get("access_token") if isinstance(payload, dict) else None
        if not token:
            raise ValueError("openverse_token_ausente")
        _OPENVERSE_TOKEN = str(token)
        _OPENVERSE_TOKEN_EXPIRES_AT = time.time() + max(300, int(payload.get("expires_in", 36000)))
        headers["Authorization"] = f"Bearer {_OPENVERSE_TOKEN}"
    except Exception as exc:
        print(f"[Radar Images] OAuth Openverse indisponível | tipo={type(exc).__name__}", flush=True)
    return headers



def _assinatura_de_imagem(conteudo: bytes) -> bool:
    """Reconhece assinaturas comuns; a decodificação completa é feita pelo Pillow."""
    if not conteudo:
        return False
    return (
        conteudo.startswith(b"\xff\xd8\xff")
        or conteudo.startswith(b"\x89PNG\r\n\x1a\n")
        or conteudo.startswith((b"GIF87a", b"GIF89a"))
        or conteudo.startswith(b"BM")
        or (conteudo.startswith(b"RIFF") and conteudo[8:12] == b"WEBP")
        or (len(conteudo) >= 12 and conteudo[4:8] == b"ftyp" and conteudo[8:12] in {b"avif", b"avis"})
        or conteudo.startswith((b"II*\x00", b"MM\x00*"))
    )


def _validar_url_imagem(url: str) -> bool:
    """Tenta GET direto; HEAD bloqueado por CDN não significa imagem inválida.

    A URL e cada redirecionamento continuam sujeitos à validação anti-SSRF.
    O MIME é uma pista: quando ausente/genérico, a assinatura binária decide.
    A integridade completa será confirmada posteriormente pelo Pillow.
    """
    try:
        from services.source_extractor import _validar_url_publica
        atual = url
        for _ in range(5):
            if not _https_publica(atual):
                return False
            _validar_url_publica(atual)
            response = requests.get(
                atual,
                headers={"User-Agent": USER_AGENT, "Accept": "image/avif,image/webp,image/*,*/*;q=0.8"},
                allow_redirects=False,
                stream=True,
                timeout=TIMEOUT,
            )
            if response.status_code in {301, 302, 303, 307, 308}:
                destino = response.headers.get("Location")
                response.close()
                if not destino:
                    return False
                atual = urljoin(atual, destino)
                continue
            if response.status_code not in {200, 206}:
                response.close()
                return False
            tipo = str(response.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            primeiro_bloco = b""
            for bloco in response.iter_content(chunk_size=64):
                if bloco:
                    primeiro_bloco = bloco[:64]
                    break
            response.close()
            if tipo.startswith("image/"):
                return True
            if tipo in {"", "application/octet-stream", "binary/octet-stream"}:
                return _assinatura_de_imagem(primeiro_bloco)
            return False
        return False
    except Exception as erro:
        print(
            f"[Radar Images] Falha ao acessar imagem; candidata será reavaliada por outra URL/provedor | "
            f"tipo={type(erro).__name__}",
            flush=True,
        )
        return False


def _buscar_imagem_pexels(nome: str, consultas: list[str], validar_url: bool = True, consulta_contexto: str = "", validador=None) -> dict[str, str] | None:
    """Fallback Pexels: tenta variantes de URL e registra o motivo dos descartes."""
    api_key = os.getenv("PEXELS_API_KEY", "").strip()
    if not api_key:
        print("[Radar Images] Pexels ignorado: PEXELS_API_KEY não configurada.", flush=True)
        return None
    tokens = _tokens(nome)
    for termo in consultas:
        try:
            response = requests.get(
                "https://api.pexels.com/v1/search",
                params={"query": termo, "per_page": 30, "orientation": "landscape"},
                headers={"Authorization": api_key, "User-Agent": USER_AGENT},
                timeout=TIMEOUT,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            print(f"[Radar Images] Pexels indisponível | consulta={termo[:100]} | tipo={type(exc).__name__}", flush=True)
            continue
        fotos = payload.get("photos") or [] if isinstance(payload, dict) else []
        if not fotos:
            print(f"[Radar Images] Pexels sem resultados | consulta={termo[:100]}", flush=True)
            continue
        sem_relevancia = 0
        sem_url_valida = 0
        avaliados_visualmente = 0
        for photo in fotos:
            if validador is not None and avaliados_visualmente >= 8:
                break
            if not isinstance(photo, dict):
                continue
            alt = str(photo.get("alt") or "").strip()
            encontrados = _tokens(alt)
            corresponde, _ = _corresponde_ao_item(tokens, encontrados, consulta_contexto)
            if not corresponde:
                sem_relevancia += 1
                if validador is None or _versao_explicita_conflitante(tokens, encontrados):
                    continue
            src = photo.get("src") or {}
            largura, altura = int(photo.get("width") or 0), int(photo.get("height") or 0)
            if min(largura, altura) < 320:
                sem_url_valida += 1
                continue
            urls = list(dict.fromkeys(
                _https_publica(src.get(chave))
                for chave in ("large2x", "large", "original")
                if _https_publica(src.get(chave))
            ))
            for url in urls:
                if validar_url and not _validar_url_imagem(url):
                    sem_url_valida += 1
                    continue
                candidato = {
                    "produto": nome, "nome": nome, "consulta": consulta_contexto, "imagem_url": url,
                    "imagem_alt": (alt or nome)[:300], "imagem_fonte": "Pexels",
                    "imagem_autor": str(photo.get("photographer") or "Autor não informado")[:180],
                    "imagem_credito_url": _https_publica(photo.get("url")) or "https://www.pexels.com/",
                    "imagem_licenca": "Pexels License",
                    "imagem_licenca_url": "https://www.pexels.com/license/",
                    "imagem_largura": str(largura), "imagem_altura": str(altura),
                    "imagem_validacao_status": (
                        "pendente_validacao_visual" if validador is not None and not corresponde else "aprovada"
                    ),
                    "imagem_validacao_motivo": (
                        "metadados_sem_correspondencia; exige_validacao_visual_CLIP"
                        if validador is not None and not corresponde
                        else "correspondencia_semantica; HTTPS; formato_raster; dimensoes_minimas; licenca_pexels"
                    ),
                }
                if validador is None:
                    return candidato
                avaliados_visualmente += 1
                if validador(candidato):
                    return candidato
                sem_url_valida += 1
        print(
            f"[Radar Images] Pexels sem candidato aprovado | consulta={termo[:100]} | "
            f"resultados={len(fotos)} | sem_relevancia={sem_relevancia} | sem_url_ou_integridade={sem_url_valida}",
            flush=True,
        )
    return None


def _fontes_openverse_adicionais(http_get=requests.get) -> str:
    """Resolve dinamicamente os 20 provedores adicionais pelo catálogo oficial."""
    global _OPENVERSE_SOURCES_CACHE, _OPENVERSE_SOURCES_EXPIRES_AT
    if _OPENVERSE_SOURCES_CACHE and time.time() < _OPENVERSE_SOURCES_EXPIRES_AT:
        return _OPENVERSE_SOURCES_CACHE
    try:
        response = http_get(
            OPENVERSE_STATS_API,
            headers=_openverse_headers(),
            timeout=TIMEOUT,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, list):
            raise ValueError("openverse_stats_formato_invalido")
        fontes = []
        for nome, dominio_alvo in FONTES_IMAGEM_ADICIONAIS:
            for item in payload:
                if not isinstance(item, dict):
                    continue
                url_fonte = str(item.get("source_url") or "").lower()
                source_name = str(item.get("source_name") or "").strip()
                if source_name and dominio_alvo in url_fonte:
                    fontes.append(source_name)
                    break
        fontes = list(dict.fromkeys(fontes))
        if not fontes:
            raise RuntimeError("catalogo_openverse_sem_fontes_adicionais")
        _OPENVERSE_SOURCES_CACHE = ",".join(fontes)
        _OPENVERSE_SOURCES_EXPIRES_AT = time.time() + 24 * 60 * 60
        print(
            f"[Imagem] Catálogo Openverse habilitado: {len(fontes)}/20 fontes adicionais disponíveis.",
            flush=True,
        )
        return _OPENVERSE_SOURCES_CACHE
    except Exception as erro:
        print(
            f"[Imagem] Catálogo de fontes adicionais indisponível; "
            f"busca geral mantida | tipo={type(erro).__name__}",
            flush=True,
        )
        return ""


def _consultar_openverse(termo: str, http_get, fontes: str = "", incluir_geral: bool = True) -> dict[str, Any]:
    """Consulta Openverse; renova uma vez token 401 e aplica retry limitado a falhas transitórias."""
    global _OPENVERSE_TOKEN, _OPENVERSE_TOKEN_EXPIRES_AT
    global _OPENVERSE_COOLDOWN_UNTIL, _OPENVERSE_COOLDOWN_REASON
    if time.monotonic() < _OPENVERSE_COOLDOWN_UNTIL:
        raise RuntimeError(f"openverse_em_cooldown:{_OPENVERSE_COOLDOWN_REASON}")
    usar_oauth = True
    for tentativa in range(1, 4):
        headers = _openverse_headers(usar_oauth=usar_oauth)
        try:
            response = http_get(
                OPENVERSE_API,
                # 20 é compatível com a paginação anônima documentada pelo Openverse.
                params={"q": termo, "page_size": 20, "mature": "false", "license_type": "commercial,modification", "extension": "jpg,jpeg,png,gif", **({"source": fontes} if fontes else {})},
                headers=headers,
                timeout=TIMEOUT,
            )
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
                raise ValueError("resposta_openverse_formato_invalido")
            if fontes and incluir_geral:
                # Executa a busca geral apenas na primeira consulta do item;
                # as consultas seguintes continuam cobrindo os 20 acervos sem
                # duplicar chamadas e consumir a cota anônima do Openverse.
                try:
                    geral = http_get(
                        OPENVERSE_API,
                        params={"q": termo, "page_size": 20, "mature": "false", "license_type": "commercial,modification", "extension": "jpg,jpeg,png,gif"},
                        headers=headers,
                        timeout=TIMEOUT,
                    )
                    geral.raise_for_status()
                    geral_payload = geral.json()
                    resultados_gerais = (
                        geral_payload.get("results", [])
                        if isinstance(geral_payload, dict) else []
                    )
                    vistos = {
                        str(item.get("id") or item.get("url") or "")
                        for item in payload["results"] if isinstance(item, dict)
                    }
                    payload["results"].extend(
                        item for item in resultados_gerais
                        if isinstance(item, dict)
                        and str(item.get("id") or item.get("url") or "") not in vistos
                    )
                except Exception as erro_geral:
                    print(
                        f"[Radar Images] Busca Openverse geral indisponível; "
                        f"mantendo fontes adicionais | tipo={type(erro_geral).__name__}",
                        flush=True,
                    )
            return payload
        except Exception as exc:
            resposta = getattr(exc, "response", None)
            status = getattr(resposta, "status_code", None)
            if status == 401 and headers.get("Authorization") and usar_oauth:
                # Não repetir indefinidamente credenciais inválidas: tenta uma vez
                # sem bearer. O Openverse documenta acesso anônimo como suportado.
                _OPENVERSE_TOKEN = None
                _OPENVERSE_TOKEN_EXPIRES_AT = 0.0
                usar_oauth = False
                print("[Radar Images] Openverse rejeitou o bearer; repetindo uma vez sem autenticação.", flush=True)
                continue
            retry_after = getattr(resposta, "headers", {}).get("Retry-After") if resposta is not None else None
            transitorio = status == 429 or (status is not None and 500 <= status <= 599)
            transitorio = transitorio or isinstance(
                exc, (requests.exceptions.Timeout, requests.exceptions.ConnectionError)
            )
            if transitorio and tentativa < 2:
                try:
                    espera = min(30, max(0, int(float(retry_after)))) if retry_after else 2 ** tentativa
                except (TypeError, ValueError):
                    espera = 2 ** tentativa
                time.sleep(espera)
                continue
            if status in {401, 403}:
                _OPENVERSE_COOLDOWN_UNTIL = time.monotonic() + 3600
                _OPENVERSE_COOLDOWN_REASON = f"http_{status}_anonymous_or_authorization"
            elif status == 429:
                try:
                    espera_cooldown = max(1, int(float(retry_after))) if retry_after else 60
                except (TypeError, ValueError):
                    espera_cooldown = 60
                _OPENVERSE_COOLDOWN_UNTIL = time.monotonic() + min(24 * 60 * 60, espera_cooldown)
                _OPENVERSE_COOLDOWN_REASON = "http_429"
            elif transitorio:
                _OPENVERSE_COOLDOWN_UNTIL = time.monotonic() + 30
                _OPENVERSE_COOLDOWN_REASON = "falha_transitoria"
            raise
    raise RuntimeError("limite_de_tentativas_openverse_atingido")


def buscar_imagem_item(nome: str, consulta: str, http_get=requests.get, validar_url: bool | None = None, validador=None) -> dict[str, str]:
    """Retorna a melhor imagem licenciada que identifica o produto/assunto."""
    nome = " ".join(str(nome or "").split())[:180]
    consulta = " ".join(str(consulta or nome).split())[:240]
    tokens = _tokens(nome)
    if not nome or not tokens:
        raise RadarImageError("item_visual_sem_identificacao")

    validar_url = (http_get is requests.get) if validar_url is None else bool(validar_url)
    # Preserva o contexto editorial e cria consultas visuais específicas por assunto.
    contexto = _normalizar_texto(consulta)
    if any(t in contexto for t in (
        "interface", "software", "dashboard", "aplicativo", "app", "api", "sdk",
        "framework", "biblioteca", "library", "package", "pacote", "cli",
        "ferramenta", "tool", "linguagem", "language", "logo", "logotipo",
    )):
        alternativas = [
            consulta, f"{nome} logo", f"{nome} documentation screenshot",
            f"{nome} software interface", nome,
        ]
    elif any(t in contexto for t in (
        "chip", "hardware", "dispositivo", "smartphone", "celular", "computador",
        "laptop", "camera", "sensor", "development board", "microcontroller",
        "microcontrolador", "esp32",
    )):
        alternativas = [
            consulta, f"{nome} development board", f"{nome} product front view",
            f"{nome} hardware device", nome,
        ]
    elif "gpu" in contexto and any(t in contexto for t in ("side-channel", "attack", "exploit")):
        alternativas = [
            consulta, f"{nome} GPU side-channel diagram",
            "GPU side-channel attack visualization",
            "browser GPU side-channel attack diagram", nome,
        ]
    elif "starlink" in tokens or "spacex" in tokens:
        alternativas = [
            consulta, "Starlink satellite internet dish", "SpaceX Starlink terminal",
            "satellite internet terminal Ukraine", "satellite communication dish", nome,
        ]
    elif "rivian" in tokens:
        alternativas = [
            consulta, "Rivian electric cargo bicycle", "electric cargo bicycle delivery",
            "Amazon electric delivery bike", "Rivian e-bike logistics", nome,
        ]
    elif any(token.startswith("twitterwebviewer") for token in tokens) or {"twitter", "viewer"}.issubset(tokens):
        alternativas = [
            consulta, "Twitter X social media logo", "Twitter platform bird logo",
            "social media platform icon", "social media app on smartphone",
            "social media website browser interface", "social networking platform screen", nome,
        ]
    elif {"gerador", "senhas"}.issubset(tokens) or {"password", "generator"}.issubset(tokens):
        alternativas = [
            consulta, "password security privacy lock browser",
            "password generator computer keyboard", "digital password protection",
            nome,
        ]
    elif any(token in tokens for token in {"agi64", "c64", "commodore", "sierra"}):
        alternativas = [
            consulta, "Commodore 64 retro computer", "C64 retro gaming computer",
            "Sierra adventure games Commodore 64", nome,
        ]
    elif {"cartazes", "design"}.issubset(tokens) or {"poster", "design"}.issubset(tokens):
        alternativas = [
            consulta, "AI event poster design", "artificial intelligence graphic design",
            "AI generated event posters", nome,
        ]
    elif "openai" in tokens or any(token.startswith("gpt") for token in tokens):
        alternativas = [
            consulta, "OpenAI GPT artificial intelligence", "AI multimodal chatbot",
            "artificial intelligence computer technology", "AI brain neural network",
            "artificial intelligence model visualization", nome,
        ]
    elif {"prompt", "injection"}.issubset(tokens):
        alternativas = [
            consulta,
            "AI agent cybersecurity",
            "artificial intelligence security protection",
            "prompt injection AI security",
            "cybersecurity digital lock code",
            "AI security shield computer",
            nome,
        ]
    elif any(t in contexto for t in (
        "cybersecurity", "security", "ciberseguranca", "vulnerabilidade",
        "exploit", "malware", "attack", "ataque", "side-channel",
    )):
        alternativas = [
            consulta, f"{nome} security research diagram",
            f"{nome} cybersecurity visualization", f"{nome} technical diagram", nome,
        ]
    elif any(t in contexto for t in ("arquitetura", "architecture", "infraestrutura", "rede", "network", "protocolo", "protocol")):
        alternativas = [consulta, f"{nome} architecture diagram", f"{nome} technical diagram", nome]
    elif any(t in contexto for t in ("robo", "robot", "robotica", "robotics", "automacao", "automation")):
        alternativas = [consulta, f"{nome} robot in operation", f"{nome} robotics", nome]
    else:
        alternativas = [consulta, nome]
    consultas = list(dict.fromkeys(" ".join(x.split())[:240] for x in alternativas if x.strip()))[:4]
    candidatos: list[tuple[tuple[int, int, int, int], dict[str, str]]] = []
    erro_servico: Exception | None = None
    fontes_adicionais = _fontes_openverse_adicionais(http_get)

    for indice, termo in enumerate(consultas):
        try:
            payload = _consultar_openverse(
                termo, http_get, fontes=fontes_adicionais,
                incluir_geral=(indice == 0),
            )
        except Exception as exc:
            erro_servico = exc
            status = getattr(getattr(exc, "response", None), "status_code", None)
            print(
                f"[Radar Images] Openverse falhou | status_http={status or 'indisponivel'} | "
                f"tipo={type(exc).__name__}; fallback habilitado",
                flush=True,
            )
            continue

        results = payload.get("results", []) if isinstance(payload, dict) else []
        if not results:
            print(
                f"[Radar Images] Openverse sem resultados | consulta={termo[:100]}",
                flush=True,
            )
        for item in results:
            if not isinstance(item, dict):
                continue
            url = _https_publica(item.get("url") or item.get("thumbnail"))
            if not url:
                continue
            licenca = str(item.get("license") or "").strip().lower()
            if licenca not in LICENCAS_PERMITIDAS:
                continue
            largura, altura = int(item.get("width") or 0), int(item.get("height") or 0)
            if min(largura, altura) < 320:
                continue

            texto = " ".join(
                str(item.get(key) or "")
                for key in ("title", "alt", "description")
            )
            encontrados = _tokens(texto)
            corresponde, cobertura = _corresponde_ao_item(tokens, encontrados, consulta)
            if not corresponde and (
                validador is None or _versao_explicita_conflitante(tokens, encontrados)
            ):
                continue

            credito_url = _https_publica(item.get("foreign_landing_url"))
            licenca_url = _https_publica(item.get("license_url"))
            fonte_openverse = str(item.get("source") or item.get("provider") or "").strip()
            provedor_openverse = str(item.get("provider") or "").strip()
            rotulo_fonte = "Openverse"
            if fonte_openverse:
                rotulo_fonte += f" — acervo {fonte_openverse}"
            if provedor_openverse and provedor_openverse.casefold() != fonte_openverse.casefold():
                rotulo_fonte += f" (provedor {provedor_openverse})"
            imagem = {
                "produto": nome,
                "nome": nome,
                "consulta": consulta,
                "imagem_url": url,
                "imagem_url_alternativa": (
                    _https_publica(item.get("thumbnail"))
                    if _https_publica(item.get("thumbnail")) != url else None
                ),
                "imagem_alt": str(item.get("alt") or item.get("title") or nome)[:300],
                "imagem_fonte": rotulo_fonte,
                "imagem_autor": str(item.get("creator") or "Autor não informado")[:180],
                "imagem_credito_url": credito_url or "https://openverse.org/",
                "imagem_licenca": licenca,
                "imagem_licenca_url": licenca_url or "https://creativecommons.org/licenses/",
                "imagem_largura": str(largura),
                "imagem_altura": str(altura),
                "imagem_validacao_status": (
                    "pendente_validacao_visual" if validador is not None and not corresponde else "aprovada"
                ),
                "imagem_validacao_motivo": (
                    "metadados_sem_correspondencia; exige_validacao_visual_CLIP"
                    if validador is not None and not corresponde
                    else "correspondencia_semantica; HTTPS; formato_raster; dimensoes_minimas; licenca_permitida"
                ),
            }
            # Acessibilidade é avaliada depois da ordenação, tentando a URL
            # original e a miniatura do próprio provedor. CDNs podem bloquear
            # uma URL e servir normalmente a outra.
            pontuacao = (
                cobertura,
                int(bool(_tokens(str(item.get("title") or "")) & tokens)),
                min(largura, altura),
                largura * altura,
            )
            candidatos.append((pontuacao, imagem))

    candidatos_ordenados = sorted(candidatos, key=lambda item: item[0], reverse=True)
    if validador is not None:
        candidatos_ordenados = candidatos_ordenados[:8]
    for _, candidato in candidatos_ordenados:
        urls_candidatas = [
            candidato.get("imagem_url"),
            candidato.get("imagem_url_alternativa"),
        ]
        for url_candidata in dict.fromkeys(urls_candidatas):
            if not url_candidata:
                continue
            if validar_url and not _validar_url_imagem(url_candidata):
                continue
            tentativa = dict(candidato)
            tentativa["imagem_url"] = url_candidata
            if validador is None or validador(tentativa):
                return tentativa

    commons = _buscar_imagem_commons(
        nome, consultas, http_get=http_get, consulta_contexto=consulta,
        validador=validador, validar_url=validar_url,
    )
    if commons is not None:
        return commons
    pexels = _buscar_imagem_pexels(
        nome, consultas, validar_url=validar_url, consulta_contexto=consulta, validador=validador
    )
    if pexels is not None:
        return pexels
    if erro_servico is not None:
        raise RadarImageError(f"openverse_indisponivel_commons_sem_correspondencia:{nome}") from erro_servico
    raise RadarImageError(f"imagem_especifica_nao_encontrada:{nome}")


def buscar_imagens_radar(
    itens: list[dict[str, Any]],
    http_get=requests.get,
    validar_url: bool | None = None,
) -> list[dict[str, str]]:
    """Adapter do Radar para a cadeia central de imagens do projeto."""
    if not isinstance(itens, list) or not itens or len(itens) > MAX_VISUAL_ITEMS:
        raise RadarImageError("lista_de_itens_visuais_invalida")

    from services.capa_original_service import criar_capa_artigo

    imagens = []
    nomes = set()
    for item in itens:
        if not isinstance(item, dict):
            raise RadarImageError("item_visual_invalido")
        nome = " ".join(str(item.get("nome") or "").split())
        consulta = " ".join(str(item.get("consulta") or nome).split())
        chave = _normalizar_texto(nome)
        if not nome or chave in nomes:
            raise RadarImageError("item_visual_vazio_ou_duplicado")
        nomes.add(chave)

        slug_base = re.sub(r"[^a-z0-9]+", "-", chave).strip("-")[:42] or "item"
        sufixo = hashlib.sha256(f"{nome}|{consulta}".encode("utf-8")).hexdigest()[:10]
        slug = f"radar-{slug_base}-{sufixo}"
        try:
            capa = criar_capa_artigo(
                slug=slug,
                titulo=nome,
                tema=consulta,
                categoria="Radar Tech",
            )
        except Exception as erro:
            raise RadarImageError(
                f"cadeia_central_de_imagens_falhou:{nome}:{str(erro)[:300]}"
            ) from erro

        if not capa.get("imagem_url"):
            raise RadarImageError(f"cadeia_central_sem_url_publica:{nome}")
        imagens.append({
            "produto": nome,
            "nome": nome,
            "consulta": consulta,
            "imagem_url": capa["imagem_url"],
            "imagem_alt": capa.get("imagem_alt") or f"Imagem editorial sobre {nome}",
            "imagem_fonte": capa.get("imagem_fonte") or "DigitalTech",
            "imagem_autor": capa.get("imagem_autor") or "DigitalTech",
            "imagem_credito_url": capa.get("imagem_link") or "https://digitaltech.digital/",
            "imagem_licenca": capa.get("imagem_licenca") or (
                "AI-generated" if "IA" in str(capa.get("imagem_fonte") or "") else "Licença informada pelo serviço central"
            ),
            "imagem_licenca_url": capa.get("imagem_licenca_url") or "",
            "imagem_largura": str(capa.get("imagem_largura") or 1200),
            "imagem_altura": str(capa.get("imagem_altura") or 630),
            "imagem_validacao_status": "aprovada",
            "imagem_validacao_motivo": "cadeia_central; imagem_validada; armazenamento_publico_confirmado",
        })

    if len(imagens) != len(itens):
        raise RadarImageError("quantidade_de_imagens_incompleta")
    return imagens
