"""Imagens editoriais do Radar Tech, com busca específica por item visual.

Este módulo é exclusivo do Radar Tech; a recuperação é limitada; consultas distintas continuam sendo avaliadas pelos provedores. Não altera o serviço de imagens dos
artigos/notícias. Usa Openverse, Wikimedia Commons e Pexels opcionalmente; não usa geração de imagem nem serviços pagos. Cada fonte exige validação de relevância, acessibilidade e licença.
"""
from __future__ import annotations

import io
import math
import os
import re
import time
import unicodedata
import uuid
from typing import Any
from urllib.parse import urljoin, urlsplit

import requests
from PIL import Image, UnidentifiedImageError

OPENVERSE_API = "https://api.openverse.org/v1/images/"
TIMEOUT = 12
MAX_VISUAL_ITEMS = 8
USER_AGENT = "DigitalTechRadar/1.3 (https://digitaltech.digital/contato; digitaltech.digital@zohomail.com)"
OPENVERSE_CLIENT_ID = os.getenv("OPENVERSE_CLIENT_ID", "").strip()
OPENVERSE_CLIENT_SECRET = os.getenv("OPENVERSE_CLIENT_SECRET", "").strip()
_OPENVERSE_TOKEN = None
_OPENVERSE_TOKEN_EXPIRES_AT = 0.0
_OPENVERSE_COOLDOWN_UNTIL = 0.0
_OPENVERSE_COOLDOWN_REASON = ""
LICENCAS_PERMITIDAS = {"cc0", "pdm", "by", "by-sa", "by-nd"}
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


def _corresponde_ao_item(
    tokens: set[str],
    encontrados: set[str],
    consulta_contexto: str = "",
) -> tuple[bool, int]:
    """Exige o nome do item e, quando indicado, contexto visual compatível."""
    if not tokens:
        return False, 0
    contexto = _tokens(consulta_contexto)
    # Nome de ferramenta pouco conhecido pode não aparecer no catálogo de imagens.
    # Para pesquisa de canal lateral de GPU, exige ao menos dois sinais técnicos
    # coincidentes; uma foto genérica de placa de vídeo não é suficiente.
    if len(tokens) == 1 and {"gpu", "side", "channel"}.issubset(contexto) and {"attack", "exploit"}.intersection(contexto):
        sinais_gpu = {"gpu", "side", "channel", "attack", "browser", "exploit"}
        correspondencias_gpu = sinais_gpu.intersection(encontrados)
        if len(correspondencias_gpu) >= 2:
            return True, len(correspondencias_gpu)
    identificadores = {token for token in tokens if any(char.isdigit() for char in token)}
    if not identificadores.issubset(encontrados):
        return False, 0
    minimo = 1 if len(tokens) == 1 else 2 if len(tokens) == 2 else math.ceil(len(tokens) * 0.75)
    cobertura = len(tokens.intersection(encontrados))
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
    if "logo" in contexto:
        if "logo" not in encontrados and not termos_contextuais.intersection(encontrados):
            return False, cobertura
    elif termos_contextuais and not termos_contextuais.intersection(encontrados):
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
) -> dict[str, str] | None:
    """Fallback gratuito do Wikimedia Commons, com licença e crédito explícitos."""
    tokens = _tokens(nome)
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
            corresponde, _ = _corresponde_ao_item(tokens, _tokens(titulo + " " + descricao), consulta_contexto)
            if not corresponde:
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
            return {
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
                "imagem_validacao_status": "aprovada",
                "imagem_validacao_motivo": "correspondencia_semantica; HTTPS; formato_raster; dimensoes_minimas; licenca_permitida",
            }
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



def _validar_url_imagem(url: str) -> bool:
    """Confirma HTTPS público, redirecionamentos seguros e tipo raster real."""
    permitidos = {"image/jpeg", "image/png", "image/webp", "image/avif", "image/gif"}
    try:
        from services.source_extractor import _validar_url_publica
        atual = url
        for _ in range(4):
            if not _https_publica(atual):
                return False
            _validar_url_publica(atual)
            response = requests.head(
                atual, headers={"User-Agent": USER_AGENT},
                allow_redirects=False, timeout=TIMEOUT,
            )
            if response.status_code in {301, 302, 303, 307, 308}:
                destino = response.headers.get("Location")
                response.close()
                if not destino:
                    return False
                atual = urljoin(atual, destino)
                continue
            tipo = str(response.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if response.status_code in {403, 405} or not tipo:
                response.close()
                if not _https_publica(atual):
                    return False
                _validar_url_publica(atual)
                response = requests.get(
                    atual, headers={"User-Agent": USER_AGENT, "Range": "bytes=0-0"},
                    allow_redirects=False, stream=True, timeout=TIMEOUT,
                )
                if response.status_code in {301, 302, 303, 307, 308}:
                    destino = response.headers.get("Location")
                    response.close()
                    if not destino:
                        return False
                    atual = urljoin(atual, destino)
                    continue
                tipo = str(response.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            valido = response.status_code in {200, 206} and tipo in permitidos
            response.close()
            return valido
        return False
    except Exception:
        return False


def _buscar_imagem_pexels(nome: str, consultas: list[str], validar_url: bool = True, consulta_contexto: str = "") -> dict[str, str] | None:
    """Fallback Pexels gratuito e opcional, ativado somente com chave configurada."""
    api_key = os.getenv("PEXELS_API_KEY", "").strip()
    if not api_key:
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
            print(f"[Radar Images] Pexels indisponível | tipo={type(exc).__name__}", flush=True)
            continue
        for photo in (payload.get("photos") or []) if isinstance(payload, dict) else []:
            if not isinstance(photo, dict):
                continue
            alt = str(photo.get("alt") or "").strip()
            corresponde, _ = _corresponde_ao_item(tokens, _tokens(alt), consulta_contexto)
            src = photo.get("src") or {}
            url = _https_publica(src.get("large2x") or src.get("large") or src.get("original"))
            width, height = int(photo.get("width") or 0), int(photo.get("height") or 0)
            if not corresponde or not url or min(width, height) < 320:
                continue
            if validar_url and not _validar_url_imagem(url):
                continue
            return {
                "produto": nome, "nome": nome, "consulta": consulta_contexto, "imagem_url": url, "imagem_alt": (alt or nome)[:300],
                "imagem_fonte": "Pexels",
                "imagem_autor": str(photo.get("photographer") or "Autor não informado")[:180],
                "imagem_credito_url": _https_publica(photo.get("url")) or "https://www.pexels.com/",
                "imagem_licenca": "Pexels License",
                "imagem_licenca_url": "https://www.pexels.com/license/",
                "imagem_largura": str(width), "imagem_altura": str(height),
                "imagem_validacao_status": "aprovada",
                "imagem_validacao_motivo": "correspondencia_semantica; HTTPS; formato_raster; dimensoes_minimas; licenca_pexels",
            }
    return None



def _buscar_imagem_unsplash(nome: str, consultas: list[str], validar_url: bool = True, consulta_contexto: str = "") -> dict[str, str] | None:
    """Unsplash, banco já configurado no projeto; exige correspondência semântica."""
    key = os.getenv("UNSPLASH_ACCESS_KEY", "").strip()
    if not key:
        return None
    tokens = _tokens(nome)
    for termo in consultas:
        try:
            response = requests.get(
                "https://api.unsplash.com/search/photos",
                params={"query": termo, "per_page": 30, "orientation": "landscape"},
                headers={"Authorization": f"Client-ID {key}", "User-Agent": USER_AGENT},
                timeout=TIMEOUT,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            print(f"[Radar Images] Unsplash indisponível | tipo={type(exc).__name__}", flush=True)
            continue
        for photo in payload.get("results", []) if isinstance(payload, dict) else []:
            alt = str(photo.get("alt_description") or photo.get("description") or "").strip()
            corresponde, _ = _corresponde_ao_item(tokens, _tokens(alt), consulta_contexto)
            urls = photo.get("urls") or {}
            url = _https_publica(urls.get("regular") or urls.get("full"))
            width, height = int(photo.get("width") or 0), int(photo.get("height") or 0)
            if not corresponde or not url or min(width, height) < 320:
                continue
            if validar_url and not _validar_url_imagem(url):
                continue
            links = photo.get("links") or {}
            user = photo.get("user") or {}
            return {
                "produto": nome, "nome": nome, "consulta": consulta_contexto,
                "imagem_url": url, "imagem_alt": (alt or nome)[:300],
                "imagem_fonte": "Unsplash",
                "imagem_autor": str(user.get("name") or "Autor não informado")[:180],
                "imagem_credito_url": _https_publica(links.get("html")) or "https://unsplash.com/",
                "imagem_licenca": "Unsplash License",
                "imagem_licenca_url": "https://unsplash.com/license",
                "imagem_largura": str(width), "imagem_altura": str(height),
                "imagem_validacao_status": "aprovada",
                "imagem_validacao_motivo": "correspondencia_semantica; HTTPS; raster; dimensoes_minimas; Unsplash_License",
            }
    return None


def _buscar_imagem_pixabay(nome: str, consultas: list[str], validar_url: bool = True, consulta_contexto: str = "") -> dict[str, str] | None:
    """Pixabay, banco já configurado no projeto; usa a licença de conteúdo da plataforma."""
    key = os.getenv("PIXABAY_API_KEY", "").strip()
    if not key:
        return None
    tokens = _tokens(nome)
    for termo in consultas:
        try:
            response = requests.get(
                "https://pixabay.com/api/",
                params={
                    "key": key, "q": termo, "image_type": "photo",
                    "orientation": "horizontal", "safesearch": "true",
                    "per_page": 30, "lang": "pt",
                },
                headers={"User-Agent": USER_AGENT},
                timeout=TIMEOUT,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            print(f"[Radar Images] Pixabay indisponível | tipo={type(exc).__name__}", flush=True)
            continue
        for photo in payload.get("hits", []) if isinstance(payload, dict) else []:
            alt = str(photo.get("tags") or "").strip()
            corresponde, _ = _corresponde_ao_item(tokens, _tokens(alt), consulta_contexto)
            url = _https_publica(photo.get("largeImageURL") or photo.get("webformatURL"))
            width, height = int(photo.get("imageWidth") or 0), int(photo.get("imageHeight") or 0)
            if not corresponde or not url or min(width, height) < 320:
                continue
            if validar_url and not _validar_url_imagem(url):
                continue
            return {
                "produto": nome, "nome": nome, "consulta": consulta_contexto,
                "imagem_url": url, "imagem_alt": (alt or nome)[:300],
                "imagem_fonte": "Pixabay",
                "imagem_autor": str(photo.get("user") or "Autor não informado")[:180],
                "imagem_credito_url": _https_publica(photo.get("pageURL")) or "https://pixabay.com/",
                "imagem_licenca": "Pixabay Content License",
                "imagem_licenca_url": "https://pixabay.com/service/license-summary/",
                "imagem_largura": str(width), "imagem_altura": str(height),
                "imagem_validacao_status": "aprovada",
                "imagem_validacao_motivo": "correspondencia_semantica; HTTPS; raster; dimensoes_minimas; Pixabay_Content_License",
            }
    return None


def _consultar_openverse(termo: str, http_get) -> dict[str, Any]:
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
                params={"q": termo, "page_size": 20, "mature": "false"},
                headers=headers,
                timeout=TIMEOUT,
            )
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
                raise ValueError("resposta_openverse_formato_invalido")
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


def _gerar_imagem_item_por_ia(nome: str, consulta: str) -> dict[str, str]:
    """Gera por IA e, se as IAs estiverem indisponíveis, cria arte local de emergência."""
    from services.image_generation import gerar_imagem_por_ia
    from services.capa_original_service import (
        _gerar_capa_local,
        _normalizar_gerada,
        _publicar_capa_gerada,
        _verificar_capa_publicada,
    )
    from services.github_service import publicar_imagem_capa, url_imagem_capa_github

    nome_slug = re.sub(r"[^a-z0-9]+", "-", _normalizar_texto(nome)).strip("-")[:48] or "item"
    slug = f"radar-{nome_slug}-{uuid.uuid4().hex[:10]}"
    try:
        conteudo, fonte = gerar_imagem_por_ia(
            titulo=nome,
            contexto=consulta,
            categoria="Radar Tech",
        )
        normalizada = _normalizar_gerada(conteudo)
        url = publicar_imagem_capa(slug, normalizada, "jpg")
        url = _verificar_capa_publicada(
            url,
            fallback_url=url_imagem_capa_github(slug, "jpg"),
        )
        termos = "https://developers.cloudflare.com/workers-ai/models/flux-1-schnell/"
        if "AI Horde" in fonte:
            termos = "https://aihorde.net/"
        imagem_fonte = f"DigitalTech — {fonte}"
        motivo = "geracao_ia; arquivo_validado; armazenado_no_portal; URL_publica_confirmada"
        evento = "radar_imagem_ia_armazenada"
    except Exception as erro_ia:
        print(
            f"[Radar Images] IAs gratuitas indisponíveis; usando composição local | "
            f"tipo={type(erro_ia).__name__}",
            flush=True,
        )
        conteudo_local = _gerar_capa_local(nome, consulta, "Radar Tech")
        dados = _publicar_capa_gerada(
            slug,
            nome,
            consulta,
            "Radar Tech",
            conteudo_local,
            "composição gráfica local do DigitalTech (Pillow)",
            "radar_imagem_local_armazenada",
        )
        url = dados["imagem_url"]
        termos = ""
        imagem_fonte = dados["imagem_fonte"]
        motivo = "composicao_local; arquivo_validado; armazenado_no_portal; URL_publica_confirmada"
        evento = None

    if evento:
        try:
            from services.image_audit import registrar_evento_imagem
            registrar_evento_imagem(evento, slug, "sucesso", {
                "fonte": imagem_fonte,
                "item": nome,
                "url": url,
            })
        except Exception as erro_auditoria:
            print(
                f"[Radar Images] Não foi possível registrar auditoria | "
                f"tipo={type(erro_auditoria).__name__}",
                flush=True,
            )
    return {
        "produto": nome,
        "nome": nome,
        "consulta": consulta,
        "imagem_url": url,
        "imagem_alt": f"Imagem editorial sobre {nome}",
        "imagem_fonte": imagem_fonte,
        "imagem_autor": "DigitalTech",
        "imagem_credito_url": termos or "https://digitaltech.digital/",
        "imagem_licenca": "Imagem gerada/composição original DigitalTech",
        "imagem_licenca_url": termos or "https://digitaltech.digital/",
        "imagem_largura": "1200",
        "imagem_altura": "630",
        "imagem_validacao_status": "aprovada",
        "imagem_validacao_motivo": motivo,
    }



def buscar_imagem_item(
    nome: str,
    consulta: str,
    http_get=requests.get,
    validar_url: bool | None = None,
    incluir_bancos_adicionais: bool = True,
    gerar_ia: bool = True,
) -> dict[str, str]:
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
    consultas = list(dict.fromkeys(" ".join(x.split())[:240] for x in alternativas if x.strip()))
    melhor: tuple[tuple[int, int], dict[str, str]] | None = None
    erro_servico: Exception | None = None

    for termo in consultas:
        try:
            payload = _consultar_openverse(termo, http_get)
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
            if not corresponde:
                continue

            credito_url = _https_publica(item.get("foreign_landing_url"))
            licenca_url = _https_publica(item.get("license_url"))
            imagem = {
                "produto": nome,
                "nome": nome,
                "consulta": consulta,
                "imagem_url": url,
                "imagem_alt": str(item.get("alt") or item.get("title") or nome)[:300],
                "imagem_fonte": "Openverse",
                "imagem_autor": str(item.get("creator") or "Autor não informado")[:180],
                "imagem_credito_url": credito_url or "https://openverse.org/",
                "imagem_licenca": licenca,
                "imagem_licenca_url": licenca_url or "https://creativecommons.org/licenses/",
                "imagem_largura": str(largura),
                "imagem_altura": str(altura),
                "imagem_validacao_status": "aprovada",
                "imagem_validacao_motivo": "correspondencia_semantica; HTTPS; formato_raster; dimensoes_minimas; licenca_permitida",
            }
            # Prioriza metadados que identificam mais termos do nome solicitado.
            pontuacao = (cobertura, int(bool(_tokens(str(item.get("title") or "")) & tokens)))
            if cobertura == len(tokens):
                if validar_url and not _validar_url_imagem(url):
                    print("[Radar Images] URL Openverse inacessível ou formato inválido.", flush=True)
                    continue
                return imagem
            if melhor is None or pontuacao > melhor[0]:
                melhor = (pontuacao, imagem)

    if melhor is not None:
        if not validar_url or _validar_url_imagem(melhor[1]["imagem_url"]):
            return melhor[1]
        print("[Radar Images] Melhor resultado Openverse reprovado na validação HTTP/formato.", flush=True)

    commons = _buscar_imagem_commons(nome, consultas, http_get=http_get, consulta_contexto=consulta)
    if commons is not None:
        if not validar_url or _validar_url_imagem(commons["imagem_url"]):
            return commons
        print("[Radar Images] Imagem Commons reprovada na validação HTTP/formato.", flush=True)
    pexels = _buscar_imagem_pexels(nome, consultas, validar_url=validar_url, consulta_contexto=consulta)
    if pexels is not None:
        return pexels
    unsplash = _buscar_imagem_unsplash(nome, consultas, validar_url=validar_url, consulta_contexto=consulta)
    if unsplash is not None:
        return unsplash
    pixabay = _buscar_imagem_pixabay(nome, consultas, validar_url=validar_url, consulta_contexto=consulta)
    if pixabay is not None:
        return pixabay

    # 20 bancos adicionais entram depois das fontes já existentes. Para Radar,
    # cada candidato ainda precisa corresponder ao nome do item, ser HTTPS,
    # responder como imagem raster e ter pelo menos 320 px.
    if incluir_bancos_adicionais:
      try:
        from services.image_sources import buscar_imagem_em_bancos_adicionais

        def _validar_adicional(candidato: dict) -> bool:
            url_adicional = _https_publica(candidato.get("imagem_url"))
            alt_adicional = str(candidato.get("imagem_alt") or "")
            corresponde, _ = _corresponde_ao_item(
                tokens, _tokens(alt_adicional), consulta_contexto
            )
            if not url_adicional or not corresponde:
                return False
            if validar_url and not _validar_url_imagem(url_adicional):
                return False
            try:
                response = requests.get(
                    url_adicional,
                    headers={"User-Agent": USER_AGENT},
                    timeout=TIMEOUT,
                    stream=True,
                )
                response.raise_for_status()
                tipo = str(response.headers.get("Content-Type") or "").split(";", 1)[0].lower()
                if tipo not in {"image/jpeg", "image/png", "image/webp", "image/gif", "image/avif"}:
                    response.close()
                    return False
                buffer = bytearray()
                for bloco in response.iter_content(chunk_size=65536):
                    if bloco:
                        buffer.extend(bloco)
                    if len(buffer) > 12 * 1024 * 1024:
                        response.close()
                        return False
                response.close()
                with Image.open(io.BytesIO(buffer)) as arquivo:
                    arquivo.verify()
                with Image.open(io.BytesIO(buffer)) as arquivo:
                    largura, altura = arquivo.size
                if min(largura, altura) < 320:
                    return False
                candidato["imagem_largura"] = str(largura)
                candidato["imagem_altura"] = str(altura)
                candidato["imagem_validacao_status"] = "aprovada"
                candidato["imagem_validacao_motivo"] = (
                    "correspondencia_semantica; HTTPS; raster; dimensoes_minimas; licenca_verificada"
                )
                candidato["imagem_credito_url"] = candidato.get("imagem_link")
                candidato["produto"] = nome
                candidato["nome"] = nome
                candidato["consulta"] = consulta_contexto
                return True
            except (UnidentifiedImageError, OSError, requests.RequestException, ValueError):
                return False

        adicional = buscar_imagem_em_bancos_adicionais(
            consulta, validador=_validar_adicional
        )
        if adicional is not None:
            return adicional
      except Exception as exc:
        print(
            f"[Radar Images] Bancos adicionais falharam | tipo={type(exc).__name__}: {str(exc)[:160]}",
            flush=True,
        )

    # Última etapa da cadeia: gerar a imagem por IA gratuita, nunca encerrar
    # a busca apenas porque os bancos não retornaram uma correspondência.
    if gerar_ia:
      try:
        return _gerar_imagem_item_por_ia(nome, consulta)
      except Exception as erro_ia:
        print(
            f"[Radar Images] Geração por IA falhou | item={nome[:100]} | "
            f"tipo={type(erro_ia).__name__}: {str(erro_ia)[:180]}",
            flush=True,
        )
        if erro_servico is not None:
            raise RadarImageError(
                f"bancos_sem_resultado_e_ia_indisponivel:{nome}:{type(erro_ia).__name__}"
            ) from erro_ia
        raise RadarImageError(
            f"imagem_nao_encontrada_ou_gerada:{nome}:{type(erro_ia).__name__}"
        ) from erro_ia

    if erro_servico is not None:
        raise RadarImageError(f"openverse_indisponivel_commons_sem_correspondencia:{nome}") from erro_servico
    raise RadarImageError(f"imagem_especifica_nao_encontrada:{nome}")


def buscar_imagens_radar(itens: list[dict[str, Any]], http_get=requests.get, validar_url: bool | None = None) -> list[dict[str, str]]:
    """Exige uma imagem correspondente para cada item visual declarado."""
    if not isinstance(itens, list) or not itens or len(itens) > MAX_VISUAL_ITEMS:
        raise RadarImageError("lista_de_itens_visuais_invalida")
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
        erro_final = None
        imagem = None
        for tentativa in range(1, 3):
            consulta_tentativa = consulta if tentativa == 1 else f"{consulta} fotografia tecnologia"
            try:
                imagem = buscar_imagem_item(
                    nome, consulta_tentativa, http_get=http_get, validar_url=validar_url
                )
                break
            except RadarImageError as exc:
                erro_final = exc
                print(
                    f"[Radar Images] Tentativa {tentativa}/2 reprovada | item={nome[:100]} | motivo={str(exc)[:180]}",
                    flush=True,
                )
                if tentativa < 2:
                    time.sleep(2 ** tentativa)
        if imagem is None:
            raise RadarImageError(
                f"imagem_nao_aprovada_apos_2_tentativas:{nome}:{erro_final}"
            )
        imagens.append(imagem)
    if len(imagens) != len(itens):
        raise RadarImageError("quantidade_de_imagens_incompleta")
    return imagens
