"""
linkedin_share_repository.py — Acesso a dados de linkedin_shares

Responsabilidade única:
- CRUD e consultas sobre a tabela linkedin_shares.

Não é responsabilidade deste módulo:
- Chamar a API do LinkedIn (isso é publisher.py).
- Decidir QUANDO publicar (isso é social_service.py).
"""

from datetime import datetime
from typing import Optional

import psycopg2
import psycopg2.extras


class LinkedInShareRepository:
    def __init__(self, connection):
        # Reaproveita a mesma conexão/pool usada pelos outros repositories
        self._conn = connection

    def buscar_pendentes(self, limite: int = 2) -> list[dict]:
        """
        Retorna artigos já publicados no blog que ainda não têm
        registro em linkedin_shares (ou seja: nunca foram enviados
        ao LinkedIn).

        Parâmetros:
            limite: quantos artigos retornar por chamada (evita
                    estourar o limite diário de posts do LinkedIn).
        """
        sql = """
            SELECT a.id, a.titulo, a.slug, a.resumo
            FROM artigos a
            LEFT JOIN linkedin_shares ls ON ls.artigo_id = a.id
            WHERE a.status = 'publicado'
              AND ls.artigo_id IS NULL
            ORDER BY a.data_publicacao DESC
            LIMIT %s;
        """
        with self._conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(sql, (limite,))
            return cur.fetchall()

    def marcar_pendente(self, artigo_id: int) -> None:
        """
        Reserva a linha antes de tentar publicar, evitando que o
        agente publique o mesmo artigo duas vezes se rodar em
        paralelo ou for chamado de novo por engano.
        """
        sql = """
            INSERT INTO linkedin_shares (artigo_id, status)
            VALUES (%s, 'pendente')
            ON CONFLICT (artigo_id) DO NOTHING;
        """
        with self._conn.cursor() as cur:
            cur.execute(sql, (artigo_id,))
        self._conn.commit()

    def marcar_publicado(self, artigo_id: int, post_id: str) -> None:
        sql = """
            UPDATE linkedin_shares
            SET status = 'publicado',
                post_id = %s,
                publicado_em = NOW(),
                atualizado_em = NOW()
            WHERE artigo_id = %s;
        """
        with self._conn.cursor() as cur:
            cur.execute(sql, (post_id, artigo_id))
        self._conn.commit()

    def marcar_erro(self, artigo_id: int, mensagem: str) -> None:
        sql = """
            UPDATE linkedin_shares
            SET status = 'erro',
                tentativas = tentativas + 1,
                mensagem_erro = %s,
                atualizado_em = NOW()
            WHERE artigo_id = %s;
        """
        with self._conn.cursor() as cur:
            cur.execute(sql, (mensagem, artigo_id))
        self._conn.commit()