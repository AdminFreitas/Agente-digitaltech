"""Cota global diária do LinkedIn compartilhada entre todas as categorias."""
from sqlalchemy import text

FUSO_HORARIO = "America/Sao_Paulo"
MAXIMO_TOTAL_DIA = 2


def reservar_cota_diaria(db, categoria: str) -> dict:
    """Serializa reservas e bloqueia a terceira publicação do dia no LinkedIn.

    A cota é global: artigos, notícias, investigações, Radar e demais
    categorias compartilham o mesmo teto de duas publicações por dia.
    O advisory lock transacional impede que duas filas reservem a última vaga.
    """
    categorias_validas = {"artigo", "noticia", "investigacao", "radar", "social"}
    if categoria not in categorias_validas:
        raise ValueError("Categoria inválida para a cota diária do LinkedIn.")

    db.execute(text("SELECT pg_advisory_xact_lock(741926, 1)"))

    publicacoes_site = int(db.execute(text("""
        SELECT COUNT(*)
        FROM social_publicacoes sp
        JOIN social_redes sr ON sr.id = sp.rede_id
        WHERE sr.codigo = 'linkedin'
          AND (COALESCE(sp.enviado_em, sp.publicado_em, sp.criado_em) AT TIME ZONE :fuso)::date =
              (NOW() AT TIME ZONE :fuso)::date
          AND sp.estado IN ('reservado', 'enviando', 'publicado', 'requer_conferencia')
    """), {"fuso": FUSO_HORARIO}).scalar_one())

    publicacoes_radar = int(db.execute(text("""
        SELECT COUNT(*)
        FROM radar_social_publications
        WHERE platform = 'linkedin'
          AND (attempted_at AT TIME ZONE :fuso)::date =
              (NOW() AT TIME ZONE :fuso)::date
          AND status IN ('reserved', 'published')
    """), {"fuso": FUSO_HORARIO}).scalar_one())

    total = publicacoes_site + publicacoes_radar
    if total >= MAXIMO_TOTAL_DIA:
        raise RuntimeError(
            "Limite diário global do LinkedIn atingido: máximo de 2 publicações "
            "somando notícias, artigos, investigações e Radar Tech."
        )

    return {
        "categoria_solicitada": categoria,
        "publicacoes_site_hoje": publicacoes_site,
        "publicacoes_radar_hoje": publicacoes_radar,
        "total_hoje": total,
        "disponivel": MAXIMO_TOTAL_DIA - total,
    }
