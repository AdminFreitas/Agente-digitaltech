"""Recuperação pontual e auditável de capas para conteúdos legados.

Executa somente a allowlist aprovada após auditoria editorial. Faz upload em
um único commit no repositório do portal, espera as URLs ficarem públicas e
só então atualiza Neon em uma única transação. Não altera texto, slug ou status.
"""
from __future__ import annotations

import base64
import os
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

import httpx
from sqlalchemy import text

from config.database import engine
from services.capa_original_service import (
    COVER_SIZE,
    MAX_IMAGE_BYTES,
    _classificar_assunto_visual,
    _classificar_contexto_visual,
    _gerar_capa_local,
    _normalizar_gerada,
)

SITE_REPOSITORY = (
    f"{os.getenv('GITHUB_OWNER', 'AdminFreitas')}/"
    f"{os.getenv('DIGITALTECH_GITHUB_REPOSITORY', 'digitaltech')}"
)
SITE_BRANCH = os.getenv("GITHUB_BRANCH", "main")
SITE_BASE_URL = "https://digitaltech.digital"
RECOVERY_TAG = "recovery-20261224"
RECOVERY_TAG_OVERRIDES = {
    ("artigos", 1): "ai-recovery-20261224",
    ("noticias", 37): "math-recovery-20261224",
}


def _tag_recuperacao(registro: dict) -> str:
    return RECOVERY_TAG_OVERRIDES.get(
        (registro["tipo"], int(registro["id"])),
        RECOVERY_TAG,
    )

# Conteúdos liberados após conferência do corpo e da fonte/escopo editorial.
# Artigos 1 e 5 são textos opinativos/evergreen; artigo 3 foi conferido com a
# documentação oficial do Python. Notícias usam suas fontes primárias/editoriais.
APPROVED = {
    "artigos": {
        1: "Análise editorial sobre modelos de linguagem e desenvolvimento.",
        2: "Artigo reescrito conforme OWASP Top 10:2025 e documentação OWASP/MDN.",
        3: "Conteúdo técnico conferido com a documentação oficial de asyncio/TaskGroup.",
        4: "Artigo reescrito com base nas notas oficiais do PostgreSQL 17.",
        5: "Artigo opinativo sobre práticas profissionais de desenvolvimento.",
        6: "Artigo reescrito com base na documentação oficial de Cloudflare Workers.",
        7: "Artigo reescrito com base na documentação HTTP da MDN.",
        161: "Tutorial atualizado para Grafana Alloy após o fim de vida do Promtail, conforme documentação Grafana.",
    },
    "noticias": {
        32: "Relato primário do autor no The Boston Diaries; especulação está explicitamente qualificada.",
        33: "StorageReview; pauta sobre capacidade de fabricação de memória.",
        34: "TechCrunch; abertura da primeira unidade norte-americana da Neko Health.",
        35: "TechCrunch reporta investigação atribuída ao Bloomberg; conteúdo não afirma condenação.",
        36: "TechCrunch; lançamento da plataforma Origin pela Cursor.",
        37: "Fonte do anúncio do registro Palomar; formalização matemática em Lean.",
        354: "TorrentFreak; análise de referência bibliográfica inexistente em artigo acadêmico.",
    },
}

EXPECTED_SLUGS = {
    "artigos": {
        1: "modelos-de-linguagem-2026",
        2: "owasp-top10-frontend-2026",
        3: "padroes-assincronos-python",
        4: "postgresql-17-upgrade",
        5: "saindo-do-junior",
        6: "workers-edge-backend",
        7: "como-funciona-o-cache-do-navegador",
        161: "monitoramento-de-logs-centralizado-no-kubernetes-com-grafana-loki-e-promtail-um",
    },
    "noticias": {
        32: "gmail-pode-ter-envolvimento-em-recebimento-erroneo-de-emails",
        33: "micron-e-sk-hynix-investem-bilhoes-em-memoria-ram-mas-expansao-so-tera-efeito-em",
        34: "neko-health-startup-de-escaneamento-corporal-de-daniel-ek-abre-escritorio-nos-eu",
        35: "doj-investiga-andreessen-horowitz-por-suposto-conflito-de-interesses-em-cadeiras",
        36: "cursor-lanca-plataforma-de-hospedagem-de-codigo-para-concorrer-com-o-github",
        37: "palomar-novo-registro-de-matematica-verificada-em-lean",
        354: "estudo-elaborado-com-ajuda-de-ia-cita-artigo-inexistente-do-site-torrentfreak",
    },
}

EXPECTED_SOURCE_HOSTS = {
    32: ("boston.conman.org",),
    33: ("storagereview.com",),
    34: ("techcrunch.com",),
    35: ("techcrunch.com",),
    36: ("techcrunch.com",),
    37: ("terrytao.wordpress.com", "icarm.io"),
    354: ("torrentfreak.com",),
}

IMAGE_SOURCE = "DigitalTech — arte original"


def _headers() -> dict[str, str]:
    token = os.getenv("DIGITALTECH_GITHUB_TOKEN", "").strip()
    if not token:
        raise RuntimeError("DIGITALTECH_GITHUB_TOKEN ausente.")
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _github(client: httpx.Client, method: str, path: str, **kwargs) -> dict:
    response = client.request(
        method,
        f"https://api.github.com/repos/{SITE_REPOSITORY}/{path.lstrip('/')}",
        headers=_headers(),
        **kwargs,
    )
    if response.status_code not in (200, 201, 202):
        raise RuntimeError(
            f"GitHub {method} {path}: HTTP {response.status_code} — {response.text[:500]}"
        )
    return response.json()


def _host_permitido(url: str, hosts: tuple[str, ...]) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return urlsplit(url).scheme == "https" and any(
        host == permitido or host.endswith("." + permitido) for permitido in hosts
    )


def _validar_texto(tipo: str, registro: dict) -> None:
    slug_esperado = EXPECTED_SLUGS[tipo].get(int(registro["id"]))
    if registro.get("slug") != slug_esperado:
        raise ValueError(
            f"{tipo} {registro['id']}: slug diverge do registro auditado; recuperação cancelada."
        )
    titulo = str(registro.get("titulo") or "").strip()
    corpo = str(registro.get("conteudo_md") or "").strip()
    resumo = str(registro.get("resumo") or "").strip()
    if corpo.startswith("{") or corpo.startswith("---"):
        raise ValueError(
            f"{tipo} {registro['id']}: corpo parece JSON/frontmatter bruto; revisão editorial necessária."
        )
    if not titulo or len(corpo) < 180:
        raise ValueError(f"{tipo} {registro['id']}: título/corpo insuficiente.")
    if tipo == "noticias":
        url = str(registro.get("url_fonte") or "").strip()
        if not _host_permitido(url, EXPECTED_SOURCE_HOSTS[registro["id"]]):
            raise ValueError(
                f"Notícia {registro['id']}: fonte ausente ou domínio não confere com a auditoria."
            )
    registro["tema_visual"] = f"{resumo} {corpo[:1800]}"


def _carregar_registros() -> list[dict]:
    if engine is None:
        raise RuntimeError("DATABASE_URL ausente; recuperação cancelada.")
    registros: list[dict] = []
    with engine.connect() as connection:
        for tipo, ids in APPROVED.items():
            if tipo == "artigos":
                rows = connection.execute(
                    text("""
                        SELECT a.id, a.slug, a.titulo, a.resumo, a.conteudo_md,
                               a.imagem_url, a.imagem_alt, a.imagem_fonte,
                               FALSE AS principal_ok, c.nome AS categoria
                        FROM public.artigos a
                        LEFT JOIN public.categorias c ON c.id = a.categoria_id
                        WHERE a.id = ANY(:ids) AND a.status = 'publicado'
                        ORDER BY a.id
                    """),
                    {"ids": list(ids)},
                ).mappings().all()
            else:
                rows = connection.execute(
                    text("""
                        SELECT n.id, n.slug, n.titulo, n.resumo, n.conteudo_md,
                               n.imagem_url, n.imagem_alt, n.imagem_fonte, n.url_fonte,
                               EXISTS (
                                   SELECT 1 FROM public.imagens i
                                   WHERE i.noticia_id = n.id AND i.principal = TRUE AND i.url = n.imagem_url
                               ) AS principal_ok,
                               c.nome AS categoria
                        FROM public.noticias n
                        LEFT JOIN public.categorias c ON c.id = n.categoria_id
                        WHERE n.id = ANY(:ids) AND n.status = 'publicado'
                        ORDER BY n.id
                    """),
                    {"ids": list(ids)},
                ).mappings().all()
            encontrados = {int(row["id"]) for row in rows}
            faltantes = set(ids) - encontrados
            if faltantes:
                raise RuntimeError(
                    f"Allowlist {tipo}: registros não encontrados ou não publicados: {sorted(faltantes)}."
                )
            for row in rows:
                registro = dict(row)
                registro["tipo"] = tipo
                registro["justificativa_auditoria"] = ids[int(row["id"])]
                _validar_texto(tipo, registro)
                url_atual = str(registro.get("imagem_url") or "")
                imagem_principal_ok = bool(registro.get("principal_ok", False))
                ja_recuperado = (
                    f"-{_tag_recuperacao(registro)}.jpg" in url_atual
                    and bool(registro.get("imagem_alt"))
                    and bool(registro.get("imagem_fonte"))
                    and (tipo == "artigos" or imagem_principal_ok)
                )
                if ja_recuperado:
                    print(f"[Recuperação] Já recuperado anteriormente: {tipo} #{registro['id']}.")
                    continue
                estado_esperado = (
                    not url_atual if tipo == "artigos"
                    else (not url_atual or not imagem_principal_ok)
                )
                if not estado_esperado:
                    raise RuntimeError(
                        f"{tipo} {registro['id']}: imagem foi alterada fora desta recuperação; "
                        "interrompendo para nova auditoria."
                    )
                registros.append(registro)
    return registros


def _criar_arte(registro: dict) -> tuple[dict, bytes]:
    simbolo = _classificar_contexto_visual(
        registro["titulo"],
        registro["tema_visual"],
        registro["categoria"] or "Tecnologia",
    )
    if simbolo == "TECH":
        raise ValueError(
            f"{registro['tipo']} {registro['id']}: não foi encontrada classificação visual específica."
        )
    conteudo = _normalizar_gerada(
        _gerar_capa_local(
            registro["titulo"],
            registro["tema_visual"],
            registro["categoria"] or "Tecnologia",
        )
    )
    if not conteudo or len(conteudo) > MAX_IMAGE_BYTES:
        raise ValueError(f"{registro['tipo']} {registro['id']}: imagem inválida.")
    nome = f"{registro['slug']}-{_tag_recuperacao(registro)}.jpg"
    registro["imagem_path"] = f"public/images/covers/{nome}"
    registro["imagem_url_nova"] = f"{SITE_BASE_URL}/images/covers/{nome}"
    registro["imagem_alt_nova"] = f"Ilustração editorial sobre {registro['titulo']}"
    registro["imagem_fonte_nova"] = IMAGE_SOURCE
    registro["imagem_query_nova"] = f"Ilustração editorial original: {registro['titulo']}"
    registro["imagem_autor_nova"] = "DigitalTech"
    registro["simbolo_visual"] = simbolo
    return registro, conteudo


def _publicar_lote_github(artes: list[tuple[dict, bytes]]) -> None:
    with httpx.Client(timeout=45.0) as client:
        ref = _github(client, "GET", f"git/ref/heads/{SITE_BRANCH}")
        parent_sha = ref["object"]["sha"]
        parent = _github(client, "GET", f"git/commits/{parent_sha}")
        tree_entries = []
        for registro, conteudo in artes:
            # Arquivos de recuperação são versionados e nunca sobrescrevem capas antigas.
            try:
                existente = _github(
                    client,
                    "GET",
                    f"contents/{registro['imagem_path']}?ref={SITE_BRANCH}",
                )
            except RuntimeError as erro:
                if "HTTP 404" not in str(erro):
                    raise
                existente = None
            if existente:
                print(
                    f"[Recuperação] Asset já versionado; reutilizando sem sobrescrever: "
                    f"{registro['imagem_path']}.",
                    flush=True,
                )
            else:
                blob = _github(
                    client,
                    "POST",
                    "git/blobs",
                    json={
                        "content": base64.b64encode(conteudo).decode("ascii"),
                        "encoding": "base64",
                    },
                )
                tree_entries.append({
                    "path": registro["imagem_path"],
                    "mode": "100644",
                    "type": "blob",
                    "sha": blob["sha"],
                })

            tag = _tag_recuperacao(registro)
            if tag != RECOVERY_TAG:
                caminho_antigo = (
                    f"public/images/covers/{registro['slug']}-{RECOVERY_TAG}.jpg"
                )
                try:
                    antigo = _github(
                        client,
                        "GET",
                        f"contents/{caminho_antigo}?ref={SITE_BRANCH}",
                    )
                except RuntimeError as erro:
                    if "HTTP 404" not in str(erro):
                        raise
                    antigo = None
                if antigo:
                    tree_entries.append({
                        "path": caminho_antigo,
                        "mode": "100644",
                        "type": "blob",
                        "sha": None,
                    })
                    print(
                        f"[Recuperação] Removendo capa anterior classificada incorretamente: "
                        f"{caminho_antigo}.",
                        flush=True,
                    )

        if not tree_entries:
            print("[Recuperação] Nenhum asset novo; usando arquivos já versionados.", flush=True)
            return
        nova_arvore = _github(
            client,
            "POST",
            "git/trees",
            json={"base_tree": parent["tree"]["sha"], "tree": tree_entries},
        )
        commit = _github(
            client,
            "POST",
            "git/commits",
            json={
                "message": "fix(images): recover approved legacy editorial covers",
                "tree": nova_arvore["sha"],
                "parents": [parent_sha],
            },
        )
        _github(
            client,
            "PATCH",
            f"git/refs/heads/{SITE_BRANCH}",
            json={"sha": commit["sha"], "force": False},
        )
        print(
            f"[Recuperação] {len(tree_entries)} capas enviadas em um único commit "
            f"{commit['sha']}.",
            flush=True,
        )


def _verificar_urls_publicas(registros: list[dict]) -> None:
    pendentes = {r["imagem_url_nova"]: r for r in registros}
    prazo = time.monotonic() + 30 * 60
    tentativa = 0

    def verificar(url: str) -> bool:
        try:
            response = httpx.get(
                url,
                params={"_dt_recovery": tentativa},
                timeout=15,
                follow_redirects=True,
                headers={
                    "User-Agent": "DigitalTechBot/1.0",
                    "Cache-Control": "no-cache",
                    "Pragma": "no-cache",
                },
            )
            return response.status_code == 200 and response.headers.get(
                "Content-Type", ""
            ).lower().startswith("image/jpeg")
        except httpx.HTTPError:
            return False

    while pendentes and time.monotonic() < prazo:
        tentativa += 1
        with ThreadPoolExecutor(max_workers=min(12, len(pendentes))) as pool:
            resultados = dict(zip(
                list(pendentes),
                pool.map(verificar, list(pendentes)),
            ))
        for url, ok in resultados.items():
            if ok:
                print(f"[Recuperação] URL pública confirmada: {url}", flush=True)
                pendentes.pop(url, None)
        if pendentes:
            print(
                f"[Recuperação] Aguardando Vercel: {len(pendentes)} capa(s) pendente(s).",
                flush=True,
            )
            time.sleep(20)
    if pendentes:
        raise RuntimeError(
            "As capas não ficaram públicas em até 30 minutos. Neon permaneceu sem alterações. "
            + ", ".join(pendentes)
        )


def _atualizar_neon(registros: list[dict]) -> None:
    with engine.begin() as connection:
        for registro in registros:
            params = {
                "id": registro["id"],
                "imagem_url": registro["imagem_url_nova"],
                "imagem_alt": registro["imagem_alt_nova"],
                "imagem_fonte": registro["imagem_fonte_nova"],
                "imagem_query": registro["imagem_query_nova"],
                "imagem_autor": registro["imagem_autor_nova"],
            }
            if registro["tipo"] == "artigos":
                resultado = connection.execute(
                    text("""
                        UPDATE public.artigos
                        SET imagem_url = :imagem_url,
                            imagem_alt = :imagem_alt,
                            imagem_fonte = :imagem_fonte,
                            imagem_query = :imagem_query,
                            imagem_autor = :imagem_autor,
                            imagem_link = NULL,
                            atualizado_em = NOW()
                        WHERE id = :id
                          AND status = 'publicado'
                          AND NULLIF(BTRIM(imagem_url), '') IS NULL
                    """),
                    params,
                )
            else:
                params["imagem_original_url"] = registro.get("imagem_url")
                resultado = connection.execute(
                    text("""
                        UPDATE public.noticias AS n
                        SET imagem_original_url = COALESCE(n.imagem_original_url, :imagem_original_url),
                            imagem_url = :imagem_url,
                            imagem_alt = :imagem_alt,
                            imagem_fonte = :imagem_fonte,
                            imagem_query = :imagem_query,
                            imagem_autor = :imagem_autor,
                            imagem_link = NULL,
                            atualizado_em = NOW()
                        WHERE n.id = :id
                          AND n.status = 'publicado'
                          AND (
                            NULLIF(BTRIM(n.imagem_url), '') IS NULL
                            OR NOT EXISTS (
                                SELECT 1 FROM public.imagens i
                                WHERE i.noticia_id = n.id
                                  AND i.principal = TRUE
                                  AND i.url = n.imagem_url
                            )
                          )
                    """),
                    params,
                )
                if resultado.rowcount != 1:
                    raise RuntimeError(
                        f"Notícia {registro['id']} mudou durante a recuperação; transação revertida."
                    )
                connection.execute(
                    text("UPDATE public.imagens SET principal = FALSE WHERE noticia_id = :id"),
                    {"id": registro["id"]},
                )
                connection.execute(
                    text("""
                        INSERT INTO public.imagens (noticia_id, url, alt, legenda, principal)
                        VALUES (:id, :url, :alt, :legenda, TRUE)
                    """),
                    {
                        "id": registro["id"],
                        "url": registro["imagem_url_nova"],
                        "alt": registro["imagem_alt_nova"],
                        "legenda": registro["titulo"],
                    },
                )
            if registro["tipo"] == "artigos" and resultado.rowcount != 1:
                raise RuntimeError(
                    f"Artigo {registro['id']} mudou durante a recuperação; transação revertida."
                )


def _verificar_persistencia(registros: list[dict]) -> None:
    with engine.connect() as connection:
        for registro in registros:
            if registro["tipo"] == "artigos":
                row = connection.execute(
                    text("""
                        SELECT imagem_url, imagem_alt, imagem_fonte
                        FROM public.artigos
                        WHERE id = :id AND status = 'publicado'
                    """),
                    {"id": registro["id"]},
                ).mappings().first()
            else:
                row = connection.execute(
                    text("""
                        SELECT n.imagem_url, n.imagem_alt, n.imagem_fonte,
                               EXISTS (
                                   SELECT 1 FROM public.imagens i
                                   WHERE i.noticia_id = n.id
                                     AND i.principal = TRUE
                                     AND i.url = n.imagem_url
                               ) AS principal_ok
                        FROM public.noticias n
                        WHERE n.id = :id AND n.status = 'publicado'
                    """),
                    {"id": registro["id"]},
                ).mappings().first()
            if not row or row["imagem_url"] != registro["imagem_url_nova"]:
                raise RuntimeError(f"Persistência de imagem não confirmada para {registro['tipo']} {registro['id']}.")
            if not row["imagem_alt"] or not row["imagem_fonte"]:
                raise RuntimeError(f"Metadados de imagem ausentes em {registro['tipo']} {registro['id']}.")
            if registro["tipo"] == "noticias" and not row["principal_ok"]:
                raise RuntimeError(f"Imagem principal não vinculada para notícia {registro['id']}.")


def main() -> None:
    registros = _carregar_registros()
    print(f"[Recuperação] {len(registros)} conteúdos pendentes após auditoria.", flush=True)
    if not registros:
        print("[Recuperação] Todos os conteúdos da allowlist já possuem capas recuperadas.")
        return
    for registro in registros:
        print(
            f"[Auditoria] {registro['tipo']} #{registro['id']} — "
            f"{registro['titulo']} — {registro['justificativa_auditoria']} — "
            f"visual={_classificar_contexto_visual(registro['titulo'], registro['tema_visual'], registro['categoria'] or 'Tecnologia')}",
            flush=True,
        )

    artes = [_criar_arte(registro) for registro in registros]
    _publicar_lote_github(artes)
    _verificar_urls_publicas(registros)
    _atualizar_neon(registros)
    _verificar_persistencia(registros)
    print(
        f"[Recuperação] CONCLUÍDA: {len(registros)} capas públicas e persistidas. "
        "Conteúdo, slug e status não foram alterados.",
        flush=True,
    )


if __name__ == "__main__":
    main()
