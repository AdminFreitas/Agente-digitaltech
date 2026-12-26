"""Persistência única, idempotente e auditável para todas as redes sociais."""
from sqlalchemy import text
from sqlalchemy.orm import Session

from social.linkedin.daily_limit import reservar_cota_diaria


class SocialPublicationRepository:
    def __init__(self, db: Session):
        self.db = db

    def buscar_artigo(self, artigo_id: int):
        return self.db.execute(text("""
            SELECT id, titulo, slug, resumo, conteudo_md, imagem_url, imagem_alt
            FROM artigos
            WHERE id = :artigo_id AND status = 'publicado'
        """), {"artigo_id": artigo_id}).mappings().first()

    def rede_ativa(self, codigo: str) -> bool:
        return bool(self.db.execute(text("""
            SELECT EXISTS(
                SELECT 1 FROM social_redes WHERE codigo=:codigo AND ativa=TRUE
            )
        """), {"codigo": codigo}).scalar_one())

    def reservar_publicacao(self, rede_codigo: str, artigo_id: int,
                            conta_destino: str, imagem_url: str,
                            url_com_utm: str) -> int:
        rede = self.db.execute(text("""
            SELECT id, teto_diario FROM social_redes
            WHERE codigo=:codigo AND ativa=TRUE FOR UPDATE
        """), {"codigo": rede_codigo}).mappings().first()
        if rede is None:
            raise RuntimeError(f"Rede {rede_codigo} inativa no circuit breaker social_redes.")

        rede_id, teto = rede["id"], int(rede["teto_diario"])
        existente = self.db.execute(text("""
            SELECT id, estado, tentativas, proxima_tentativa_em
            FROM social_publicacoes
            WHERE artigo_id=:artigo_id AND rede_id=:rede_id
              AND conta_destino=:conta AND versao_conteudo=1
            FOR UPDATE
        """), {"artigo_id": artigo_id, "rede_id": rede_id,
              "conta": conta_destino}).mappings().first()

        if existente:
            if existente["estado"] != "erro_temporario":
                raise RuntimeError(
                    f"Publicação já registrada em {rede_codigo} "
                    f"(estado={existente['estado']}); duplicidade bloqueada."
                )
            if int(existente["tentativas"] or 0) >= 3:
                raise RuntimeError(
                    f"Publicação em {rede_codigo} atingiu o máximo de 3 tentativas."
                )
            proxima = existente["proxima_tentativa_em"]
            if proxima is not None:
                liberada = self.db.execute(
                    text("SELECT :proxima <= NOW()"),
                    {"proxima": proxima},
                ).scalar_one()
            else:
                liberada = self.db.execute(
                    text("SELECT atualizado_em <= NOW() - INTERVAL '30 minutes' "
                         "FROM social_publicacoes WHERE id=:id"),
                    {"id": existente["id"]},
                ).scalar_one()
            if not liberada:
                raise RuntimeError(
                    f"Publicação em {rede_codigo} ainda está no intervalo de retry."
                )

        if teto <= 0:
            raise RuntimeError(f"Teto diário de {rede_codigo} desativado ({teto}).")
        if rede_codigo == "linkedin":
            # O advisory lock permanece ativo até o INSERT/UPDATE e o commit abaixo.
            reservar_cota_diaria(self.db, "artigo")
        else:
            enviados = self.db.execute(text("""
                SELECT COUNT(*) FROM social_publicacoes
                WHERE rede_id=:rede_id AND conta_destino=:conta
                  AND enviado_em >= date_trunc('day', NOW())
                  AND estado IN ('enviando','publicado','requer_conferencia')
            """), {"rede_id": rede_id, "conta": conta_destino}).scalar_one()
            if int(enviados) >= teto:
                raise RuntimeError(f"Teto diário de {rede_codigo} atingido ({teto}).")

        if existente:
            publicacao_id = existente["id"]
            self.db.execute(text("""
                UPDATE social_publicacoes SET estado='enviando',
                  tentativas=tentativas+1, mensagem_erro=NULL,
                  imagem_url_final=:imagem, url_com_utm=:url,
                  proxima_tentativa_em=NULL, enviado_em=NOW(), atualizado_em=NOW()
                WHERE id=:id
            """), {"id": publicacao_id, "imagem": imagem_url,
                  "url": url_com_utm})
        else:
            publicacao_id = self.db.execute(text("""
                INSERT INTO social_publicacoes
                  (artigo_id, rede_id, conta_destino, versao_conteudo,
                   estado, imagem_url_final, url_com_utm, tentativas, enviado_em)
                VALUES (:artigo_id,:rede_id,:conta,1,'enviando',
                        :imagem,:url,1,NOW()) RETURNING id
            """), {"artigo_id": artigo_id, "rede_id": rede_id,
                  "conta": conta_destino, "imagem": imagem_url,
                  "url": url_com_utm}).scalar_one()

        self._auditar(rede_id, publicacao_id, "publicacao_reservada",
                      {"rede": rede_codigo, "artigo_id": artigo_id})
        self.db.commit()
        return int(publicacao_id)

    def reservar_linkedin(self, artigo_id: int, conta_destino: str,
                          imagem_url: str | None, url_com_utm: str | None = None) -> int:
        return self.reservar_publicacao("linkedin", artigo_id, conta_destino,
                                        imagem_url or "", url_com_utm or "")

    def _auditar(self, rede_id: int, publicacao_id: int, evento: str,
                 detalhe: dict | None = None):
        self.db.execute(text("""
            INSERT INTO social_auditoria (rede_id, publicacao_id, evento, detalhe)
            VALUES (:rede_id, :publicacao_id, :evento, CAST(:detalhe AS JSONB))
        """), {"rede_id": rede_id, "publicacao_id": publicacao_id,
              "evento": evento, "detalhe": __import__("json").dumps(detalhe or {})})

    def _atualizar_estado(self, publicacao_id: int, estado: str,
                          evento: str, campos: dict):
        self.db.execute(text(f"""
            UPDATE social_publicacoes SET estado=:estado,
              atualizado_em=NOW(), mensagem_erro=:erro,
              proxima_tentativa_em=CASE
                WHEN :estado='erro_temporario' THEN NOW() + INTERVAL '30 minutes'
                ELSE NULL
              END,
              post_id_externo=COALESCE(:post_id, post_id_externo),
              url_post=COALESCE(:post_url, url_post),
              texto=COALESCE(:texto, texto),
              publicado_em=CASE WHEN :estado='publicado' THEN NOW() ELSE publicado_em END
            WHERE id=:id
        """), {"estado": estado, "id": publicacao_id,
              "erro": campos.get("erro"), "post_id": campos.get("post_id"),
              "post_url": campos.get("post_url"), "texto": campos.get("texto")})
        row = self.db.execute(text("""
            SELECT rede_id FROM social_publicacoes WHERE id=:id
        """), {"id": publicacao_id}).first()
        if row:
            self._auditar(row[0], publicacao_id, evento,
                          {"estado": estado, "erro": (campos.get("erro") or "")[:500]})
        self.db.commit()

    def marcar_publicado(self, publicacao_id: int, post_id: str,
                         texto: str, post_url: str | None = None):
        self._atualizar_estado(publicacao_id, "publicado", "publicacao_confirmada",
                               {"post_id": post_id, "texto": texto, "post_url": post_url})

    def marcar_erro(self, publicacao_id: int, mensagem: str):
        self._atualizar_estado(publicacao_id, "erro_temporario", "publicacao_falhou",
                               {"erro": mensagem[:4000]})

    def marcar_requer_conferencia(self, publicacao_id: int, mensagem: str):
        self._atualizar_estado(publicacao_id, "requer_conferencia",
                               "resultado_indeterminado", {"erro": mensagem[:4000]})
