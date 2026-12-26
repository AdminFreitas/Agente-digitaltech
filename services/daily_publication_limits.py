"""Reservas transacionais das cotas diárias de publicação do site DigitalTech.

As datas de corte seguem America/Sao_Paulo. Reservas confirmadas ou
indeterminadas continuam consumindo a cota; somente falhas comprovadamente
anteriores à publicação podem ser liberadas. O limite do LinkedIn é tratado
separadamente pela fila social, que precisa contar as duas tabelas de origem.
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
STATUS_CONSUMIDORES = ("reserved", "published", "uncertain")


class LimiteDiarioAtingido(RuntimeError):
    """A cota diária da categoria já foi reservada ou consumida."""


def data_local_referencia(agora: datetime | None = None):
    instante = agora or datetime.now(FUSO_HORARIO)
    if instante.tzinfo is None:
        instante = instante.replace(tzinfo=FUSO_HORARIO)
    return instante.astimezone(FUSO_HORARIO).date()


def _cotas_instaladas(db) -> bool:
    """Só usa a cota quando tabela, permissões e sequence estão disponíveis."""
    return bool(db.execute(text("""
        SELECT CASE
            WHEN to_regclass('public.daily_publication_reservations') IS NULL
              OR to_regclass('public.daily_publication_reservations_id_seq') IS NULL
            THEN false
            ELSE
                has_table_privilege(
                    current_user, 'public.daily_publication_reservations', 'SELECT'
                )
                AND has_table_privilege(
                    current_user, 'public.daily_publication_reservations', 'INSERT'
                )
                AND has_table_privilege(
                    current_user, 'public.daily_publication_reservations', 'UPDATE'
                )
                AND (
                    has_sequence_privilege(
                        current_user, 'public.daily_publication_reservations_id_seq', 'USAGE'
                    )
                    OR has_sequence_privilege(
                        current_user, 'public.daily_publication_reservations_id_seq', 'UPDATE'
                    )
                )
        END
    """)).scalar_one())


def _bloquear_categoria(db, categoria: str, dia) -> None:
    if categoria not in LIMITES_SITE:
        raise ValueError(f"categoria_de_cota_invalida:{categoria}")
    chave_lock = f"digitaltech:site:{dia.isoformat()}"
    db.execute(
        text("SELECT pg_advisory_xact_lock(20261225, hashtext(:chave))"),
        {"chave": chave_lock},
    )


def _contar_reservas(db, categoria: str, dia) -> int:
    total = db.execute(
        text("""
            SELECT COUNT(*)
            FROM public.daily_publication_reservations
            WHERE channel = 'site'
              AND category = :categoria
              AND local_date = :dia
              AND status IN ('reserved', 'published', 'uncertain')
        """),
        {"categoria": categoria, "dia": dia},
    ).scalar_one()
    return int(total)


def reservar_cota_diaria(
    db,
    categoria: str,
    reservation_key: str,
    *,
    agora: datetime | None = None,
) -> int | None:
    """Reserva atomicamente quando o recurso está instalado e acessível."""
    if not isinstance(reservation_key, str) or not reservation_key.strip():
        raise ValueError("reservation_key_obrigatoria")
    if categoria not in LIMITES_SITE:
        raise ValueError(f"categoria_de_cota_invalida:{categoria}")

    if not _cotas_instaladas(db):
        print(
            "[Cota] daily_publication_reservations ausente; "
            "publicação prossegue sem reserva transacional.",
            flush=True,
        )
        return None

    dia = data_local_referencia(agora)
    _bloquear_categoria(db, categoria, dia)

    existente = db.execute(
        text("""
            SELECT id, status
            FROM public.daily_publication_reservations
            WHERE channel = 'site'
              AND category = :categoria
              AND local_date = :dia
              AND reservation_key = :reservation_key
            LIMIT 1
        """),
        {
            "categoria": categoria,
            "dia": dia,
            "reservation_key": reservation_key.strip(),
        },
    ).first()
    if existente and existente.status in STATUS_CONSUMIDORES:
        # A mesma chave não pode autorizar uma segunda publicação. Retornar o
        # ID permitiria reutilizar uma reserva publicada/indeterminada e enviar
        # novamente o mesmo conteúdo sem consumir uma nova cota.
        raise LimiteDiarioAtingido(
            f"reserva_diaria_ja_utilizada:site:{categoria}:{dia.isoformat()}:"
            f"{reservation_key.strip()}:{existente.status}"
        )

    total = _contar_reservas(db, categoria, dia)
    if total >= LIMITES_SITE[categoria]:
        raise LimiteDiarioAtingido(
            f"limite_diario_atingido:site:{categoria}:{dia.isoformat()}:{LIMITES_SITE[categoria]}"
        )

    if existente:
        db.execute(
            text("""
                UPDATE public.daily_publication_reservations
                SET status = 'reserved', updated_at = NOW()
                WHERE id = :id AND status = 'released'
            """),
            {"id": existente.id},
        )
        if existente.status != "released":
            raise RuntimeError(f"estado_de_reserva_nao_reutilizavel:{existente.status}")
        return int(existente.id)

    row = db.execute(
        text("""
            INSERT INTO public.daily_publication_reservations
                (channel, category, local_date, reservation_key, status)
            VALUES ('site', :categoria, :dia, :reservation_key, 'reserved')
            RETURNING id
        """),
        {
            "categoria": categoria,
            "dia": dia,
            "reservation_key": reservation_key.strip(),
        },
    ).scalar_one()
    return int(row)


def atualizar_reserva_cota(db, reservation_id: int | None, status: str) -> None:
    """Aplica somente transições válidas; estados confirmados nunca são liberados.

    Transições permitidas:
    - reserved -> published | uncertain | released
    - uncertain -> published
    - published -> published (idempotência)
    - uncertain -> uncertain (idempotência)

    A condição é verificada no próprio UPDATE para evitar corridas entre sessões.
    """
    if reservation_id is None:
        return
    if status not in {"published", "uncertain", "released"}:
        raise ValueError(f"status_de_reserva_invalido:{status}")
    resultado = db.execute(
        text("""
            UPDATE public.daily_publication_reservations
            SET status = :status,
                published_at = CASE WHEN :status = 'published'
                                    THEN COALESCE(published_at, NOW())
                                    ELSE published_at END,
                updated_at = NOW()
            WHERE id = :id
              AND (
                    status = :status
                    OR (status = 'reserved' AND :status IN ('published', 'uncertain', 'released'))
                    OR (status = 'uncertain' AND :status = 'published')
              )
        """),
        {"id": reservation_id, "status": status},
    )
    if resultado.rowcount != 1:
        raise RuntimeError(
            f"transicao_de_reserva_nao_permitida:id={reservation_id}:destino={status}"
        )


def verificar_cota_diaria(
    db,
    categoria: str,
    *,
    agora: datetime | None = None,
) -> int:
    """Consulta a disponibilidade antes de gerar conteúdo; não substitui a reserva."""
    if categoria not in LIMITES_SITE:
        raise ValueError(f"categoria_de_cota_invalida:{categoria}")
    if not _cotas_instaladas(db):
        print(
            "[Cota] daily_publication_reservations ausente; "
            "checagem de cota ignorada sem bloquear a publicação.",
            flush=True,
        )
        return LIMITES_SITE[categoria]
    dia = data_local_referencia(agora)
    _bloquear_categoria(db, categoria, dia)
    disponivel = LIMITES_SITE[categoria] - _contar_reservas(db, categoria, dia)
    if disponivel <= 0:
        raise LimiteDiarioAtingido(
            f"limite_diario_atingido:site:{categoria}:{dia.isoformat()}:{LIMITES_SITE[categoria]}"
        )
    return disponivel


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
