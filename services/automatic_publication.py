"""Controle e recuperação idempotente das publicações automáticas.

Somente os pipelines automáticos registram execuções nesta tabela. O fluxo
manual do CRM não importa nem chama este módulo.
"""
from __future__ import annotations

import os
import re

from sqlalchemy import text
from sqlalchemy.orm import Session

from config.database import SessionLocal
from services.database_errors import classificar_erro_banco
from services.daily_publication_limits import (
    LimiteDiarioAtingido, reservar_cota_diaria, atualizar_reserva_cota,
)


TIPOS_VALIDOS = {"artigo", "noticia", "investigacao"}
LEASE_MINUTOS = 60  # Maior que o timeout máximo de 45 min dos workflows.


def _registrar_evento_recuperacao(
    evento: str, content_type: str, item: dict, erro: object | None = None
) -> None:
    """Registra cada tentativa nos logs do GitHub Actions, sem depender do Neon."""
    contexto = contexto_execucao_github()
    campos = (
        "publication_recovery_event=%s content_type=%s journal_run_id=%s "
        "slug=%s recovery_attempt=%s github_run_id=%s github_run_attempt=%s "
        "workflow=%s"
    )
    valores = (
        evento,
        content_type,
        item.get("id"),
        item.get("slug"),
        item.get("recovery_attempt"),
        contexto.get("github_run_id", "local"),
        contexto.get("github_run_attempt", 1),
        contexto.get("github_workflow") or "indefinido",
    )
    linha = campos % valores
    if erro is not None:
        linha += f" error={_sanitizar_erro(erro, limite=500)}"
    # stdout é capturado pelo GitHub Actions independentemente da configuração
    # de logging do processo ou do nível efetivo do logger raiz.
    print(linha, flush=True)


def _sanitizar_erro(erro: object, limite: int = 2000) -> str:
    texto = str(erro or "falha_sem_detalhe")
    categoria_banco = classificar_erro_banco(erro)
    if categoria_banco:
        texto = f"{categoria_banco}: {texto}"
    texto = re.sub(r"(?i)\b(bearer\s+)[A-Za-z0-9._~+/=-]+", r"\1[REDACTED]", texto)
    texto = re.sub(
        r"(?i)\b(api[_-]?key|token|password|secret|authorization)(\s*[:=]\s*)[^\s,;]+",
        r"\1\2[REDACTED]",
        texto,
    )
    texto = re.sub(r"(?i)(https?://[^\s?#]+)\?[^\s#]*", r"\1?[REDACTED]", texto)
    texto = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()[:limite]

def contexto_execucao_github(env: dict | None = None) -> dict:
    """Extrai somente identificadores não secretos fornecidos pelo GitHub Actions."""
    origem = os.environ if env is None else env
    run_id = str(origem.get("GITHUB_RUN_ID") or "").strip()
    if not run_id.isdigit():
        return {}

    tentativa = str(origem.get("GITHUB_RUN_ATTEMPT") or "1").strip()
    if not tentativa.isdigit() or int(tentativa) < 1:
        tentativa = "1"

    return {
        "github_run_id": int(run_id),
        "github_run_attempt": int(tentativa),
        "github_workflow": (origem.get("GITHUB_WORKFLOW") or "")[:255] or None,
        "github_event_name": (origem.get("GITHUB_EVENT_NAME") or "")[:80] or None,
        "github_sha": (origem.get("GITHUB_SHA") or "")[:40] or None,
        "github_ref": (origem.get("GITHUB_REF") or "")[:255] or None,
        "github_repository": (origem.get("GITHUB_REPOSITORY") or "")[:255] or None,
    }


def _rastreabilidade_github_disponivel(db) -> bool:
    """Detecta a migration opcional sem quebrar produção antes de sua aplicação."""
    quantidade = db.execute(
        text("""
            SELECT COUNT(*)
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'automatic_publication_runs'
              AND column_name IN (
                'github_run_id', 'github_run_attempt', 'github_workflow',
                'github_event_name', 'github_sha', 'github_ref', 'github_repository'
              )
        """)
    ).scalar_one()
    return int(quantidade) == 7


def iniciar_execucao(db, content_type: str, slug: str) -> int:
    if content_type not in TIPOS_VALIDOS:
        raise ValueError(f"Tipo de publicação automática inválido: {content_type}")
    if not isinstance(slug, str) or not slug.strip():
        raise ValueError("Slug obrigatório para registrar publicação automática.")

    contexto = contexto_execucao_github()
    if contexto and _rastreabilidade_github_disponivel(db):
        row = db.execute(
            text("""
                INSERT INTO automatic_publication_runs
                    (content_type, slug, status, attempts, created_at, updated_at,
                     github_run_id, github_run_attempt, github_workflow,
                     github_event_name, github_sha, github_ref, github_repository)
                VALUES
                    (:tipo, :slug, 'pending', 0, NOW(), NOW(),
                     :github_run_id, :github_run_attempt, :github_workflow,
                     :github_event_name, :github_sha, :github_ref, :github_repository)
                ON CONFLICT (content_type, slug) DO UPDATE
                SET status = 'pending', attempts = 0, last_error = NULL,
                    lease_until = NULL, created_at = NOW(), updated_at = NOW(),
                    github_run_id = EXCLUDED.github_run_id,
                    github_run_attempt = EXCLUDED.github_run_attempt,
                    github_workflow = EXCLUDED.github_workflow,
                    github_event_name = EXCLUDED.github_event_name,
                    github_sha = EXCLUDED.github_sha,
                    github_ref = EXCLUDED.github_ref,
                    github_repository = EXCLUDED.github_repository
                WHERE automatic_publication_runs.content_type = EXCLUDED.content_type
                  AND automatic_publication_runs.status = 'failed'
                  AND automatic_publication_runs.content_id IS NULL
                RETURNING id
            """),
            {"tipo": content_type, "slug": slug.strip(), **contexto},
        ).fetchone()
    else:
        # Compatibilidade temporária: funciona antes da aplicação da migration 011.
        row = db.execute(
            text("""
                INSERT INTO automatic_publication_runs
                    (content_type, slug, status, attempts, created_at, updated_at)
                VALUES (:tipo, :slug, 'pending', 0, NOW(), NOW())
                ON CONFLICT (content_type, slug) DO UPDATE
                SET status = 'pending', attempts = 0, last_error = NULL,
                    lease_until = NULL, created_at = NOW(), updated_at = NOW()
                WHERE automatic_publication_runs.content_type = EXCLUDED.content_type
                  AND automatic_publication_runs.status = 'failed'
                  AND automatic_publication_runs.content_id IS NULL
                RETURNING id
            """),
            {"tipo": content_type, "slug": slug.strip()},
        ).fetchone()
    if row is None:
        raise RuntimeError(
            "publicacao_automatica_ja_registrada_para_slug; "
            "a recuperação existente deve ser concluída antes de uma nova geração."
        )
    db.commit()
    return int(row[0])


def vincular_conteudo(db, run_id: int, content_id: int) -> None:
    """Vincula o conteúdo na mesma transação que persiste o registro principal."""
    resultado = db.execute(
        text("""
            UPDATE automatic_publication_runs
            SET content_id = :content_id,
                status = 'processing',
                attempts = GREATEST(attempts, 1),
                lease_until = NOW() + (:lease_minutos * INTERVAL '1 minute'),
                updated_at = NOW()
            WHERE id = :id AND status = 'pending' AND content_id IS NULL
        """),
        {"id": run_id, "content_id": content_id, "lease_minutos": LEASE_MINUTOS},
    )
    if resultado.rowcount != 1:
        raise RuntimeError("journal_publicacao_nao_reservado; persistência cancelada.")


def marcar_publicada(db, run_id: int) -> None:
    db.execute(
        text("""
            UPDATE automatic_publication_runs
            SET status = 'published', published_at = COALESCE(published_at, NOW()),
                last_error = NULL, lease_until = NULL, updated_at = NOW()
            WHERE id = :id
        """),
        {"id": run_id},
    )
    db.commit()


def marcar_pendente(db, run_id: int, erro: object) -> None:
    detalhe = _sanitizar_erro(erro)
    db.execute(
        text("""
            UPDATE automatic_publication_runs
            SET status = CASE WHEN attempts >= 5 THEN 'failed' ELSE 'pending' END,
                last_error = :erro, lease_until = NULL, updated_at = NOW()
            WHERE id = :id AND status <> 'published'
        """),
        {"id": run_id, "erro": detalhe},
    )
    db.commit()


def marcar_falha_sem_conteudo(db, run_id: int, erro: object) -> None:
    """Libera com segurança uma execução cujo conteúdo não chegou a ser persistido."""
    detalhe = _sanitizar_erro(erro)
    db.execute(
        text("""
            UPDATE automatic_publication_runs
            SET status = 'failed', last_error = :erro,
                lease_until = NULL, updated_at = NOW()
            WHERE id = :id AND content_id IS NULL AND status <> 'published'
        """),
        {"id": run_id, "erro": detalhe},
    )
    db.commit()


def _reservar_pendentes(content_type: str, limite: int = 20) -> list[dict]:
    db = SessionLocal()
    try:
        db.execute(
            text("""
                UPDATE automatic_publication_runs
                SET status = 'failed', lease_until = NULL, updated_at = NOW(),
                    last_error = COALESCE(last_error, 'limite_de_tentativas_atingido')
                WHERE content_type = :tipo AND status = 'processing'
                  AND lease_until < NOW() AND attempts >= 5
            """),
            {"tipo": content_type},
        )
        db.execute(
            text("""
                UPDATE automatic_publication_runs
                SET status = 'failed', updated_at = NOW(),
                    last_error = COALESCE(last_error, 'execucao_interrompida_antes_da_persistencia')
                WHERE content_type = :tipo AND status = 'pending'
                  AND content_id IS NULL AND created_at < NOW() - INTERVAL '20 minutes'
            """),
            {"tipo": content_type},
        )
        rows = db.execute(
            text("""
                SELECT id, content_id, slug, attempts + 1 AS recovery_attempt
                FROM automatic_publication_runs
                WHERE content_type = :tipo
                  AND content_id IS NOT NULL
                  AND attempts < 5
                  AND (
                    status = 'pending'
                    OR (status = 'processing' AND lease_until < NOW())
                  )
                ORDER BY created_at
                LIMIT :limite
                FOR UPDATE SKIP LOCKED
            """),
            {"tipo": content_type, "limite": limite},
        ).fetchall()
        reservados = []
        for row in rows:
            db.execute(
                text("""
                    UPDATE automatic_publication_runs
                    SET status = 'processing', attempts = attempts + 1,
                        lease_until = NOW() + (:minutos * INTERVAL '1 minute'),
                        updated_at = NOW()
                    WHERE id = :id
                """),
                {"id": row.id, "minutos": LEASE_MINUTOS},
            )
            reservados.append(
                {
                    "id": row.id,
                    "content_id": row.content_id,
                    "slug": row.slug,
                    "recovery_attempt": row.recovery_attempt,
                }
            )
        db.commit()
        return reservados
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def recuperar_publicacoes_pendentes(content_type: str, limite: int = 20) -> dict:
    """Retoma somente conteúdo explicitamente registrado pelos agentes."""
    if content_type not in TIPOS_VALIDOS:
        raise ValueError(f"Tipo de publicação automática inválido: {content_type}")

    pendentes = _reservar_pendentes(content_type, limite=limite)
    recuperadas = []
    falhas = []

    for item in pendentes:
        _registrar_evento_recuperacao("started", content_type, item)
        db = None
        quota_id = None
        try:
            db = SessionLocal()
            try:
                # Em produção SessionLocal sempre retorna Session SQLAlchemy.
                # Doubles usados por consumidores externos/testes não possuem
                # transação PostgreSQL real e não devem simular a reserva.
                if isinstance(db, Session):
                    quota_id = reservar_cota_diaria(db, content_type, item["slug"])
                    db.commit()
            except LimiteDiarioAtingido as erro_limite:
                db.rollback()
                db.execute(
                    text("""
                        UPDATE automatic_publication_runs
                        SET status = 'pending',
                            attempts = GREATEST(attempts - 1, 0),
                            lease_until = NULL,
                            last_error = :erro, updated_at = NOW()
                        WHERE id = :id AND status = 'processing'
                    """),
                    {"id": item["id"], "erro": _sanitizar_erro(erro_limite)},
                )
                db.commit()
                _registrar_evento_recuperacao(
                    "deferred_daily_limit", content_type, item, erro_limite
                )
                falhas.append({
                    "slug": item["slug"],
                    "erro": _sanitizar_erro(erro_limite, limite=500),
                })
                continue

            if content_type == "noticia":
                from repositories.noticia_repository import NoticiaRepository
                registro = NoticiaRepository(db).buscar_por_id(item["content_id"])
            else:
                from repositories.artigo_repository import ArtigoRepository
                registro = ArtigoRepository(db).buscar_por_id(item["content_id"])

            if registro is None:
                raise RuntimeError(
                    f"Conteúdo automático {content_type} id={item['content_id']} não existe."
                )

            if getattr(registro, "status", None) != "publicado":
                if content_type == "noticia":
                    from agents.publisher import publicar_noticia
                    publicar_noticia(db, item["content_id"])
                else:
                    from agents.publisher import publicar
                    publicar(db, item["content_id"])

            if quota_id is not None:
                atualizar_reserva_cota(db, quota_id, "published")
            db.execute(
                text("""
                    UPDATE automatic_publication_runs
                    SET status = 'published', published_at = COALESCE(published_at, NOW()),
                        last_error = NULL, lease_until = NULL, updated_at = NOW()
                    WHERE id = :id
                """),
                {"id": item["id"]},
            )
            db.commit()
            recuperadas.append(item["slug"])
            _registrar_evento_recuperacao("completed", content_type, item)
        except Exception as erro:
            if db is not None:
                db.rollback()
            _registrar_evento_recuperacao("failed", content_type, item, erro)
            falhas.append({"slug": item["slug"], "erro": _sanitizar_erro(erro, limite=500)})
            try:
                if db is None:
                    raise RuntimeError("sessao_banco_indisponivel_para_atualizar_journal")
                if quota_id is not None:
                    atualizar_reserva_cota(db, quota_id, "uncertain")
                db.execute(
                    text("""
                        UPDATE automatic_publication_runs
                        SET status = CASE WHEN attempts >= 5 THEN 'failed' ELSE 'pending' END,
                            last_error = :erro, lease_until = NULL, updated_at = NOW()
                        WHERE id = :id AND status <> 'published'
                    """),
                    {"id": item["id"], "erro": _sanitizar_erro(erro)},
                )
                db.commit()
            except Exception:
                if db is not None:
                    db.rollback()
        finally:
            if db is not None:
                db.close()

    return {"recuperadas": recuperadas, "falhas": falhas}
