"""
Persistência e limites operacionais do fluxo de publicação no LinkedIn.
Não cria nem altera schema: depende da migração social/sql/001_social_distribuicao.sql.
"""
from sqlalchemy import text
from sqlalchemy.orm import Session


class SocialPublicationRepository:
    def __init__(self, db: Session):
        self.db = db

    def buscar_artigo(self, artigo_id: int):
        return self.db.execute(text("""
            SELECT id, titulo, slug, resumo, conteudo_md, imagem_url, imagem_alt
            FROM artigos
            WHERE id = :artigo_id AND status = 'publicado'
        """), {"artigo_id": artigo_id}).mappings().first()

    def reservar_linkedin(
        self,
        artigo_id: int,
        conta_destino: str,
        imagem_url: str | None,
        url_com_utm: str | None = None,
    ) -> int:
        # O lock na rede serializa reservas, evitando duas publicações
        # simultâneas que ultrapassem o teto diário configurado.
        rede = self.db.execute(text("""
            SELECT id, teto_diario
            FROM social_redes
            WHERE codigo = 'linkedin' AND ativa = TRUE
            FOR UPDATE
        """)).mappings().first()
        if rede is None:
            raise RuntimeError(
                "LinkedIn não está habilitado em social_redes. "
                "Confirme a ativação da rede antes de publicar."
            )

        rede_id = rede["id"]
        teto_diario = int(rede["teto_diario"])

        existente = self.db.execute(text("""
            SELECT id, estado FROM social_publicacoes
            WHERE artigo_id = :artigo_id AND rede_id = :rede_id
              AND conta_destino = :conta_destino AND versao_conteudo = 1
            FOR UPDATE
        """), {
            "artigo_id": artigo_id,
            "rede_id": rede_id,
            "conta_destino": conta_destino,
        }).mappings().first()

        # Registros em erro temporário podem ser retomados. Publicações
        # enviadas, publicadas ou ambíguas não podem ser duplicadas.
        if existente and existente["estado"] not in ("erro_temporario",):
            raise RuntimeError(
                f"Publicação já registrada para este artigo "
                f"(estado={existente['estado']}); não será duplicada."
            )

        enviados_hoje = self.db.execute(text("""
            SELECT COUNT(*)
            FROM social_publicacoes
            WHERE rede_id = :rede_id
              AND conta_destino = :conta_destino
              AND enviado_em >= date_trunc('day', NOW())
              AND estado IN ('enviando', 'publicado', 'requer_conferencia')
        """), {
            "rede_id": rede_id,
            "conta_destino": conta_destino,
        }).scalar_one()

        if teto_diario <= 0 or int(enviados_hoje) >= teto_diario:
            raise RuntimeError(
                f"Teto diário do LinkedIn atingido ({teto_diario} publicação(ões))."
            )

        if existente:
            publicacao_id = existente["id"]
            self.db.execute(text("""
                UPDATE social_publicacoes
                SET estado = 'enviando', tentativas = tentativas + 1,
                    mensagem_erro = NULL, imagem_url_final = :imagem_url,
                    url_com_utm = :url_com_utm,
                    enviado_em = NOW(), atualizado_em = NOW()
                WHERE id = :id
            """), {
                "id": publicacao_id,
                "imagem_url": imagem_url,
                "url_com_utm": url_com_utm,
            })
        else:
            publicacao_id = self.db.execute(text("""
                INSERT INTO social_publicacoes
                    (artigo_id, rede_id, conta_destino, versao_conteudo,
                     estado, imagem_url_final, url_com_utm, tentativas, enviado_em)
                VALUES
                    (:artigo_id, :rede_id, :conta_destino, 1,
                     'enviando', :imagem_url, :url_com_utm, 1, NOW())
                RETURNING id
            """), {
                "artigo_id": artigo_id,
                "rede_id": rede_id,
                "conta_destino": conta_destino,
                "imagem_url": imagem_url,
                "url_com_utm": url_com_utm,
            }).scalar_one()

        self.db.commit()
        return publicacao_id

    def marcar_publicado(
        self,
        publicacao_id: int,
        post_id: str,
        texto: str,
        post_url: str | None = None,
    ) -> None:
        self.db.execute(text("""
            UPDATE social_publicacoes
            SET estado = 'publicado', post_id_externo = :post_id,
                url_post = :post_url, texto = :texto,
                enviado_em = NOW(), publicado_em = NOW(),
                mensagem_erro = NULL, atualizado_em = NOW()
            WHERE id = :id
        """), {
            "post_id": post_id,
            "post_url": post_url,
            "texto": texto,
            "id": publicacao_id,
        })
        self.db.commit()

    def marcar_erro(self, publicacao_id: int, mensagem: str) -> None:
        self.db.execute(text("""
            UPDATE social_publicacoes
            SET estado = 'erro_temporario', mensagem_erro = :mensagem,
                atualizado_em = NOW()
            WHERE id = :id AND estado = 'enviando'
        """), {"id": publicacao_id, "mensagem": mensagem[:4000]})
        self.db.commit()

    def marcar_requer_conferencia(self, publicacao_id: int, mensagem: str) -> None:
        self.db.execute(text("""
            UPDATE social_publicacoes
            SET estado = 'requer_conferencia', mensagem_erro = :mensagem,
                atualizado_em = NOW()
            WHERE id = :id AND estado = 'enviando'
        """), {"id": publicacao_id, "mensagem": mensagem[:4000]})
        self.db.commit()
