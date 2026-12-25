"""Imagens editoriais do Radar Tech, com busca específica por item visual.

Este módulo é exclusivo do Radar Tech; a recuperação é limitada; consultas distintas continuam sendo avaliadas pelos provedores. Não altera o serviço de imagens dos
artigos/notícias. Usa Openverse, Wikimedia Commons e Pexels opcionalmente; não usa geração de imagem nem serviços pagos. Cada fonte exige validação de relevância, acessibilidade e licença.
"""
from __future__ import annotations

import math
import os
import re
import time
import unicodedata
from typing import Any
from urllib.parse import urljoin, urlsplit

import requests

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
_OPENVERSE_OAUTH_COOLDOWN_UNTIL = 0.0
LICENCAS_PERMITIDAS = {"cc0", "pdm", "by", "by-sa", "by-nd"}
STOPWORDS = {
    "de", "da", "do", "das", "dos", "e", "com", "para", "modelo",
    "celular", "produto", "foto", "imagem", "oficial",
    "the", "and", "for", "with", "photo", "image",
}


class RadarImageError(ValueError):
    """Imagem específica não encontrada ou não validável, com diagnóstico por fonte."""

    def __init__(self, mensagem: str, diagnosticos: list[dict[str, Any]] | None = None):
        super().__init__(mensagem)
        self.diagnosticos = list(diagnosticos or [])


def _adicionar_diagnostico(
    diagnosticos: list[dict[str, Any]] | None, dados: dict[str, Any]
) -> None:
    if diagnosticos is None or len(diagnosticos) >= 40:
        return
    limpo = {}
    for chave, valor in dados.items():
        if valor is None:
            continue
        limpo[str(chave)] = str(valor)[:240]
    if limpo and limpo not in diagnosticos:
        diagnosticos.append(limpo)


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
    contexto_bruto = set(re.findall(r"[a-z0-9]+", _normalizar_texto(consulta_contexto)))
    descritores_foto_produto = {"product", "produto", "photo", "foto", "photograph"}
    termos_fisicos = {
        "hardware", "device", "phone", "smartphone", "tablet", "computer",
        "laptop", "monitor", "board", "chip", "sensor", "camera", "robot",
        "robotics", "development", "placa", "dispositivo", "celular",
    }
    if contexto_bruto & descritores_foto_produto and not (
        (contexto_bruto - tokens) & termos_fisicos
    ):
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


def _licenca_commons(value: Any, url: str | None = None) -> str | None:
    texto = _normalizar_texto(str(value or ""))
    url_normalizada = _normalizar_texto(str(url or ""))
    if "noncommercial" in texto or "-nc" in texto:
        return None
    if "/publicdomain/zero/" in url_normalizada or "cc0" in texto:
        return "cc0"
    if "/publicdomain/mark/" in url_normalizada or "public domain" in texto or texto in {"pdm", "pd"}:
        return "pdm"
    if "by-sa" in texto or "attribution share alike" in texto:
        return "by-sa"
    if "by-nd" in texto or "attribution no derivatives" in texto:
        return "by-nd"
    if "creativecommons.org/licenses/by/" in texto:
        return "by"
    if "cc by" in texto or texto.startswith("by "):
        return "by"
    return None


def _licenca_cc_url_verificavel(url: str | None, licenca: str | None) -> bool:
    if not url or not licenca:
        return False
    try:
        parsed = urlsplit(url)
    except ValueError:
        return False
    if parsed.scheme.lower() != "https" or parsed.hostname not in {
        "creativecommons.org", "www.creativecommons.org"
    }:
        return False
    caminho = parsed.path.lower()
    caminhos = {
        "by": "/licenses/by/",
        "by-sa": "/licenses/by-sa/",
        "by-nd": "/licenses/by-nd/",
        "cc0": "/publicdomain/zero/",
        "pdm": "/publicdomain/mark/",
    }
    return caminho.startswith(caminhos.get(str(licenca).lower(), "__licenca_invalida__"))


def _texto_metadata(value: Any) -> str:
    bruto = str(value or "")
    bruto = re.sub(r"<[^>]+>", " ", bruto)
    return " ".join(unicodedata.normalize("NFKC", bruto).split())


def _imagem_commons_de_paginas(
    pages: Any, nome: str, tokens: set[str], consulta_contexto: str,
    diagnosticos: list[dict[str, Any]] | None = None,
) -> dict[str, str] | None:
    if not isinstance(pages, dict):
        return None
    for page in pages.values():
        if not isinstance(page, dict):
            continue
        info_list = page.get("imageinfo") or []
        if not info_list or not isinstance(info_list[0], dict):
            _adicionar_diagnostico(diagnosticos, {
                "fonte": "Wikimedia Commons", "resultado": "reprovada",
                "motivo": "arquivo_sem_metadados_de_imagem",
                "titulo": page.get("title"),
            })
            continue
        info = info_list[0]
        largura, altura = int(info.get("width") or 0), int(info.get("height") or 0)
        titulo = _texto_metadata(str(page.get("title") or "").removeprefix("File:"))
        url_candidata = info.get("thumburl") or info.get("url")
        if min(largura, altura) < 320:
            _adicionar_diagnostico(diagnosticos, {
                "fonte": "Wikimedia Commons", "resultado": "reprovada",
                "motivo": "dimensoes_minimas_nao_atendidas", "titulo": titulo,
                "largura": largura, "altura": altura, "url": url_candidata,
            })
            continue
        mime = str(info.get("mime") or "").lower()
        if mime and not mime.startswith("image/"):
            _adicionar_diagnostico(diagnosticos, {
                "fonte": "Wikimedia Commons", "resultado": "reprovada",
                "motivo": "formato_nao_imagem", "titulo": titulo,
                "mime": mime, "url": url_candidata,
            })
            continue
        metadata = info.get("extmetadata") or {}
        descricao = _texto_metadata(
            (metadata.get("ImageDescription") or {}).get("value")
            or (metadata.get("ObjectName") or {}).get("value")
            or ""
        )
        corresponde, _ = _corresponde_ao_item(
            tokens, _tokens(titulo + " " + descricao), consulta_contexto
        )
        if not corresponde:
            _adicionar_diagnostico(diagnosticos, {
                "fonte": "Wikimedia Commons", "resultado": "reprovada",
                "motivo": "correspondencia_semantica_reprovada",
                "titulo": titulo, "descricao": descricao[:180], "url": url_candidata,
            })
            continue
        licenca_url = _https_publica((metadata.get("LicenseUrl") or {}).get("value"))
        licenca = _licenca_commons(
            (metadata.get("LicenseShortName") or {}).get("value"), licenca_url
        )
        if (
            licenca not in LICENCAS_PERMITIDAS
            or not _licenca_cc_url_verificavel(licenca_url, licenca)
        ):
            _adicionar_diagnostico(diagnosticos, {
                "fonte": "Wikimedia Commons", "resultado": "reprovada",
                "motivo": "licenca_ausente_nao_permitida_ou_url_nao_verificavel",
                "titulo": titulo, "licenca": licenca or "não informada",
                "licenca_original": (metadata.get("LicenseShortName") or {}).get("value"),
                "licenca_url": licenca_url, "url": url_candidata,
            })
            continue
        image_url = _https_publica(url_candidata)
        if not image_url:
            _adicionar_diagnostico(diagnosticos, {
                "fonte": "Wikimedia Commons", "resultado": "reprovada",
                "motivo": "url_nao_https_publica", "titulo": titulo,
                "licenca": licenca, "url": url_candidata,
            })
            continue
        credito_url = _https_publica(info.get("descriptionurl"))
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
            "imagem_licenca_url": licenca_url,
            "imagem_largura": str(largura),
            "imagem_altura": str(altura),
            "imagem_validacao_status": "aprovada",
            "imagem_validacao_motivo": "correspondencia_semantica; HTTPS; formato_raster; dimensoes_minimas; licenca_permitida",
        }
    return None


def _buscar_imagem_commons(
    nome: str,
    consultas: list[str],
    http_get=requests.get,
    consulta_contexto: str = "",
    diagnosticos: list[dict[str, Any]] | None = None,
) -> dict[str, str] | None:
    """Busca por assunto e tenta título exato para logos SVG indexados."""
    tokens = _tokens(nome)
    endpoint = "https://commons.wikimedia.org/w/api.php"
    for termo in consultas:
        try:
            response = http_get(
                endpoint,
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
            pages = payload.get("query", {}).get("pages", {}) if isinstance(payload, dict) else {}
            imagem = _imagem_commons_de_paginas(pages, nome, tokens, consulta_contexto, diagnosticos)
            if imagem:
                return imagem
            if not pages:
                _adicionar_diagnostico(diagnosticos, {
                    "fonte": "Wikimedia Commons", "consulta": termo,
                    "resultado": "sem_resultados", "motivo": "nenhum_arquivo_compativel",
                })
                print(
                    f"[Radar Images] Wikimedia Commons sem resultados | consulta={termo[:100]}",
                    flush=True,
                )
        except Exception as exc:
            _adicionar_diagnostico(diagnosticos, {
                "fonte": "Wikimedia Commons", "consulta": termo,
                "resultado": "erro", "motivo": f"{type(exc).__name__}: {str(exc)[:160]}",
            })
            print(
                f"[Radar Images] Wikimedia Commons falhou | consulta={termo[:100]} | "
                f"erro={type(exc).__name__}: {str(exc)[:180]}",
                flush=True,
            )

    if "logo" in _tokens(consulta_contexto):
        for titulo in (f"File:{nome}.svg", f"File:{nome} logo.svg", f"File:{nome}.png"):
            try:
                response = http_get(
                    endpoint,
                    params={
                        "action": "query",
                        "format": "json",
                        "maxlag": 5,
                        "titles": titulo,
                        "prop": "imageinfo",
                        "iiprop": "url|size|mime|extmetadata",
                        "iiurlwidth": 1200,
                    },
                    headers={"Accept": "application/json", "User-Agent": USER_AGENT},
                    timeout=TIMEOUT,
                )
                response.raise_for_status()
                payload = response.json()
                pages = payload.get("query", {}).get("pages", {}) if isinstance(payload, dict) else {}
                imagem = _imagem_commons_de_paginas(pages, nome, tokens, consulta_contexto)
                if imagem:
                    return imagem
            except Exception as exc:
                print(
                    f"[Radar Images] Wikimedia Commons lookup direto falhou | título={titulo[:100]} | "
                    f"erro={type(exc).__name__}: {str(exc)[:180]}",
                    flush=True,
                )
    return None


def _status_http_exception(erro: Exception) -> int | None:
    resposta = getattr(erro, "response", None)
    status = getattr(resposta, "status_code", None)
    if status is not None:
        try:
            return int(status)
        except (TypeError, ValueError):
            pass
    correspondencia = re.search(
        r"(?:http(?:\s+status)?|status(?:_code)?)[\s:=#'-]*(401|403|429|5\d\d)|\b(401|403|429|5\d\d)\b",
        str(erro), re.IGNORECASE,
    )
    if not correspondencia:
        return None
    return int(correspondencia.group(1) or correspondencia.group(2))


def _segundos_retry_http(valor: Any, padrao: int) -> int:
    """Interpreta Retry-After em segundos, minutos, horas ou milissegundos."""
    if not valor:
        return max(1, int(padrao))
    correspondencia = re.search(
        r"(\d+(?:\.\d+)?)\s*(ms|s|sec|seconds|m|min|minutes|h|hr|hours)?",
        str(valor), re.IGNORECASE,
    )
    if not correspondencia:
        return max(1, int(padrao))
    quantidade = float(correspondencia.group(1))
    unidade = (correspondencia.group(2) or "s").lower()
    fator = 0.001 if unidade == "ms" else (
        3600 if unidade in {"h", "hr", "hours"} else
        60 if unidade in {"m", "min", "minutes"} else 1
    )
    return max(1, min(3600, int(quantidade * fator + 0.999)))


def _openverse_headers(
    usar_oauth: bool = True,
    diagnosticos: list[dict[str, Any]] | None = None,
) -> dict[str, str]:
    """Usa OAuth2 opcional; após falha de autenticação, mantém fallback anônimo."""
    global _OPENVERSE_TOKEN, _OPENVERSE_TOKEN_EXPIRES_AT, _OPENVERSE_OAUTH_COOLDOWN_UNTIL
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    if not usar_oauth:
        return headers
    if time.monotonic() < _OPENVERSE_OAUTH_COOLDOWN_UNTIL:
        _adicionar_diagnostico(diagnosticos, {
            "fonte": "Openverse OAuth", "resultado": "fallback",
            "motivo": "oauth_em_cooldown_acesso_anonimo",
        })
        return headers
    if not (OPENVERSE_CLIENT_ID and OPENVERSE_CLIENT_SECRET):
        _adicionar_diagnostico(diagnosticos, {
            "fonte": "Openverse OAuth", "resultado": "fallback",
            "motivo": "credenciais_nao_configuradas_acesso_anonimo",
        })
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
        resposta = getattr(exc, "response", None)
        status = _status_http_exception(exc)
        detalhe = str(getattr(resposta, "text", "") or "").replace("\n", " ")[:160]
        retry_after = getattr(resposta, "headers", {}).get("Retry-After") if resposta is not None else None
        espera = _segundos_retry_http(
            retry_after, 3600 if status in {401, 403} else 60
        )
        _OPENVERSE_OAUTH_COOLDOWN_UNTIL = time.monotonic() + espera
        _adicionar_diagnostico(diagnosticos, {
            "fonte": "Openverse OAuth", "resultado": "fallback",
            "motivo": "token_oauth_rejeitado_ou_indisponivel",
            "status_http": status or "desconhecido",
            "tipo_erro": type(exc).__name__,
        })
        print(
            f"[Radar Images] OAuth Openverse indisponível | status={status or 'não informado'} | "
            f"tipo={type(exc).__name__} | detalhe={detalhe or 'sem corpo'}; "
            f"usando acesso anônimo por {espera}s",
            flush=True,
        )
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


def _buscar_imagem_pexels(
    nome: str, consultas: list[str], validar_url: bool = True,
    consulta_contexto: str = "", diagnosticos: list[dict[str, Any]] | None = None,
) -> dict[str, str] | None:
    """Fallback Pexels gratuito e opcional, ativado somente com chave configurada."""
    api_key = os.getenv("PEXELS_API_KEY", "").strip()
    if not api_key:
        _adicionar_diagnostico(diagnosticos, {
            "fonte": "Pexels", "resultado": "nao_configurado",
            "motivo": "PEXELS_API_KEY_ausente",
        })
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
            _adicionar_diagnostico(diagnosticos, {
                "fonte": "Pexels", "consulta": termo, "resultado": "erro",
                "motivo": f"{type(exc).__name__}: {str(exc)[:160]}",
            })
            print(f"[Radar Images] Pexels indisponível | tipo={type(exc).__name__}", flush=True)
            continue
        photos = (payload.get("photos") or []) if isinstance(payload, dict) else []
        if not photos:
            _adicionar_diagnostico(diagnosticos, {
                "fonte": "Pexels", "consulta": termo,
                "resultado": "sem_resultados", "motivo": "nenhuma_foto_compativel",
            })
        for photo in photos:
            if not isinstance(photo, dict):
                continue
            alt = str(photo.get("alt") or "").strip()
            corresponde, _ = _corresponde_ao_item(tokens, _tokens(alt), consulta_contexto)
            src = photo.get("src") or {}
            url_bruta = src.get("large2x") or src.get("large") or src.get("original")
            url = _https_publica(url_bruta)
            width, height = int(photo.get("width") or 0), int(photo.get("height") or 0)
            if not corresponde:
                _adicionar_diagnostico(diagnosticos, {
                    "fonte": "Pexels", "resultado": "reprovada",
                    "motivo": "correspondencia_semantica_reprovada",
                    "alt": alt[:180], "url": url_bruta,
                })
                continue
            if not url:
                _adicionar_diagnostico(diagnosticos, {
                    "fonte": "Pexels", "resultado": "reprovada",
                    "motivo": "url_nao_https_publica", "url": url_bruta,
                })
                continue
            if min(width, height) < 320:
                _adicionar_diagnostico(diagnosticos, {
                    "fonte": "Pexels", "resultado": "reprovada",
                    "motivo": "dimensoes_minimas_nao_atendidas",
                    "largura": width, "altura": height, "url": url,
                })
                continue
            if validar_url and not _validar_url_imagem(url):
                _adicionar_diagnostico(diagnosticos, {
                    "fonte": "Pexels", "resultado": "reprovada",
                    "motivo": "url_inacessivel_ou_formato_invalido", "url": url,
                })
                continue
            credito_url = _https_publica(photo.get("url"))
            if not credito_url:
                _adicionar_diagnostico(diagnosticos, {
                    "fonte": "Pexels", "resultado": "reprovada",
                    "motivo": "origem_da_imagem_nao_verificavel", "url": url,
                })
                continue
            return {
                "produto": nome, "nome": nome, "consulta": consulta_contexto, "imagem_url": url, "imagem_alt": (alt or nome)[:300],
                "imagem_fonte": "Pexels",
                "imagem_autor": str(photo.get("photographer") or "Autor não informado")[:180],
                "imagem_credito_url": credito_url,
                "imagem_licenca": "Pexels License",
                "imagem_licenca_url": "https://www.pexels.com/license/",
                "imagem_largura": str(width), "imagem_altura": str(height),
                "imagem_validacao_status": "aprovada",
                "imagem_validacao_motivo": "correspondencia_semantica; origem_verificada; HTTPS; formato_raster; dimensoes_minimas; licenca_pexels",
            }
    return None



def _consultar_openverse(
    termo: str,
    http_get,
    diagnosticos: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Consulta Openverse; renova uma vez token 401 e aplica retry limitado a falhas transitórias."""
    global _OPENVERSE_TOKEN, _OPENVERSE_TOKEN_EXPIRES_AT, _OPENVERSE_OAUTH_COOLDOWN_UNTIL
    global _OPENVERSE_COOLDOWN_UNTIL, _OPENVERSE_COOLDOWN_REASON
    if time.monotonic() < _OPENVERSE_COOLDOWN_UNTIL:
        raise RuntimeError(f"openverse_em_cooldown:{_OPENVERSE_COOLDOWN_REASON}")
    usar_oauth = True
    for tentativa in range(1, 4):
        headers = _openverse_headers(usar_oauth=usar_oauth, diagnosticos=diagnosticos)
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
            status = _status_http_exception(exc)
            if status == 401 and headers.get("Authorization") and usar_oauth:
                # Não repetir indefinidamente credenciais inválidas: tenta uma vez
                # sem bearer. O Openverse documenta acesso anônimo como suportado.
                _OPENVERSE_TOKEN = None
                _OPENVERSE_TOKEN_EXPIRES_AT = 0.0
                _OPENVERSE_OAUTH_COOLDOWN_UNTIL = time.monotonic() + 3600
                _adicionar_diagnostico(diagnosticos, {
                    "fonte": "Openverse API", "resultado": "fallback",
                    "motivo": "bearer_rejeitado_repeticao_anonima",
                    "status_http": 401,
                })
                usar_oauth = False
                print("[Radar Images] Openverse rejeitou o bearer; repetindo uma vez sem autenticação.", flush=True)
                continue
            retry_after = getattr(resposta, "headers", {}).get("Retry-After") if resposta is not None else None
            transitorio = status == 429 or (status is not None and 500 <= status <= 599)
            transitorio = transitorio or isinstance(
                exc, (requests.exceptions.Timeout, requests.exceptions.ConnectionError)
            )
            if transitorio and tentativa < 2:
                espera = min(30, _segundos_retry_http(retry_after, 2 ** tentativa))
                time.sleep(espera)
                continue
            if status in {401, 403}:
                detalhe = str(getattr(resposta, "text", "") or "").replace("\n", " ")[:180]
                modo = "anônimo" if not headers.get("Authorization") else "bearer"
                _adicionar_diagnostico(diagnosticos, {
                    "fonte": "Openverse API", "resultado": "reprovada",
                    "motivo": f"acesso_negado_{modo}",
                    "status_http": status,
                })
                print(
                    f"[Radar Images] Openverse rejeitou requisição | status={status} | "
                    f"modo={modo} | page_size=20 | detalhe={detalhe or 'sem corpo'}",
                    flush=True,
                )
                _OPENVERSE_COOLDOWN_UNTIL = time.monotonic() + 3600
                _OPENVERSE_COOLDOWN_REASON = f"http_{status}_{modo}"
            elif status == 429:
                _adicionar_diagnostico(diagnosticos, {
                    "fonte": "Openverse API", "resultado": "adiada",
                    "motivo": "limite_de_requisicoes",
                    "status_http": 429,
                })
                espera_cooldown = _segundos_retry_http(retry_after, 60)
                _OPENVERSE_COOLDOWN_UNTIL = time.monotonic() + min(24 * 60 * 60, espera_cooldown)
                _OPENVERSE_COOLDOWN_REASON = "http_429"
            elif transitorio:
                _adicionar_diagnostico(diagnosticos, {
                    "fonte": "Openverse API", "resultado": "adiada",
                    "motivo": "falha_transitoria",
                    "status_http": status or "indisponivel",
                    "tipo_erro": type(exc).__name__,
                })
                _OPENVERSE_COOLDOWN_UNTIL = time.monotonic() + 30
                _OPENVERSE_COOLDOWN_REASON = "falha_transitoria"
            elif status is None:
                _adicionar_diagnostico(diagnosticos, {
                    "fonte": "Openverse API", "resultado": "erro",
                    "motivo": "erro_sem_status_http",
                    "tipo_erro": type(exc).__name__,
                })
                _OPENVERSE_COOLDOWN_UNTIL = time.monotonic() + 60
                _OPENVERSE_COOLDOWN_REASON = "erro_sem_status_http"
            print(
                f"[Radar Images] Openverse falhou | status_http={status or 'indisponivel'} | "
                f"tipo={type(exc).__name__} | detalhe={str(exc)[:160]}; fallback habilitado",
                flush=True,
            )
            raise
    raise RuntimeError("limite_de_tentativas_openverse_atingido")


def _buscar_imagem_original_da_fonte(
    nome: str,
    consulta: str,
    evidencias_fontes: list[dict[str, Any]] | None,
    validar_url: bool,
) -> dict[str, str] | None:
    """Prioriza imagem da fonte primária somente com licença explícita e verificável."""
    tokens = _tokens(nome)
    for evidencia in evidencias_fontes or []:
        if not isinstance(evidencia, dict) or not evidencia.get("fonte_extraida"):
            continue
        papel = str(evidencia.get("source_role") or evidencia.get("papel_fonte") or "").strip().lower()
        if papel not in {"primary", "primaria", "fonte_primaria"}:
            continue
        licenca = _licenca_commons(evidencia.get("imagem_licenca"))
        licenca_url = _https_publica(evidencia.get("imagem_licenca_url"))
        if (
            licenca not in LICENCAS_PERMITIDAS
            or not _licenca_cc_url_verificavel(licenca_url, licenca)
        ):
            continue
        url = _https_publica(evidencia.get("imagem_original_url") or evidencia.get("imagem_url"))
        if not url:
            continue
        try:
            largura = int(evidencia.get("imagem_largura") or 0)
            altura = int(evidencia.get("imagem_altura") or 0)
        except (TypeError, ValueError):
            continue
        if min(largura, altura) < 320:
            continue
        alt = str(evidencia.get("imagem_alt") or "").strip()
        corresponde, _ = _corresponde_ao_item(tokens, _tokens(alt))
        if not corresponde:
            continue
        if validar_url and not _validar_url_imagem(url):
            continue
        pagina_fonte = _https_publica(evidencia.get("imagem_link") or evidencia.get("url"))
        if not pagina_fonte:
            continue
        host = (urlsplit(pagina_fonte).hostname or "fonte original").removeprefix("www.")
        return {
            "produto": nome,
            "nome": nome,
            "consulta": consulta,
            "imagem_url": url,
            "imagem_alt": alt[:300],
            "imagem_fonte": f"Fonte original: {host}",
            "imagem_autor": str(evidencia.get("imagem_autor") or evidencia.get("autor_fonte") or "Autor não informado")[:180],
            "imagem_credito_url": pagina_fonte,
            "imagem_licenca": licenca,
            "imagem_licenca_url": licenca_url,
            "imagem_largura": str(largura),
            "imagem_altura": str(altura),
            "imagem_validacao_status": "aprovada",
            "imagem_validacao_motivo": "fonte_primaria; licenca_explicita_verificada; correspondencia_semantica; HTTPS; formato_raster; dimensoes_minimas",
        }
    return None


def buscar_imagem_item(
    nome: str, consulta: str, http_get=requests.get,
    validar_url: bool | None = None,
    diagnosticos: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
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
    melhor: tuple[tuple[int, int], dict[str, Any]] | None = None
    erro_servico: Exception | None = None
    diagnosticos = diagnosticos if diagnosticos is not None else []

    for termo in consultas:
        try:
            payload = _consultar_openverse(termo, http_get, diagnosticos)
        except Exception as exc:
            erro_servico = exc
            status = _status_http_exception(exc)
            _adicionar_diagnostico(diagnosticos, {
                "fonte": "Openverse", "consulta": termo, "resultado": "erro",
                "status_http": status, "motivo": f"{type(exc).__name__}: {str(exc)[:160]}",
            })
            print(
                f"[Radar Images] Openverse falhou | status_http={status or 'indisponivel'} | "
                f"tipo={type(exc).__name__}; fallback habilitado",
                flush=True,
            )
            continue

        results = payload.get("results", []) if isinstance(payload, dict) else []
        if not results:
            _adicionar_diagnostico(diagnosticos, {
                "fonte": "Openverse", "consulta": termo,
                "resultado": "sem_resultados", "motivo": "nenhum_resultado_compativel",
            })
            print(
                f"[Radar Images] Openverse sem resultados | consulta={termo[:100]}",
                flush=True,
            )
        for item in results:
            if not isinstance(item, dict):
                continue
            url_bruta = item.get("url") or item.get("thumbnail")
            url = _https_publica(url_bruta)
            if not url:
                _adicionar_diagnostico(diagnosticos, {
                    "fonte": "Openverse", "resultado": "reprovada",
                    "motivo": "url_nao_https_publica", "url": url_bruta,
                })
                continue
            licenca = str(item.get("license") or "").strip().lower()
            licenca_url = _https_publica(item.get("license_url"))
            if (
                licenca not in LICENCAS_PERMITIDAS
                or not _licenca_cc_url_verificavel(licenca_url, licenca)
            ):
                _adicionar_diagnostico(diagnosticos, {
                    "fonte": "Openverse", "resultado": "reprovada",
                    "motivo": "licenca_ausente_nao_permitida_ou_url_nao_verificavel",
                    "licenca": licenca or "não informada", "licenca_url": licenca_url,
                    "url": url, "credito_url": item.get("foreign_landing_url"),
                })
                continue
            largura, altura = int(item.get("width") or 0), int(item.get("height") or 0)
            if min(largura, altura) < 320:
                _adicionar_diagnostico(diagnosticos, {
                    "fonte": "Openverse", "resultado": "reprovada",
                    "motivo": "dimensoes_minimas_nao_atendidas",
                    "largura": largura, "altura": altura, "url": url,
                    "licenca": licenca,
                })
                continue

            texto = " ".join(
                str(item.get(key) or "")
                for key in ("title", "alt", "description")
            )
            encontrados = _tokens(texto)
            corresponde, cobertura = _corresponde_ao_item(tokens, encontrados, consulta)
            if not corresponde:
                _adicionar_diagnostico(diagnosticos, {
                    "fonte": "Openverse", "resultado": "reprovada",
                    "motivo": "correspondencia_semantica_reprovada",
                    "alt": texto[:180], "url": url, "licenca": licenca,
                })
                continue

            credito_url = _https_publica(item.get("foreign_landing_url"))
            if not credito_url:
                _adicionar_diagnostico(diagnosticos, {
                    "fonte": "Openverse", "resultado": "reprovada",
                    "motivo": "origem_da_imagem_nao_verificavel",
                    "url": url, "licenca": licenca, "licenca_url": licenca_url,
                })
                continue
            imagem = {
                "produto": nome,
                "nome": nome,
                "consulta": consulta,
                "imagem_url": url,
                "imagem_alt": str(item.get("alt") or item.get("title") or nome)[:300],
                "imagem_fonte": "Openverse",
                "imagem_autor": str(item.get("creator") or "Autor não informado")[:180],
                "imagem_credito_url": credito_url,
                "imagem_licenca": licenca,
                "imagem_licenca_url": licenca_url,
                "imagem_largura": str(largura),
                "imagem_altura": str(altura),
                "imagem_validacao_status": "aprovada",
                "imagem_validacao_motivo": "correspondencia_semantica; HTTPS; formato_raster; dimensoes_minimas; licenca_permitida",
            }
            # Prioriza metadados que identificam mais termos do nome solicitado.
            pontuacao = (cobertura, int(bool(_tokens(str(item.get("title") or "")) & tokens)))
            if cobertura == len(tokens):
                if validar_url and not _validar_url_imagem(url):
                    _adicionar_diagnostico(diagnosticos, {
                        "fonte": "Openverse", "resultado": "reprovada",
                        "motivo": "url_inacessivel_ou_formato_invalido",
                        "url": url, "licenca": licenca,
                    })
                    print("[Radar Images] URL Openverse inacessível ou formato inválido.", flush=True)
                    continue
                imagem["imagem_diagnosticos_alternativas"] = list(diagnosticos[:40])
                return imagem
            if melhor is None or pontuacao > melhor[0]:
                melhor = (pontuacao, imagem)

    if melhor is not None:
        if not validar_url or _validar_url_imagem(melhor[1]["imagem_url"]):
            melhor[1]["imagem_diagnosticos_alternativas"] = list(diagnosticos[:40])
            return melhor[1]
        _adicionar_diagnostico(diagnosticos, {
            "fonte": "Openverse", "resultado": "reprovada",
            "motivo": "melhor_resultado_inacessivel_ou_formato_invalido",
            "url": melhor[1].get("imagem_url"), "licenca": melhor[1].get("imagem_licenca"),
        })
        print("[Radar Images] Melhor resultado Openverse reprovado na validação HTTP/formato.", flush=True)

    commons = _buscar_imagem_commons(
        nome, consultas, http_get=http_get, consulta_contexto=consulta,
        diagnosticos=diagnosticos,
    )
    if commons is not None:
        if not validar_url or _validar_url_imagem(commons["imagem_url"]):
            commons["imagem_diagnosticos_alternativas"] = list(diagnosticos[:40])
            return commons
        _adicionar_diagnostico(diagnosticos, {
            "fonte": "Wikimedia Commons", "resultado": "reprovada",
            "motivo": "url_inacessivel_ou_formato_invalido",
            "url": commons.get("imagem_url"), "licenca": commons.get("imagem_licenca"),
        })
        print("[Radar Images] Imagem Commons reprovada na validação HTTP/formato.", flush=True)
    else:
        _adicionar_diagnostico(diagnosticos, {
            "fonte": "Wikimedia Commons", "resultado": "sem_imagem_aprovada",
            "motivo": "nenhuma_imagem_compativel_com_licenca_e_relevancia",
        })
    pexels = _buscar_imagem_pexels(
        nome, consultas, validar_url=validar_url, consulta_contexto=consulta,
        diagnosticos=diagnosticos,
    )
    if pexels is not None:
        pexels["imagem_diagnosticos_alternativas"] = list(diagnosticos[:40])
        return pexels
    if erro_servico is not None:
        raise RadarImageError(
            f"openverse_indisponivel_commons_sem_correspondencia:{nome}", diagnosticos
        ) from erro_servico
    raise RadarImageError(f"imagem_especifica_nao_encontrada:{nome}", diagnosticos)


def buscar_imagens_radar(
    itens: list[dict[str, Any]],
    http_get=requests.get,
    validar_url: bool | None = None,
    evidencias_fontes: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Exige uma imagem correspondente e mantém auditoria das alternativas avaliadas."""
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
        diagnosticos_item: list[dict[str, Any]] = []
        for tentativa in range(1, 3):
            consulta_tentativa = consulta if tentativa == 1 else f"{consulta} fotografia tecnologia"
            try:
                validar_url_efetiva = (
                    http_get is requests.get if validar_url is None else bool(validar_url)
                )
                imagem = _buscar_imagem_original_da_fonte(
                    nome, consulta_tentativa, evidencias_fontes, validar_url_efetiva
                )
                if imagem is None:
                    for evidencia in evidencias_fontes or []:
                        papel = str(
                            evidencia.get("source_role") or evidencia.get("papel_fonte") or ""
                        ).strip().lower()
                        url_original = (
                            evidencia.get("imagem_original_url") or evidencia.get("imagem_url")
                        )
                        if papel not in {"primary", "primaria", "fonte_primaria"} or not url_original:
                            continue
                        licenca = _licenca_commons(evidencia.get("imagem_licenca"))
                        licenca_url = _https_publica(evidencia.get("imagem_licenca_url"))
                        try:
                            largura = int(evidencia.get("imagem_largura") or 0)
                            altura = int(evidencia.get("imagem_altura") or 0)
                        except (TypeError, ValueError):
                            largura, altura = 0, 0
                        alt = str(evidencia.get("imagem_alt") or "")
                        corresponde, _ = _corresponde_ao_item(
                            _tokens(nome), _tokens(alt), consulta_tentativa
                        )
                        motivo = (
                            "licenca_ausente_ou_nao_verificavel"
                            if licenca not in LICENCAS_PERMITIDAS or not licenca_url else
                            "dimensoes_minimas_nao_atendidas"
                            if min(largura, altura) < 320 else
                            "correspondencia_semantica_reprovada"
                            if not corresponde else
                            "imagem_original_nao_acessivel_ou_formato_invalido"
                        )
                        _adicionar_diagnostico(diagnosticos_item, {
                            "fonte": evidencia.get("fonte") or evidencia.get("source_name")
                                or evidencia.get("url") or "fonte primária",
                            "resultado": "reprovada",
                            "motivo": motivo,
                            "url": url_original,
                            "licenca": evidencia.get("imagem_licenca") or "não informada",
                            "licenca_url": evidencia.get("imagem_licenca_url"),
                            "alt": alt[:180],
                        })
                    imagem = buscar_imagem_item(
                        nome, consulta_tentativa, http_get=http_get,
                        validar_url=validar_url, diagnosticos=diagnosticos_item,
                    )
                if imagem is not None:
                    imagem["imagem_diagnosticos_alternativas"] = list(diagnosticos_item[:40])
                break
            except RadarImageError as exc:
                erro_final = exc
                for diagnostico in getattr(exc, "diagnosticos", []):
                    _adicionar_diagnostico(diagnosticos_item, diagnostico)
                print(
                    f"[Radar Images] Tentativa {tentativa}/2 reprovada | item={nome[:100]} | motivo={str(exc)[:180]}",
                    flush=True,
                )
                if tentativa < 2:
                    time.sleep(2 ** tentativa)
        if imagem is None:
            raise RadarImageError(
                f"imagem_nao_aprovada_apos_2_tentativas:{nome}:{erro_final}",
                diagnosticos_item,
            )
        imagens.append(imagem)
    if len(imagens) != len(itens):
        raise RadarImageError("quantidade_de_imagens_incompleta")
    return imagens
