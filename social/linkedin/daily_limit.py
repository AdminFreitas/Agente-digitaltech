"""Cota global diária do LinkedIn compartilhada entre Artigos e Radar Tech."""
from sqlalchemy import text

FUSO_HORARIO = "America/Sao_Paulo"
MAXIMO_ARTIGOS_DIA = 1
MAXIMO_RADAR_DIA = 1
MAXIMO_TOTAL_DIA = 2


def reservar_cota_diaria(db, categoria: str) -> dict:
    """Serializa reservas e valida cotas por categoria e total.

    Deve ser chamada na mesma transação que grava a reserva na fila de origem.
    O advisory lock transacional é liberado somente no commit/rollback dessa
    transação, impedindo que duas filas reservem simultaneamente a última vaga.
    """
    if categoria not in {"artigo", "radar"}:
        raise ValueError("Categoria inválida para a cota diária do LinkedIn.")

    db.execute(text("SELECT pg_advisory_xact_lock(741926, 1)"))

    artigo_count = int(db.execute(text("""
        SELECT COUNT(*)
        FROM social_publicacoes sp
        JOIN social_redes sr ON sr.id = sp.rede_id
        WHERE sr.codigo = 'linkedin'
          AND (sp.enviado_em AT TIME ZONE :fuso)::date =
              (NOW() AT TIME ZONE :fuso)::date
          AND sp.estado IN ('enviando', 'publicado', 'requer_conferencia')
    """), {"fuso": FUSO_HORARIO}).scalar_one())

    radar_count = int(db.execute(text("""
        SELECT COUNT(*)
        FROM radar_social_publications
        WHERE platform = 'linkedin'
          AND (COALESCE(published_at, updated_at, created_at) AT TIME ZONE :fuso)::date =
              (NOW() AT TIME ZONE :fuso)::date
          AND status IN ('reserved', 'published')
    """), {"fuso": FUSO_HORARIO}).scalar_one())

    total = artigo_count + radar_count
    categoria_count = artigo_count if categoria == "artigo" else radar_count
    categoria_limite = MAXIMO_ARTIGOS_DIA if categoria == "artigo" else MAXIMO_RADAR_DIA

    if categoria_count >= categoria_limite:
        nome = "Artigo" if categoria == "artigo" else "Radar Tech"
        raise RuntimeError(f"Limite diário do LinkedIn atingido: já existe 1 publicação de {nome} hoje.")
    if total >= MAXIMO_TOTAL_DIA:
        raise RuntimeError("Limite global diário do LinkedIn atingido: máximo de 2 publicações por dia.")

    return {
        "categoria": categoria,
        "artigos_hoje": artigo_count,
        "radar_hoje": radar_count,
        "total_hoje": total,
        "disponivel": MAXIMO_TOTAL_DIA - total,
    }
