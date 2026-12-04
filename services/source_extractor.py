"""Extração segura de conteúdo editorial de URLs públicas."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urljoin, urlsplit

import requests
import trafilatura


MAX_DOWNLOAD_BYTES = 2 * 1024 * 1024
MAX_CONTENT_CHARS = 12_000
MAX_REDIRECTS = 3
TIMEOUT = (4, 10)
USER_AGENT = (
    "Mozilla/5.0 (compatible; DigitalTechResearchBot/1.0; "
    "+https://digitaltech.digital/)"
)
_REDIRECT_STATUS = {301, 302, 303, 307, 308}
_ALLOWED_CONTENT_TYPES = {"text/html", "application/xhtml+xml", "text/plain"}


class SourceExtractionError(ValueError):
    """Falha controlada do extrator, sem expor URLs ou dados de rede."""


def _validar_url_publica(url: str) -> tuple[str, int]:
    if not isinstance(url, str) or not url.strip() or len(url) > 4096:
        raise SourceExtractionError("url_invalida")

    parsed = urlsplit(url.strip())
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"}:
        raise SourceExtractionError("esquema_nao_permitido")
    if parsed.username or parsed.password or not parsed.hostname:
        raise SourceExtractionError("url_invalida")

    host = parsed.hostname.rstrip(".").lower()
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".test")):
        raise SourceExtractionError("destino_local_bloqueado")

    try:
        port = parsed.port or (443 if scheme == "https" else 80)
    except ValueError as exc:
        raise SourceExtractionError("porta_invalida") from exc

    expected_port = 443 if scheme == "https" else 80
    if port != expected_port:
        raise SourceExtractionError("porta_nao_permitida")

    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        try:
            records = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except (OSError, socket.gaierror) as exc:
            raise SourceExtractionError("dns_indisponivel") from exc
        addresses = {record[4][0].split("%", 1)[0] for record in records}
    else:
        addresses = {str(address)}

    if not addresses:
        raise SourceExtractionError("dns_sem_endereco")

    for address_text in addresses:
        try:
            address = ipaddress.ip_address(address_text)
        except ValueError as exc:
            raise SourceExtractionError("endereco_invalido") from exc
        if not address.is_global:
            raise SourceExtractionError("destino_nao_publico")

    return url.strip(), port


def _baixar_html_seguro(url: str) -> tuple[str, str]:
    """Baixa HTML público, revalidando cada redirecionamento e limitando bytes."""
    atual = url
    with requests.Session() as session:
        session.trust_env = False
        session.headers.update({
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,text/plain;q=0.8",
        })

        for tentativa in range(MAX_REDIRECTS + 1):
            atual, _ = _validar_url_publica(atual)
            try:
                resposta = session.get(atual, timeout=TIMEOUT, allow_redirects=False, stream=True)
            except requests.RequestException as exc:
                raise SourceExtractionError("falha_de_rede") from exc

            if resposta.status_code in _REDIRECT_STATUS:
                destino = resposta.headers.get("Location")
                resposta.close()
                if not destino or tentativa >= MAX_REDIRECTS:
                    raise SourceExtractionError("redirecionamento_invalido")
                atual = urljoin(atual, destino)
                continue

            try:
                if resposta.status_code < 200 or resposta.status_code >= 300:
                    raise SourceExtractionError("resposta_http_nao_suportada")

                content_type = resposta.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
                if content_type not in _ALLOWED_CONTENT_TYPES:
                    raise SourceExtractionError("tipo_de_conteudo_nao_suportado")

                tamanho = resposta.headers.get("Content-Length")
                if tamanho and tamanho.isdigit() and int(tamanho) > MAX_DOWNLOAD_BYTES:
                    raise SourceExtractionError("pagina_muito_grande")

                partes = []
                total = 0
                for bloco in resposta.iter_content(chunk_size=64 * 1024):
                    if not bloco:
                        continue
                    total += len(bloco)
                    if total > MAX_DOWNLOAD_BYTES:
                        raise SourceExtractionError("pagina_muito_grande")
                    partes.append(bloco)

                codificacao = resposta.encoding or "utf-8"
                try:
                    html = b"".join(partes).decode(codificacao, errors="replace")
                except LookupError:
                    html = b"".join(partes).decode("utf-8", errors="replace")
                return html, atual
            finally:
                resposta.close()

    raise SourceExtractionError("redirecionamento_invalido")


def extrair_conteudo_fonte(url: str, max_chars: int = MAX_CONTENT_CHARS) -> dict:
    """Extrai texto principal e metadados; falhas não bloqueiam o pipeline RSS."""
    try:
        limite = max(500, min(int(max_chars), MAX_CONTENT_CHARS))
    except (TypeError, ValueError):
        limite = MAX_CONTENT_CHARS

    try:
        html, url_final = _baixar_html_seguro(url)
        texto = trafilatura.extract(
            html,
            url=url_final,
            include_comments=False,
            include_tables=True,
            deduplicate=True,
        )
        metadados = trafilatura.extract_metadata(html, default_url=url_final)
        conteudo = (texto or "").strip()
        if not conteudo:
            return {
                "fonte_extraida": False,
                "erro_extracao": "conteudo_principal_nao_identificado",
            }

        return {
            "fonte_extraida": True,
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
