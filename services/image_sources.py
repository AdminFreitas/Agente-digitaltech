"""Fontes adicionais de imagens para o DigitalTech.

Os provedores são consultados em sequência, sem substituir Openverse, Wikimedia,
Pexels, Unsplash ou Pixabay. Cada resultado precisa ter URL HTTPS e licença
compatível com uso editorial/comercial; provedores sem credencial são ignorados.
"""
from __future__ import annotations

import json
import os
import re
import time
from typing import Any
from urllib.parse import quote, urlparse

import httpx

TIMEOUT = 14
HEADERS = {
    "User-Agent": "DigitalTechBot/2.0 (https://digitaltech.digital/; digitaltech.digital@zohomail.com)",
    "Accept": "application/json",
}
_ALLOWED_MARKERS = (
    "cc0", "cc0 1.0", "public domain", "public-domain", "pdm",
    "creativecommons.org/licenses/by/", "creativecommons.org/licenses/by-sa/",
    "creativecommons.org/publicdomain/zero", "us government work",
    "nasa media usage", "pexels license", "unsplash license",
    "cc-by", "cc by", "cc-by-sa", "cc by-sa",
    "creative commons attribution", "creativecommons attribution",
    "creative commons zero", "creativecommons zero",
    "no known restrictions", "no known copyright restrictions",
    "rightsstatements.org/vocab/noc-us", "open government licence",
    "open government license",
)
_DENIED_MARKERS = ("noncommercial", "non-commercial", "cc by-nc", "cc-by-nc", "creative commons attribution noncommercial", "nd 4.0", "no derivatives", "all rights reserved", "in copyright", "copyrighted", "restricted", "permission required")


def _texto(valor: Any) -> str:
    if isinstance(valor, list):
        return " ".join(_texto(x) for x in valor)
    if isinstance(valor, dict):
        return _texto(valor.get("value") or valor.get("label") or valor.get("name") or "")
    return str(valor or "").strip()


def _licenca_permitida(valor: Any) -> bool:
    texto = _texto(valor).casefold()
    if not texto or any(x in texto for x in _DENIED_MARKERS):
        return False
    return any(x in texto for x in _ALLOWED_MARKERS)


def _resultado(
    fonte: str, url: Any, titulo: Any, autor: Any, pagina: Any,
    licenca: Any, licenca_url: Any, query: str, alt: Any = None,
) -> dict | None:
    imagem = _texto(url)
    if not imagem.startswith("https://") or not urlparse(imagem).netloc:
        return None
    if not _licenca_permitida(licenca):
        return None
    link = _texto(pagina) or imagem
    if not link.startswith("https://"):
        return None
    return {
        "imagem_url": imagem,
        "imagem_fonte": f"{fonte} — {_texto(licenca)}",
        "imagem_query": query,
        "imagem_alt": (_texto(alt) or _texto(titulo) or query)[:300],
        "imagem_autor": _texto(autor) or "Autor não informado",
        "imagem_link": link,
        "imagem_licenca": _texto(licenca),
        "imagem_licenca_url": _texto(licenca_url) or link,
    }


def _get(url: str, params: dict | None = None, headers: dict | None = None) -> dict:
    response = httpx.get(url, params=params, headers={**HEADERS, **(headers or {})},
                         timeout=TIMEOUT, follow_redirects=True)
    response.raise_for_status()
    payload = response.json()
    return payload if isinstance(payload, dict) else {}


def _primeiro(candidatos: list[dict | None]) -> dict | None:
    return next((x for x in candidatos if x and x.get("imagem_url")), None)


def _flickr(q: str) -> dict | None:
    key = os.getenv("FLICKR_API_KEY", "").strip()
    permitido = os.getenv("FLICKR_COMMERCIAL_PERMISSION", "false").strip().casefold() == "true"
    if not key or not permitido:
        return None
    data = _get("https://www.flickr.com/services/rest/", {
        "method": "flickr.photos.search", "api_key": key, "text": q,
        "format": "json", "nojsoncallback": 1, "per_page": 12,
        "license": "4,5,7,8,9,10",
        "extras": "url_o,url_l,url_c,owner_name,license",
        "sort": "relevance",
    })
    photos = data.get("photos", {}).get("photo", [])
    for p in photos:
        lic = str(p.get("license") or "")
        # Flickr license IDs 4/5 are CC BY / BY-SA; 7/8/9/10 are PD/CC0.
        names = {"4": "CC BY 2.0", "5": "CC BY-SA 2.0", "7": "No known copyright restrictions",
                 "8": "US Government Work", "9": "CC0", "10": "Public Domain Mark"}
        result = _resultado("Flickr", p.get("url_o") or p.get("url_l") or p.get("url_c"),
            p.get("title"), p.get("owner_name"), f"https://www.flickr.com/photos/{p.get('owner')}/{p.get('id')}",
            names.get(lic, ""), "https://creativecommons.org/licenses/", q, p.get("title"))
        if result:
            return result
    return None


def _nasa(q: str) -> dict | None:
    data = _get("https://images-api.nasa.gov/search", {"q": q, "media_type": "image", "page_size": 12})
    for item in data.get("collection", {}).get("items", []):
        meta = (item.get("data") or [{}])[0]
        rights = _texto(meta.get("copyright"))
        # NASA media is generally reusable, but an explicit third-party copyright is excluded.
        if rights and "nasa" not in rights.casefold() and "public domain" not in rights.casefold():
            continue
        links = item.get("links") or []
        thumb = next((x.get("href") for x in links if x.get("rel") == "preview"), None)
        result = _resultado("NASA Images", thumb, meta.get("title"),
            meta.get("secondary_creator") or meta.get("center"),
            f"https://images.nasa.gov/details/{meta.get('nasa_id', '')}",
            "NASA media usage — public domain when no third-party rights are identified",
            "https://www.nasa.gov/nasa-brand-center/images-and-media/",
            q, meta.get("description"))
        if result:
            return result
    return None


def _smithsonian(q: str) -> dict | None:
    key = os.getenv("SMITHSONIAN_API_KEY", "").strip()
    if not key:
        return None
    data = _get("https://api.si.edu/openaccess/api/v1.0/search", {
        "q": q, "api_key": key, "rows": 12,
    })
    for row in data.get("response", {}).get("rows", []):
        content = row.get("content") or {}
        media = content.get("descriptiveNonRepeating", {}).get("online_media", {}).get("media", [])
        for item in media:
            usage = item.get("usage") or {}
            if _texto(usage.get("access")).casefold() != "cc0":
                continue
            result = _resultado("Smithsonian Open Access", item.get("content") or item.get("thumbnail"),
                content.get("freetext", {}).get("title"), item.get("credit"),
                content.get("descriptiveNonRepeating", {}).get("record_link"),
                "CC0", "https://creativecommons.org/publicdomain/zero/1.0/", q,
                content.get("freetext", {}).get("notes"))
            if result:
                return result
    return None


def _met(q: str) -> dict | None:
    data = _get("https://collectionapi.metmuseum.org/public/collection/v1/search",
                {"q": q, "hasImages": "true", "isPublicDomain": "true"})
    for object_id in (data.get("objectIDs") or [])[:8]:
        item = _get(f"https://collectionapi.metmuseum.org/public/collection/v1/objects/{object_id}")
        if item.get("isPublicDomain") is not True:
            continue
        result = _resultado("The Metropolitan Museum of Art", item.get("primaryImageSmall") or item.get("primaryImage"),
            item.get("title"), item.get("artistDisplayName"), item.get("objectURL"),
            "CC0 / Public Domain", "https://www.metmuseum.org/hubs/open-access", q, item.get("title"))
        if result:
            return result
    return None


def _artic(q: str) -> dict | None:
    data = _get("https://api.artic.edu/api/v1/artworks/search", {
        "q": q, "limit": 12, "fields": "id,title,image_id,artist_title,is_public_domain,thumbnail",
        "query[term][is_public_domain]": "true",
    })
    for item in data.get("data", []):
        if item.get("is_public_domain") is not True or not item.get("image_id"):
            continue
        url = f"https://www.artic.edu/iiif/2/{item['image_id']}/full/843,/0/default.jpg"
        result = _resultado("Art Institute of Chicago", url, item.get("title"),
            item.get("artist_title"), f"https://www.artic.edu/artworks/{item.get('id')}",
            "CC0", "https://www.artic.edu/open-access/open-access-images", q,
            (item.get("thumbnail") or {}).get("alt_text"))
        if result:
            return result
    return None


def _cleveland(q: str) -> dict | None:
    data = _get("https://openaccess-api.clevelandart.org/api/artworks/", {
        "q": q, "cc0": "", "has_image": 1, "limit": 12,
    })
    for item in data.get("data", []):
        if _texto(item.get("share_license_status")).casefold() != "cc0":
            continue
        images = item.get("images") or {}
        url = images.get("web", {}).get("url") or images.get("web_url")
        result = _resultado("Cleveland Museum of Art", url, item.get("title"),
            item.get("creators"), item.get("url") or f"https://www.clevelandart.org/art/{item.get('id')}",
            "CC0", "https://www.clevelandart.org/open-access", q, item.get("description"))
        if result:
            return result
    return None


def _wellcome(q: str) -> dict | None:
    data = _get("https://api.wellcomecollection.org/catalogue/v2/works", {
        "query": q, "include": "images,items", "pageSize": 10,
    })
    for work in data.get("results", []):
        for image in work.get("images", []):
            license_value = _texto(image.get("license") or image.get("rights"))
            if not _licenca_permitida(license_value):
                continue
            thumb = image.get("thumbnail") or {}
            url = thumb.get("url") if isinstance(thumb, dict) else thumb
            result = _resultado("Wellcome Collection", url, work.get("title"),
                work.get("contributors"), work.get("id") and f"https://wellcomecollection.org/works/{work.get('id')}",
                license_value, image.get("licenseUrl") or image.get("license_url"), q, work.get("description"))
            if result:
                return result
    return None


def _europeana(q: str) -> dict | None:
    key = os.getenv("EUROPEANA_API_KEY", "").strip()
    if not key:
        return None
    data = _get("https://api.europeana.eu/record/v2/search.json", {
        "wskey": key, "query": q, "media": "true", "reusability": "open", "rows": 12,
    })
    for item in data.get("items", []):
        rights = _texto(item.get("rights"))
        result = _resultado("Europeana", item.get("edmPreview") or item.get("edmIsShownBy"),
            item.get("title"), item.get("dcCreator"), item.get("guid"),
            rights, rights, q, item.get("dcDescription"))
        if result:
            return result
    return None


def _digitalnz(q: str) -> dict | None:
    data = _get("https://api.digitalnz.org/v3/records.json", {"text": q, "per_page": 12})
    records = data.get("search", {}).get("results") or data.get("results") or []
    for item in records:
        rights = _texto(item.get("rights") or item.get("usage"))
        thumb = item.get("large_thumbnail_url") or item.get("thumbnail_url")
        result = _resultado("DigitalNZ", thumb, item.get("title"), item.get("creator"),
            item.get("landing_url") or item.get("url"), rights, item.get("rights_url"), q,
            item.get("description"))
        if result:
            return result
    return None


def _dpla(q: str) -> dict | None:
    key = os.getenv("DPLA_API_KEY", "").strip()
    if not key:
        return None
    data = _get("https://api.dp.la/v2/items", {"q": q, "api_key": key, "page_size": 12})
    for item in data.get("docs", []):
        rights = _texto(item.get("rights"))
        result = _resultado("Digital Public Library of America", item.get("object"),
            item.get("title"), item.get("creator"), item.get("isShownAt"),
            rights, rights, q, item.get("description"))
        if result:
            return result
    return None


def _loc(q: str) -> dict | None:
    data = _get("https://www.loc.gov/photos/", {"q": q, "fo": "json", "c": 12})
    for item in data.get("results", []):
        rights = _texto(item.get("rights") or item.get("rights_advisory"))
        if not any(x in rights.casefold() for x in ("no known restrictions", "public domain", "unrestricted")):
            continue
        image = item.get("image_url") or item.get("medium") or item.get("thumbnail")
        if isinstance(image, list):
            image = image[0] if image else None
        result = _resultado("Library of Congress", image, item.get("title"),
            item.get("contributor"), item.get("id") or item.get("url"),
            "Public Domain / No known restrictions", "https://www.loc.gov/rr/print/195_copr.html",
            q, item.get("description"))
        if result:
            return result
    return None


def _nationaal_archief(q: str) -> dict | None:
    """Coleção CC0 do Nationaal Archief, consultada pela categoria espelho no Commons."""
    data = _get("https://commons.wikimedia.org/w/api.php", {
        "action": "query",
        "generator": "search",
        "gsrsearch": f'incategory:"Images from Nationaal Archief" {q}',
        "gsrnamespace": 6,
        "gsrlimit": 12,
        "prop": "imageinfo",
        "iiprop": "url|extmetadata",
        "iiurlwidth": 1200,
        "format": "json",
    })
    pages = data.get("query", {}).get("pages", {})
    for page in pages.values():
        info = (page.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata") or {}
        licenca = _texto((meta.get("LicenseShortName") or {}).get("value"))
        if not any(x in licenca.casefold() for x in ("cc0", "public domain", "pdm")):
            continue
        titulo = str(page.get("title") or "")
        autor = _texto((meta.get("Artist") or {}).get("value"))
        url_pagina = "https://commons.wikimedia.org/wiki/" + quote(titulo.replace(" ", "_"))
        result = _resultado("Nationaal Archief Open Data", info.get("thumburl") or info.get("url"),
            titulo, autor, url_pagina, licenca,
            _texto((meta.get("LicenseUrl") or {}).get("value")) or "https://creativecommons.org/publicdomain/zero/1.0/",
            q, _texto((meta.get("ImageDescription") or {}).get("value")))
        if result:
            return result
    return None


def _internet_archive(q: str) -> dict | None:
    data = _get("https://archive.org/advancedsearch.php", {
        "q": f'mediatype:image AND ({q})', "fl[]": ["identifier", "title", "creator", "licenseurl"],
        "rows": 12, "page": 1, "output": "json",
    })
    for item in data.get("response", {}).get("docs", []):
        identifier = item.get("identifier")
        meta = _get(f"https://archive.org/metadata/{identifier}")
        license_value = _texto(meta.get("metadata", {}).get("licenseurl") or item.get("licenseurl"))
        if not _licenca_permitida(license_value):
            continue
        files = meta.get("files") or []
        image_file = next((x for x in files if str(x.get("name", "")).lower().endswith((".jpg", ".jpeg", ".png"))), None)
        if not image_file:
            continue
        url = f"https://archive.org/download/{identifier}/{quote(image_file['name'])}"
        result = _resultado("Internet Archive", url, item.get("title"), item.get("creator"),
            f"https://archive.org/details/{identifier}", license_value, license_value, q)
        if result:
            return result
    return None


def _bhl(q: str) -> dict | None:
    key = os.getenv("BHL_API_KEY", "").strip()
    if not key:
        return None
    data = _get("https://www.biodiversitylibrary.org/api3", {
        "op": "PartSearch", "searchterm": q, "apikey": key, "format": "json",
    })
    rows = data.get("Result") or data.get("results") or []
    for row in rows[:8]:
        rights = _texto(row.get("Rights") or row.get("License"))
        if not _licenca_permitida(rights):
            continue
        url = row.get("ThumbnailUrl") or row.get("ImageUrl")
        result = _resultado("Biodiversity Heritage Library", url, row.get("Title"),
            row.get("Creator"), row.get("Url"), rights, row.get("LicenseUrl"), q)
        if result:
            return result
    return None


def _rijksmuseum(q: str) -> dict | None:
    """Rijksmuseum Data Services: API pública sem chave, com verificação de direitos por obra."""
    data = _get("https://data.rijksmuseum.nl/search/collection", {
        "imageAvailable": "true", "title": q,
    })
    for ref in (data.get("orderedItems") or [])[:8]:
        object_id = _texto(ref.get("id"))
        if not object_id:
            continue
        object_url = object_id.replace("id.rijksmuseum.nl", "data.rijksmuseum.nl")
        item = _get(object_url, {"_profile": "la-framed"})
        direitos = item.get("subject_to") or item.get("rights") or []
        licencas = []
        for direito in direitos:
            if isinstance(direito, dict):
                licencas.append(_texto(direito.get("id") or direito.get("label") or direito.get("type")))
        licenca = " ".join(licencas)
        if not _licenca_permitida(licenca):
            continue
        visual = next((x.get("id") for x in item.get("shows", []) if x.get("id")), None)
        if not visual:
            continue
        visual_url = visual.replace("id.rijksmuseum.nl", "data.rijksmuseum.nl")
        visual_data = _get(visual_url, {"_profile": "la-framed"})
        digital = next(
            (x.get("id") for x in visual_data.get("digitally_shown_by", []) if x.get("id")),
            None,
        )
        if not digital:
            continue
        digital_url = digital.replace("id.rijksmuseum.nl", "data.rijksmuseum.nl")
        digital_data = _get(digital_url, {"_profile": "la-framed"})
        iiif = next(
            (x.get("id") for x in digital_data.get("access_point", [])
             if "iiif.micr.io" in _texto(x.get("id"))),
            None,
        )
        if not iiif:
            continue
        identifier = iiif.split("iiif.micr.io/", 1)[-1].split("/", 1)[0]
        url = f"https://iiif.micr.io/{identifier}/full/1200,/0/default.jpg"
        titulo = next(
            (_texto(x.get("content")) for x in item.get("identified_by", [])
             if x.get("type") == "Name" and x.get("content")),
            q,
        )
        result = _resultado("Rijksmuseum", url, titulo, "Rijksmuseum",
            object_id, licenca, "https://data.rijksmuseum.nl/docs/", q, titulo)
        if result:
            return result
    return None



def _tepapa(q: str) -> dict | None:
    key = os.getenv("TEPAPA_API_KEY", "").strip()
    if not key:
        return None
    data = _get("https://data.tepapa.govt.nz/collection/search", {"q": q},
                {"x-api-key": key})
    records = data.get("data") or data.get("results") or []
    for item in records:
        for media in item.get("images") or item.get("media") or []:
            rights = _texto(media.get("rights") or media.get("license"))
            result = _resultado("Museum of New Zealand Te Papa",
                media.get("url") or media.get("large"), item.get("title"),
                item.get("artist") or item.get("creator"), item.get("url"),
                rights, media.get("rightsUrl") or media.get("licenseUrl"), q)
            if result:
                return result
    return None


def _science_museum_group(q: str) -> dict | None:
    data = _get("https://collection.sciencemuseumgroup.org.uk/search", {
        "q": q, "images": "true", "page[size]": 12,
    })
    def percorrer(valor):
        if isinstance(valor, dict):
            yield valor
            for filho in valor.values():
                yield from percorrer(filho)
        elif isinstance(valor, list):
            for filho in valor:
                yield from percorrer(filho)
    for registro in data.get("data", []):
        attrs = registro.get("attributes") or {}
        titulo = attrs.get("title") or attrs.get("primary_title") or registro.get("id")
        pagina = registro.get("links", {}).get("self") or (
            f"https://collection.sciencemuseumgroup.org.uk/objects/{registro.get('id')}"
        )
        for item in percorrer(attrs):
            legal = item.get("legal") or {}
            direitos = legal.get("rights") or item.get("rights") or []
            if isinstance(direitos, dict):
                direitos = [direitos]
            for direito in direitos:
                licenca = _texto(direito.get("licence") or direito.get("license"))
                if not _licenca_permitida(licenca):
                    continue
                location = _texto(item.get("location") or item.get("url"))
                if not location:
                    continue
                image_url = location if location.startswith("https://") else (
                    "https://coimages.sciencemuseumgroup.org.uk/" + location.lstrip("/")
                )
                result = _resultado("Science Museum Group", image_url, titulo,
                    item.get("credit") or "Science Museum Group", pagina,
                    licenca, direito.get("url") or licenca, q)
                if result:
                    return result
    return None



def _vam(q: str) -> dict | None:
    data = _get("https://api.vam.ac.uk/v2/objects/search", {
        "q": q, "images_exist": 1, "page_size": 12,
    })
    for item in data.get("records", []):
        image_id = item.get("_primaryImageId") or item.get("primaryImageId")
        rights = _texto(item.get("rights") or item.get("copyright"))
        if not image_id or not _licenca_permitida(rights):
            continue
        url = f"https://framemark.vam.ac.uk/collections/{image_id}/full/!1200,1200/0/default.jpg"
        result = _resultado("Victoria and Albert Museum", url, item.get("_primaryTitle"),
            item.get("_primaryMaker"), item.get("systemNumber") and f"https://www.vam.ac.uk/collections/{item.get('systemNumber')}",
            rights, item.get("rightsUrl"), q)
        if result:
            return result
    return None


def _getty(q: str) -> dict | None:
    # Getty publica um endpoint SPARQL e links IIIF. Só imagens explicitamente CC0 entram.
    termo_sparql = json.dumps(q, ensure_ascii=False)
    sparql = f'''
    PREFIX crm: <http://www.cidoc-crm.org/cidoc-crm/>
    PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
    SELECT DISTINCT ?object ?label WHERE {{
      ?object a crm:E22_Human-Made_Object ;
              rdfs:label ?label .
      FILTER(CONTAINS(LCASE(STR(?label)), LCASE({termo_sparql})))
    }} LIMIT 8
    '''
    response = httpx.get(
        "https://data.getty.edu/museum/collection/sparql",
        params={"query": sparql},
        headers={**HEADERS, "Accept": "application/sparql-results+json"},
        timeout=TIMEOUT,
        follow_redirects=True,
    )
    response.raise_for_status()
    data = response.json()
    bindings = data.get("results", {}).get("bindings", [])
    for binding in bindings:
        object_url = binding.get("object", {}).get("value")
        label = binding.get("label", {}).get("value")
        if not object_url:
            continue
        item = _get(object_url)
        for image in item.get("representation") or []:
            rights = []
            for right in image.get("subject_to") or []:
                for classified in right.get("classified_as") or []:
                    rights.append(_texto(classified.get("id")))
            if not any("creativecommons.org/publicdomain/zero/1.0" in x for x in rights):
                continue
            image_id = _texto(image.get("id")).rstrip("/").split("/")[-1]
            if not image_id:
                continue
            url = f"https://media.getty.edu/iiif/image/{image_id}/full/800,/0/default.jpg"
            result = _resultado("Getty Open Content", url, label, "J. Paul Getty Museum",
                object_url, "CC0", "https://creativecommons.org/publicdomain/zero/1.0/", q)
            if result:
                return result
    return None


def _mds(q: str) -> dict | None:
    token = os.getenv("MDS_API_TOKEN", "").strip()
    if not token:
        return None
    data = _get("https://api.museumdata.uk/api/v2/search", {"query": q, "page_size": 12},
                {"Authorization": f"Bearer {token}"})
    rows = data.get("results") or data.get("items") or []
    for item in rows:
        rights = _texto(item.get("data_use_licence") or item.get("dataUseLicence"))
        image = item.get("image_url") or item.get("thumbnail_url") or item.get("image")
        result = _resultado("Museum Data Service", image, item.get("title"),
            item.get("creator"), item.get("record_url") or item.get("url"),
            rights, rights, q, item.get("description"))
        if result:
            return result
    return None


# 20 novos bancos/coleções. Os bancos atuais do projeto continuam intactos.
PROVEDORES_ADICIONAIS = (
    ("Flickr", _flickr),
    ("NASA Images", _nasa),
    ("Smithsonian Open Access", _smithsonian),
    ("The Met", _met),
    ("Art Institute of Chicago", _artic),
    ("Cleveland Museum of Art", _cleveland),
    ("Wellcome Collection", _wellcome),
    ("Europeana", _europeana),
    ("DigitalNZ", _digitalnz),
    ("Digital Public Library of America", _dpla),
    ("Library of Congress", _loc),
    ("Internet Archive", _internet_archive),
    ("Biodiversity Heritage Library", _bhl),
    ("Rijksmuseum", _rijksmuseum),
    ("Nationaal Archief Open Data", _nationaal_archief),
    ("Museum of New Zealand Te Papa", _tepapa),
    ("Science Museum Group", _science_museum_group),
    ("Victoria and Albert Museum", _vam),
    ("Getty Open Content", _getty),
    ("Museum Data Service", _mds),
)


def buscar_imagem_em_bancos_adicionais(query: str, validador=None) -> dict | None:
    """Consulta bancos adicionais; falhas e resultados irrelevantes não encerram a busca."""
    termo = " ".join(str(query or "").split())[:240]
    if not termo:
        return None
    for nome, funcao in PROVEDORES_ADICIONAIS:
        if funcao is None:
            continue
        try:
            resultado = funcao(termo)
            if resultado and (validador is None or validador(resultado)):
                print(f"[Imagem] Resultado encontrado em {nome}.", flush=True)
                return resultado
            if resultado:
                print(f"[Imagem] Resultado de {nome} não passou na validação de relevância.", flush=True)
        except Exception as erro:
            print(
                f"[Imagem] Provedor {nome} indisponível | tipo={type(erro).__name__}.",
                flush=True,
            )
    return None
