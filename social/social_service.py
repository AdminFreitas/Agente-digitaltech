"""Orquestração de distribuição. Cada rede tem estado e circuit breaker próprios."""
import os

from sqlalchemy import text

from config.database import SessionLocal
from social.linkedin.manual_publish import publicar_artigo_no_linkedin


def _habilitado(nome: str) -> bool:
    return bool(os.getenv(nome, "").strip())


def publicar_artigo_linkedin(artigo_id: int) -> dict:
    return publicar_artigo_no_linkedin(artigo_id)


def publicar_artigo_facebook(artigo_id: int) -> dict:
    from social.meta_manual_publish import publicar_artigo_meta
    return publicar_artigo_meta(artigo_id, "facebook")


def publicar_artigo_instagram(artigo_id: int) -> dict:
    from social.meta_manual_publish import publicar_artigo_meta
    return publicar_artigo_meta(artigo_id, "instagram")


def distribuir_artigo_publicado(artigo_id: int) -> dict:
    """Tenta cada rede isoladamente; falha social nunca reverte o artigo no site."""
    if os.getenv("SOCIAL_KILL_SWITCH", "false").lower() in {"1", "true", "yes"}:
        return {"status": "pausado_kill_switch"}

    resultados = {}
    redes = [
        ("linkedin", ("LINKEDIN_ACCESS_TOKEN", "LINKEDIN_PERSON_URN"),
         publicar_artigo_linkedin),
        ("facebook", ("FACEBOOK_ACCESS_TOKEN", "FACEBOOK_PAGE_ID"),
         publicar_artigo_facebook),
        ("instagram", ("INSTAGRAM_ACCESS_TOKEN", "INSTAGRAM_BUSINESS_ACCOUNT_ID"),
         publicar_artigo_instagram),
    ]
    for rede, variaveis, publicar in redes:
        if not all(_habilitado(v) for v in variaveis):
            resultados[rede] = {"ok": False, "status": "aguardando_credenciais"}
            continue
        try:
            resultados[rede] = publicar(artigo_id)
        except Exception as erro:
            resultados[rede] = {
                "ok": False, "status": "falha_ou_bloqueio",
                "mensagem": str(erro)[:1000],
            }
            print(f"[SOCIAL][{rede}] Artigo {artigo_id}: {erro}", flush=True)
    return resultados


def publicar_artigos_pendentes(limite: int = 2) -> list[dict]:
    """Distribui artigos publicados ainda sem registro no LinkedIn.

    A fila é uma recuperação complementar ao envio imediato do publisher:
    captura artigos inseridos por fluxos alternativos sem duplicar posts.
    A cota global transacional continua sendo aplicada por reservar_linkedin.
    """
    if os.getenv("SOCIAL_KILL_SWITCH", "false").lower() in {"1", "true", "yes"}:
        return [{"ok": False, "status": "pausado_kill_switch"}]

    if not all(_habilitado(nome) for nome in ("LINKEDIN_ACCESS_TOKEN", "LINKEDIN_PERSON_URN")):
        return [{"ok": False, "status": "aguardando_credenciais"}]
    if not _habilitado("DIGITALTECH_GITHUB_TOKEN"):
        return [{
            "ok": False,
            "status": "aguardando_credenciais",
            "mensagem": "DIGITALTECH_GITHUB_TOKEN é necessário para verificar a página do artigo.",
        }]

    from services.github_service import artigo_existe

    if SessionLocal is None:
        raise RuntimeError("DATABASE_URL não configurado.")

    try:
        limite = max(1, min(int(limite), 2))
    except (TypeError, ValueError) as erro:
        raise ValueError("limite deve ser um inteiro positivo.") from erro

    db = SessionLocal()
    try:
        rede_ativa = db.execute(text("""
            SELECT COALESCE(
                (SELECT ativa FROM social_redes WHERE codigo = 'linkedin'),
                FALSE
            )
        """)).scalar_one()
        if not rede_ativa:
            raise RuntimeError(
                "LinkedIn está desativado em social_redes; fila automática interrompida."
            )

        pendentes = db.execute(text("""
            SELECT a.id, a.slug
            FROM artigos a
            JOIN social_redes sr
              ON sr.codigo = 'linkedin' AND sr.ativa = TRUE
            LEFT JOIN social_publicacoes sp
              ON sp.artigo_id = a.id
             AND sp.rede_id = sr.id
             AND sp.conta_destino = :conta_destino
             AND sp.versao_conteudo = 1
            WHERE a.status = 'publicado'
              AND (
                sp.id IS NULL
                OR (
                  sp.estado = 'erro_temporario'
                  AND sp.tentativas < 3
                  AND COALESCE(
                    sp.proxima_tentativa_em,
                    sp.atualizado_em + INTERVAL '30 minutes'
                  ) <= NOW()
                )
              )
            ORDER BY COALESCE(a.data_publicacao, a.criado_em) ASC, a.id ASC
            LIMIT :limite
        """), {
            "conta_destino": os.getenv("LINKEDIN_PERSON_URN", "").strip(),
            "limite": 50,
        }).mappings().all()
        ids = []
        for row in pendentes:
            slug = str(row.get("slug") or "").strip()
            if not slug:
                continue
            # O status no Neon não basta: o blog consome Markdown versionado
            # no repositório DigitalTech. Não divulgar links ainda inexistentes.
            if not artigo_existe(slug):
                print(
                    f"[SOCIAL][linkedin] Artigo {row['id']} aguardando arquivo "
                    f"content/artigos/{slug}.md no DigitalTech.",
                    flush=True,
                )
                continue
            ids.append(int(row["id"]))
            if len(ids) >= limite:
                break
    finally:
        db.close()

    resultados = []
    for artigo_id in ids:
        try:
            resultados.append(publicar_artigo_linkedin(artigo_id))
        except Exception as erro:
            mensagem = str(erro)[:1000]
            resultados.append({
                "ok": False,
                "artigo_id": artigo_id,
                "status": "falha_ou_bloqueio",
                "mensagem": mensagem,
            })
            print(
                f"[SOCIAL][linkedin] Recuperação do artigo {artigo_id} falhou: {mensagem}",
                flush=True,
            )
            if "Limite diário global do LinkedIn atingido" in mensagem:
                resultados[-1] = {
                    "ok": True,
                    "artigo_id": artigo_id,
                    "status": "limite_diario_atingido",
                    "mensagem": mensagem,
                }
                break
    return resultados
