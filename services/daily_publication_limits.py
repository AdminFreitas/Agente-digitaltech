"""Reservas transacionais das cotas diárias de publicação do DigitalTech.

As datas de corte seguem America/Sao_Paulo. Reservas confirmadas ou
indeterminadas continuam consumindo a cota; somente falhas comprovadamente
anteriores à publicação podem ser liberadas.
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import text


FUSO_HORARIO = ZoneInfo("America/Sao_Paulo")
LIMITES_SITE = {
    "noticia": 1,
    "artigo": 1,
    "investigacao": 1,
    "radar": 1,
}
LIMITE_LINKEDIN = 2
STATUS_CONSUMIDORES = ("reserved", "published", "uncertain")


class LimiteDiarioAtingido(RuntimeError):
    """A cota diária da categoria/canal já foi reservada ou consumida."""


def data_local_referencia(agora: datetime | None = None):
    instante = agora or datetime.now(FUSO_HORARIO)
    if instante.tzinfo is None:
        instante = instante.replace(tzinfo=FUSO_HORARIO)
    return instante.astimezone(FUSO_HORARIO).date()


def reservar_cota_diaria(
    db,
    categoria: str,
    reservation_key: str,
    *,
    channel: str = "site",
    agora: datetime | None = None,
) -> int:
    """Reserva atomicamente uma cota. O chamador controla commit/rollback."""
    if not isinstance(reservation_key, str) or not reservation_key.strip():
        raise ValueError("reservation_key_obrigatoria")
    if channel == "site":
        if categoria not in LIMITES_SITE:
            raise ValueError(f"categoria_de_cota_invalida:{categoria}")
        limite = LIMITES_SITE[categoria]
    elif channel == "linkedin":
        if categoria not in {"noticia", "artigo", "investigacao", "radar", "social"}:
            raise ValueError(f"categoria_de_cota_invalida:{categoria}")
        limite = LIMITE_LINKEDIN
    else:
        raise ValueError(f"canal_de_cota_invalido:{channel}")

    dia = data_local_referencia(agora)
    chave_lock = f"digitaltech:{channel}:{dia.isoformat()}"
    db.execute(
        text("SELECT pg_advisory_xact_lock(20261225, hashtext(:chave))"),
        {"chave": chave_lock},
    )

    existente = db.execute(
        text("""
            SELECT id, status
            FROM public.daily_publication_reservations
            WHERE channel = :channel
              AND category = :categoria
              AND local_date = :dia
              AND reservation_key = :reservation_key
            LIMIT 1
        """),
        {
            "channel": channel,
            "categoria": categoria,
            "dia": dia,
            "reservation_key": reservation_key.strip(),
        },
    ).first()
    if existente and existente.status in STATUS_CONSUMIDORES:
        return int(existente.id)

    total = db.execute(
        text("""
            SELECT COUNT(*)
            FROM public.daily_publication_reservations
            WHERE channel = :channel
              AND local_date = :dia
              AND status IN ('reserved', 'published', 'uncertain')
              AND (:filtrar_categoria IS FALSE OR category = :categoria)
        """),
        {
            "channel": channel,
            "dia": dia,
            "categoria": categoria,
            "filtrar_categoria": channel == "site",
        },
    ).scalar_one()
    if int(total) >= limite:
        raise LimiteDiarioAtingido(
            f"limite_diario_atingido:{channel}:{categoria}:{dia.isoformat()}:{limite}"
        )

    if existente:
        db.execute(
            text("""
                UPDATE public.daily_publication_reservations
                SET status = 'reserved', updated_at = NOW()
                WHERE id = :id
            """),
            {"id": existente.id},
        )
        return int(existente.id)

    row = db.execute(
        text("""
            INSERT INTO public.daily_publication_reservations
                (channel, category, local_date, reservation_key, status)
            VALUES (:channel, :categoria, :dia, :reservation_key, 'reserved')
            RETURNING id
        """),
        {
            "channel": channel,
            "categoria": categoria,
            "dia": dia,
            "reservation_key": reservation_key.strip(),
        },
    ).scalar_one()
    return int(row)


def atualizar_reserva_cota(db, reservation_id: int, status: str) -> None:
    if status not in {"published", "uncertain", "released"}:
        raise ValueError(f"status_de_reserva_invalido:{status}")
    db.execute(
        text("""
            UPDATE public.daily_publication_reservations
            SET status = :status,
                published_at = CASE WHEN :status = 'published'
                                    THEN COALESCE(published_at, NOW())
                                    ELSE published_at END,
                updated_at = NOW()
            WHERE id = :id
        """),
        {"id": reservation_id, "status": status},
    )


def categoria_cota_conteudo(db, tipo: str, content_id: int) -> str:
    """Distingue artigos evergreen de investigações na tabela compartilhada artigos."""
    if tipo == "noticia":
        return "noticia"
    if tipo != "artigo":
        raise ValueError(f"tipo_de_conteudo_invalido_para_cota:{tipo}")
    row = db.execute(
        text("""
            SELECT CASE
                WHEN c.slug = 'investigacao-digital'
                  OR p.slug = 'investigacao-digital'
                THEN 'investigacao'
                ELSE 'artigo'
            END
            FROM public.artigos a
            LEFT JOIN public.categorias c ON c.id = a.categoria_id
            LEFT JOIN public.categorias p ON p.id = c.parent_id
            WHERE a.id = :content_id
        """),
        {"content_id": int(content_id)},
    ).scalar_one_or_none()
    if row not in {"artigo", "investigacao"}:
        raise ValueError(f"categoria_de_cota_nao_identificada:artigo:{content_id}")
    return row


def categoria_cota_por_categoria_id(db, categoria_id: int) -> str:
    """Classifica a categoria editorial antes de persistir uma publicação manual."""
    row = db.execute(
        text("""
            SELECT CASE
                WHEN c.slug = 'investigacao-digital'
                  OR p.slug = 'investigacao-digital'
                THEN 'investigacao'
                ELSE 'artigo'
            END
            FROM public.categorias c
            LEFT JOIN public.categorias p ON p.id = c.parent_id
            WHERE c.id = :categoria_id
              AND c.ativo = true
        """),
        {"categoria_id": int(categoria_id)},
    ).scalar_one_or_none()
    if row not in {"artigo", "investigacao"}:
        raise ValueError(f"categoria_de_cota_nao_identificada:{categoria_id}")
    return row


def verificar_cota_diaria(
    db,
    categoria: str,
    *,
    channel: str = "site",
    agora: datetime | None = None,
) -> int:
    """Consulta a disponibilidade antes de gerar conteúdo; não substitui a reserva."""
    if channel == "site":
        if categoria not in LIMITES_SITE:
            raise ValueError(f"categoria_de_cota_invalida:{categoria}")
        limite = LIMITES_SITE[categoria]
    elif channel == "linkedin":
        if categoria not in {"noticia", "artigo", "investigacao", "radar", "social"}:
            raise ValueError(f"categoria_de_cota_invalida:{categoria}")
        limite = LIMITE_LINKEDIN
    else:
        raise ValueError(f"canal_de_cota_invalido:{channel}")

    dia = data_local_referencia(agora)
    chave_lock = f"digitaltech:{channel}:{dia.isoformat()}"
    db.execute(
        text("SELECT pg_advisory_xact_lock(20261225, hashtext(:chave))"),
        {"chave": chave_lock},
    )
    total = db.execute(
        text("""
            SELECT COUNT(*)
            FROM public.daily_publication_reservations
            WHERE channel = :channel
              AND local_date = :dia
              AND status IN ('reserved', 'published', 'uncertain')
              AND (:filtrar_categoria IS FALSE OR category = :categoria)
        """),
        {
            "channel": channel,
            "dia": dia,
            "categoria": categoria,
            "filtrar_categoria": channel == "site",
        },
    ).scalar_one()
    disponivel = limite - int(total)
    if disponivel <= 0:
        raise LimiteDiarioAtingido(
            f"limite_diario_atingido:{channel}:{categoria}:{dia.isoformat()}:{limite}"
        )
    return disponivel
