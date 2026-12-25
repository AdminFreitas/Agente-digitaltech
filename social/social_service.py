"""Orquestração de distribuição. Cada rede tem estado e circuit breaker próprios."""
import os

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
    raise RuntimeError(
        "Publicação em lote desativada. A distribuição exige artigo_id explícito."
    )
