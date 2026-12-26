"""Classificação determinística e conservadora de fontes editoriais."""
from __future__ import annotations

from urllib.parse import urlsplit

import tldextract


_EXTRATOR_DOMINIO = tldextract.TLDExtract(
    suffix_list_urls=(),
    include_psl_private_domains=True,
)
DOMINIOS_PRIMARIOS = {
    "nist.gov", "cisa.gov", "cve.org", "mitre.org", "arxiv.org",
    "docs.python.org", "developer.mozilla.org", "github.com",
    "learn.microsoft.com", "docs.microsoft.com", "cloud.google.com",
    "aws.amazon.com", "developers.cloudflare.com", "microsoft.com",
    "github.blog", "cloudflare.com", "google.com", "googleblog.com",
    "blog.google", "googleprojectzero.blogspot.com", "letsencrypt.org",
    "rfc-editor.org", "censys.com", "googlesource.com", "mozilla.org",
    "owasp.github.io", "owasp.org", "certificate.transparency.dev", "projectzero.google",
    "docs.nestjs.com", "nestjs.com", "qdrant.tech", "qdrant.io", "docs.pytest.org", "fastapi.tiangolo.com", "spec.openapis.org", "pact.io",
    "android.com", "apple.com", "torproject.org", "europol.europa.eu",
}
DOMINIOS_SECUNDARIOS = {
    "reuters.com", "apnews.com", "bbc.com", "arstechnica.com",
    "theverge.com", "techcrunch.com", "wired.com", "nature.com",
    "science.org", "theregister.com", "thoughtworks.com",
    "anmolkabra.com", "tomshardware.com",
    "bleepingcomputer.com", "securityweek.com", "darkreading.com",
    "krebsonsecurity.com", "therecord.media", "infosecurity-magazine.com",
    "helpnetsecurity.com", "scmagazine.com", "thehackernews.com",
    "zdnet.com", "infoq.com", "techradar.com", "csoonline.com",
    "spamhaus.com", "paloaltonetworks.com", "ren-isac.net",
    "cloudzero.com", "finops.org", "cast.ai", "cloudability.com", "nops.io", "cloudforecast.io",
    "sonatype.com", "sonarsource.com", "realpython.com", "testdriven.io", "martinfowler.com", "betterstack.com", "curity.io", "fusionauth.io",
    "bellingcat.com", "osintcurio.us", "inteltechniques.com",
    "404media.co", "cyberscoop.com", "occrp.org",
    "privacyguides.org", "sector035.nl",
    "theregister.com",
}
DOMINIOS_BAIXA_CONFIABILIDADE = {
    "reddit.com", "medium.com", "substack.com", "x.com",
    "twitter.com", "facebook.com", "tiktok.com",
    "amazon.com", "ebay.com", "aliexpress.com", "mercadolivre.com.br",
}


def dominio(url: str) -> str:
    host = (urlsplit(str(url or "")).hostname or "").lower().rstrip(".")
    return host[4:] if host.startswith("www.") else host


def dominio_registravel(url: str) -> str:
    """Retorna o domínio registrável usando a PSL empacotada, sem rede."""
    host = dominio(url)
    partes = _EXTRATOR_DOMINIO(host)
    if not partes.domain or not partes.suffix:
        return host
    return f"{partes.domain}.{partes.suffix}"


def classificar_confiabilidade(url: str) -> dict:
    """Classificação de triagem por domínio; não prova veracidade factual."""
    host = dominio(url)
    if not host:
        return {"nivel": "nao_verificada", "justificativa": "dominio_ausente"}
    if host.endswith((".gov", ".gov.br", ".edu", ".edu.br", ".int", ".mil")):
        return {"nivel": "alta", "justificativa": "dominio_institucional"}
    if host in DOMINIOS_PRIMARIOS or any(host.endswith("." + item) for item in DOMINIOS_PRIMARIOS):
        return {"nivel": "alta", "justificativa": "documentacao_ou_fonte_primaria_reconhecida"}
    if host in DOMINIOS_SECUNDARIOS or any(host.endswith("." + item) for item in DOMINIOS_SECUNDARIOS):
        return {"nivel": "media", "justificativa": "veiculo_ou_publicacao_secundaria_reconhecida"}
    if host in DOMINIOS_BAIXA_CONFIABILIDADE or any(host.endswith("." + item) for item in DOMINIOS_BAIXA_CONFIABILIDADE):
        justificativa = (
            "plataforma_comercial_ou_conteudo_de_usuario"
            if host == "amazon.com" or host.endswith((".amazon.com", ".ebay.com", ".aliexpress.com", ".mercadolivre.com.br"))
            else "plataforma_de_conteudo_de_usuario"
        )
        return {"nivel": "baixa", "justificativa": justificativa}
    return {"nivel": "nao_verificada", "justificativa": "dominio_sem_classificacao_confiavel"}
