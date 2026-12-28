"""Classificação determinística de falhas de conexão com o PostgreSQL/Neon.

A classificação não executa retries. Em particular, cota excedida não deve ser
tratada como erro de schema nem provocar repetição imediata da operação.
"""
from __future__ import annotations


def classificar_erro_banco(erro: object) -> str | None:
    """Retorna uma categoria estável para falhas conhecidas de banco."""
    pendentes = [erro]
    vistos: set[int] = set()
    mensagens: list[str] = []
    sqlstates: set[str] = set()

    while pendentes:
        atual = pendentes.pop()
        if atual is None or id(atual) in vistos:
            continue
        vistos.add(id(atual))
        mensagens.append(str(atual).casefold())

        for atributo in ("sqlstate", "pgcode"):
            valor = getattr(atual, atributo, None)
            if valor:
                sqlstates.add(str(valor))

        for atributo in ("orig", "__cause__", "__context__"):
            relacionado = getattr(atual, atributo, None)
            if relacionado is not None and relacionado is not atual:
                pendentes.append(relacionado)

    mensagem = " ".join(mensagens)
    if (
        "your account or project has exceeded the quota" in mensagem
        or "compute quota exceeded" in mensagem
        or "quota exceeded" in mensagem
    ):
        return "neon_quota_exceeded"
    if "53300" in sqlstates or "too many connections" in mensagem:
        return "database_connection_limit"
    if any(
        termo in mensagem
        for termo in (
            "connection timed out",
            "connect timeout",
            "could not connect",
            "connection refused",
            "server closed the connection",
            "connection is closed",
        )
    ):
        return "database_connectivity"
    return None
