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


def _atributos_tag_html(tag: str) -> dict[str, str]:
    atributos = {}
    padrao = r"""([a-zA-Z_:][a-zA-Z0-9_:.-]*)\s*=\s*(?:"([^"]*)"|'([^']*)')"""
    for nome, duplo, simples in re.findall(padrao, tag):
        atributos[nome.lower()] = (duplo or simples or "").strip()
    return atributos


def _normalizar_licenca_cc(valor: str) -> str | None:
    texto = str(valor or "").strip().lower()
    if not texto or "noncommercial" in texto or "-nc" in texto:
        return None
    if "publicdomain/zero" in texto or "creativecommons.org/publicdomain/zero" in texto or "cc0" in texto:
        return "cc0"
    if "publicdomain/mark" in texto or "creativecommons.org/publicdomain/mark" in texto or "public domain" in texto:
        return "pdm"
    if "by-sa" in texto or "attribution-sharealike" in texto:
        return "by-sa"
    if "by-nd" in texto or "attribution-noderivatives" in texto:
        return "by-nd"
    if "creativecommons.org/licenses/by/" in texto or re.search(r"\bcc\s*by(?:\s|[-0-9])", texto):
        return "by"
    return None


def _metadados_licenca_autor(
    html: str, url_final: str, imagem_url: str
) -> tuple[str | None, str | None, str | None]:
    """Aceita licença somente quando vinculada explicitamente à imagem."""
    candidatos_licenca = []
    autor_imagem = None
    for bruto in re.findall(r"<meta\b[^>]*>", html, re.IGNORECASE):
        attrs = _atributos_tag_html(bruto)
        nome = (attrs.get("property") or attrs.get("name") or "").lower()
        if nome in {
            "og:image:license", "image:license", "image_license",
            "twitter:image:license",
        }:
            candidatos_licenca.append(attrs.get("content") or "")
        if nome in {"og:image:author", "image:author", "twitter:image:creator"}:
            autor_imagem = autor_imagem or attrs.get("content")

    for bruto in re.findall(
        r"<script\b[^>]*type=[\"\']application/ld\+json[\"\'][^>]*>(.*?)</script\s*>",
        html, re.IGNORECASE | re.DOTALL,
    ):
        try:
            estruturado = json.loads(bruto.strip())
        except (TypeError, ValueError):
            continue

        def percorrer(valor):
            nonlocal autor_imagem
            if isinstance(valor, dict):
                tipos = valor.get("@type") or []
                tipos = [tipos] if isinstance(tipos, str) else tipos
                eh_imagem = any(str(tipo).casefold() == "imageobject" for tipo in tipos)
                if eh_imagem:
                    referencia = (
                        valor.get("contentUrl") or valor.get("url")
                        or valor.get("@id") or ""
                    )
                    referencia = urljoin(url_final, str(referencia).strip())
                    if referencia == imagem_url:
                        licenca = valor.get("license")
                        if isinstance(licenca, str):
                            candidatos_licenca.append(licenca)
                        elif isinstance(licenca, dict):
                            candidatos_licenca.append(
                                licenca.get("url") or licenca.get("@id") or ""
                            )
                        autor = valor.get("author") or valor.get("creator")
                        if isinstance(autor, str):
                            autor_imagem = autor_imagem or autor
                        elif isinstance(autor, dict):
                            autor_imagem = autor_imagem or autor.get("name")
                        elif isinstance(autor, list):
                            nomes = [
                                item.get("name") if isinstance(item, dict) else item
                                for item in autor
                            ]
                            autor_imagem = autor_imagem or ", ".join(
                                str(item) for item in nomes if item
                            )
                for filho in valor.values():
                    percorrer(filho)
            elif isinstance(valor, list):
                for filho in valor:
                    percorrer(filho)

        percorrer(estruturado)

    for candidato in candidatos_licenca:
        url_licenca = str(candidato or "").strip()
        try:
            parsed = urlsplit(url_licenca)
        except ValueError:
            continue
        if (
            parsed.scheme.lower() != "https"
            or parsed.hostname not in {"creativecommons.org", "www.creativecommons.org"}
        ):
            continue
        licenca = _normalizar_licenca_cc(url_licenca)
        if licenca:
            return licenca, url_licenca, str(autor_imagem).strip() if autor_imagem else None
    return None, None, str(autor_imagem).strip() if autor_imagem else None

def extrair_og_image_segura(url: str) -> dict:
    """Extrai og:image e seus metadados; licença ausente nunca é presumida."""
    try:
        html, url_final = _baixar_html_seguro(url)
        meta_tags = [
            _atributos_tag_html(tag)
            for tag in re.findall(r"<meta\b[^>]*>", html, re.IGNORECASE)
        ]
        metadados = {}
        for attrs in meta_tags:
            chave = (attrs.get("property") or attrs.get("name") or "").lower()
            if chave:
                metadados[chave] = attrs.get("content") or ""
        imagem_url = metadados.get("og:image") or metadados.get("og:image:url")
        if not imagem_url:
            return {}
        imagem_url = urljoin(url_final, imagem_url.strip())
        _validar_url_publica(imagem_url)
        licenca, licenca_url, autor = _metadados_licenca_autor(html, url_final, imagem_url)
        largura = metadados.get("og:image:width") or metadados.get("twitter:image:width")
        altura = metadados.get("og:image:height") or metadados.get("twitter:image:height")
        return {
            "imagem_url": imagem_url,
            "imagem_original_url": imagem_url,
            "imagem_alt": metadados.get("og:image:alt") or metadados.get("twitter:image:alt") or None,
            "imagem_fonte": "og:image",
            "imagem_autor": autor,
            "imagem_link": url_final,
            "imagem_query": None,
            "imagem_licenca": licenca,
            "imagem_licenca_url": licenca_url,
            "imagem_largura": largura,
            "imagem_altura": altura,
        }
    except SourceExtractionError:
        return {}
    except Exception:
        return {}
