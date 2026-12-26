"""Extração segura de conteúdo editorial de URLs públicas.

Reaproveita o extrator do PR #15. A conexão usa os endereços DNS validados
diretamente e cada redirecionamento é validado novamente, evitando SSRF e
DNS rebinding.
"""
from __future__ import annotations

import http.client
import re
import json
import ipaddress
import socket
import ssl
from urllib.parse import urljoin, urlsplit

try:
    import trafilatura
except ImportError:  # dependência opcional para manter imports do projeto seguros
    trafilatura = None

try:
    from lxml import html as lxml_html
except ImportError:
    lxml_html = None

MAX_DOWNLOAD_BYTES = 2 * 1024 * 1024
MAX_CONTENT_CHARS = 12_000
MAX_REDIRECTS = 3
TIMEOUT_SECONDS = 10
USER_AGENT = "Mozilla/5.0 (compatible; DigitalTechResearchBot/1.0; +https://digitaltech.digital/)"
_REDIRECT_STATUS = {301, 302, 303, 307, 308}
_ALLOWED_CONTENT_TYPES = {"text/html", "application/xhtml+xml", "text/plain"}


class SourceExtractionError(ValueError):
    """Falha controlada do extrator, sem expor URLs ou dados de rede."""


def _validar_url_publica(url: str) -> tuple[str, int, list[str]]:
    if not isinstance(url, str) or not url.strip() or len(url) > 4096:
        raise SourceExtractionError("url_invalida")
    parsed = urlsplit(url.strip())
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"} or parsed.username or parsed.password or not parsed.hostname:
        raise SourceExtractionError("url_invalida")
    host = parsed.hostname.rstrip(".").lower()
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".test")):
        raise SourceExtractionError("destino_local_bloqueado")
    try:
        port = parsed.port or (443 if scheme == "https" else 80)
    except ValueError as exc:
        raise SourceExtractionError("porta_invalida") from exc
    if port != (443 if scheme == "https" else 80):
        raise SourceExtractionError("porta_nao_permitida")
    try:
        addresses = {str(ipaddress.ip_address(host))}
    except ValueError:
        try:
            records = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except (OSError, socket.gaierror) as exc:
            raise SourceExtractionError("dns_indisponivel") from exc
        addresses = {record[4][0].split("%", 1)[0] for record in records}
    if not addresses:
        raise SourceExtractionError("dns_sem_endereco")
    for address_text in addresses:
        try:
            address = ipaddress.ip_address(address_text)
        except ValueError as exc:
            raise SourceExtractionError("endereco_invalido") from exc
        if not address.is_global:
            raise SourceExtractionError("destino_nao_publico")
    return url.strip(), port, sorted(addresses)


def _baixar_html_seguro(url: str) -> tuple[str, str]:
    atual = url
    for tentativa in range(MAX_REDIRECTS + 1):
        atual, port, addresses = _validar_url_publica(atual)
        parsed = urlsplit(atual)
        host = parsed.hostname or ""
        target = parsed.path or "/"
        if parsed.query:
            target += f"?{parsed.query}"
        response = None
        connection = None
        last_error = None
        for address in addresses:
            raw_socket = None
            try:
                raw_socket = socket.create_connection((address, port), timeout=TIMEOUT_SECONDS)
                if parsed.scheme.lower() == "https":
                    context = ssl.create_default_context()
                    tls_socket = context.wrap_socket(raw_socket, server_hostname=host)
                    raw_socket = None
                    connection = http.client.HTTPSConnection(host, port, timeout=TIMEOUT_SECONDS, context=context)
                    connection.sock = tls_socket
                else:
                    connection = http.client.HTTPConnection(host, port, timeout=TIMEOUT_SECONDS)
                    connection.sock = raw_socket
                    raw_socket = None
                host_header = f"[{host}]" if ":" in host else host
                connection.putrequest("GET", target, skip_host=True, skip_accept_encoding=True)
                connection.putheader("Host", host_header)
                connection.putheader("User-Agent", USER_AGENT)
                connection.putheader("Accept", "text/html,application/xhtml+xml,text/plain;q=0.8")
                connection.putheader("Accept-Encoding", "identity")
                connection.putheader("Connection", "close")
                connection.endheaders()
                response = connection.getresponse()
                break
            except (OSError, ssl.SSLError, http.client.HTTPException) as exc:
                last_error = exc
                if connection is not None:
                    connection.close()
                elif raw_socket is not None:
                    raw_socket.close()
                connection = None
        if response is None or connection is None:
            raise SourceExtractionError("falha_de_conexao") from last_error
        try:
            if response.status in _REDIRECT_STATUS:
                destino = response.getheader("Location")
                if not destino or tentativa >= MAX_REDIRECTS:
                    raise SourceExtractionError("redirecionamento_invalido")
                atual = urljoin(atual, destino)
                continue
            if response.status < 200 or response.status >= 300:
                raise SourceExtractionError("resposta_http_nao_suportada")
            content_type = response.getheader("Content-Type", "").split(";", 1)[0].strip().lower()
            if content_type not in _ALLOWED_CONTENT_TYPES:
                raise SourceExtractionError("tipo_de_conteudo_nao_suportado")
            tamanho = response.getheader("Content-Length")
            if tamanho and tamanho.isdigit() and int(tamanho) > MAX_DOWNLOAD_BYTES:
                raise SourceExtractionError("pagina_muito_grande")
            partes, total = [], 0
            while True:
                bloco = response.read(64 * 1024)
                if not bloco:
                    break
                total += len(bloco)
                if total > MAX_DOWNLOAD_BYTES:
                    raise SourceExtractionError("pagina_muito_grande")
                partes.append(bloco)
            charset = response.headers.get_content_charset() or "utf-8"
            try:
                html = b"".join(partes).decode(charset, errors="replace")
            except LookupError:
                html = b"".join(partes).decode("utf-8", errors="replace")
            return html, atual
        finally:
            connection.close()
    raise SourceExtractionError("redirecionamento_invalido")




def _extrair_com_obscura(url: str, max_chars: int = MAX_CONTENT_CHARS) -> dict | None:
    """Obscura permanece desativado até existir isolamento de rede por navegação.

    A validação DNS do extrator HTTP não protege um navegador externo que faça
    novas resoluções DNS ou siga redirecionamentos. Não existe flag de ambiente
    capaz de reativar este fallback de forma insegura.
    """
    return None


def _extrair_texto_html_semantico(html: str) -> str:
    """Fallback real de conteúdo: article/main e parágrafos, nunca só metadados."""
    if lxml_html is None:
        return ""
    try:
        documento = lxml_html.fromstring(html)
        json_ld = []
        for script in documento.xpath("//script[@type='application/ld+json']"):
            try:
                json_ld.append(json.loads(script.text or ""))
            except (TypeError, ValueError):
                continue
        remover = documento.xpath(
            "//script|//style|//noscript|//nav|//header|//footer|//aside|"
            "//form|//iframe|//svg"
        )
        for no in remover:
            pai = no.getparent()
            if pai is not None:
                pai.remove(no)

        # Remove componentes de navegação, publicidade, comentários e recomendações.
        for no in documento.xpath("//*[@id or @class]"):
            identificadores = f"{no.get('id', '')} {no.get('class', '')}".lower()
            if any(token in identificadores for token in (
                "navigation", "navbar", "sidebar", "related", "comments",
                "cookie", "advert", "social-share", "breadcrumb", "site-menu",
            )):
                pai = no.getparent()
                if pai is not None:
                    pai.remove(no)

        candidatos = documento.xpath(
            "//article|//main|//*[@role='main']|//*[@itemprop='articleBody']"
        )
        if not candidatos:
            candidatos = documento.xpath("//body") or [documento]

        melhor = ""
        for raiz in candidatos:
            blocos = raiz.xpath(
                ".//p|.//h1|.//h2|.//h3|.//h4|.//li|.//blockquote|.//pre"
            )
            partes = []
            vistos = set()
            for bloco in blocos:
                texto = " ".join(bloco.text_content().split())
                if len(texto) < 45 or texto in vistos:
                    continue
                vistos.add(texto)
                partes.append(texto)
            candidato = "\n\n".join(partes)
            if len(candidato) > len(melhor):
                melhor = candidato

        if len(melhor) >= 300:
            return melhor

        # Alguns portais publicam o corpo editorial em JSON-LD articleBody.
        def procurar_article_body(valor):
            if isinstance(valor, dict):
                corpo = valor.get("articleBody")
                if isinstance(corpo, str) and len(corpo.strip()) >= 300:
                    return corpo.strip()
                for filho in valor.values():
                    encontrado = procurar_article_body(filho)
                    if encontrado:
                        return encontrado
            elif isinstance(valor, list):
                for filho in valor:
                    encontrado = procurar_article_body(filho)
                    if encontrado:
                        return encontrado
            return ""

        for estruturado in json_ld:
            corpo = procurar_article_body(estruturado)
            if corpo:
                return " ".join(corpo.split())
        return melhor
    except Exception:
        return ""


def extrair_conteudo_fonte(url: str, max_chars: int = MAX_CONTENT_CHARS) -> dict:
    try:
        limite = max(500, min(int(max_chars), MAX_CONTENT_CHARS))
    except (TypeError, ValueError):
        limite = MAX_CONTENT_CHARS
    if trafilatura is None:
        return {"fonte_extraida": False, "erro_extracao": "servico_extracao_indisponivel"}
    try:
        html, url_final = _baixar_html_seguro(url)
        texto = trafilatura.extract(html, url=url_final, include_comments=False, include_tables=True, deduplicate=True)
        metadados = trafilatura.extract_metadata(html, default_url=url_final)
        conteudo = (texto or "").strip()
        metodo = "trafilatura"
        if len(conteudo) < 300:
            # Segunda passagem favorece recuperação em páginas com marcação
            # editorial menos convencional. Continua exigindo corpo real >=300
            # caracteres; metadados/snippets não são aceitos como evidência.
            texto_recall = trafilatura.extract(
                html,
                url=url_final,
                include_comments=False,
                include_tables=True,
                deduplicate=True,
                favor_recall=True,
            )
            texto_recall = (texto_recall or "").strip()
            if len(texto_recall) > len(conteudo):
                conteudo = texto_recall
                metodo = "trafilatura_recall"
        if len(conteudo) < 300:
            alternativo = _extrair_texto_html_semantico(html)
            if len(alternativo) > len(conteudo):
                conteudo = alternativo
                metodo = "html_semantico"
        if len(conteudo) < 300:
            return {"fonte_extraida": False, "erro_extracao": "conteudo_principal_nao_identificado"}
        return {
            "fonte_extraida": True,
            "metodo_extracao": metodo,
            "conteudo_fonte": conteudo[:limite],
            "conteudo_fonte_truncado": len(conteudo) > limite,
            "titulo_fonte": getattr(metadados, "title", None),
            "autor_fonte": getattr(metadados, "author", None),
            "data_fonte": getattr(metadados, "date", None),
            "site_fonte": getattr(metadados, "sitename", None),
            "url_canonica_fonte": getattr(metadados, "url", None) or url_final,
            "erro_extracao": None,
        }
    except SourceExtractionError as exc:
        return {"fonte_extraida": False, "erro_extracao": str(exc)}
    except Exception:
        return {"fonte_extraida": False, "erro_extracao": "falha_inesperada_na_extracao"}


def extrair_og_image_segura(url: str) -> dict:
    """Lê og:image usando o mesmo download validado do extrator editorial."""
    try:
        html, url_final = _baixar_html_seguro(url)
        match = re.search(
            r'<meta[^>]+(?:property|name)=["\']og:image["\'][^>]+content=["\']([^"\']+)',
            html,
            re.IGNORECASE,
        ) or re.search(
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']og:image["\']',
            html,
            re.IGNORECASE,
        )
        if not match:
            return {}
        imagem_url = urljoin(url_final, match.group(1).strip())
        _validar_url_publica(imagem_url)
        alt_match = re.search(
            r'<meta[^>]+(?:property|name)=["\']og:image:alt["\'][^>]+content=["\']([^"\']*)',
            html,
            re.IGNORECASE,
        )
        return {
            "imagem_url": imagem_url,
            "imagem_original_url": imagem_url,
            "imagem_alt": alt_match.group(1).strip() if alt_match else None,
            "imagem_fonte": "og:image",
            "imagem_autor": None,
            "imagem_link": url_final,
            "imagem_query": None,
        }
    except SourceExtractionError:
        return {}
    except Exception:
        return {}
