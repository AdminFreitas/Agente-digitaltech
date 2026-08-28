"""
social_service.py — Orquestração de publicação em redes sociais

Responsabilidade única:
- Decidir QUAIS artigos publicar e QUANDO, coordenando
  repository (dados) e publisher (API externa).

Não é responsabilidade deste módulo:
- Falar diretamente com a API do LinkedIn (isso é publisher.py).
- Executar SQL (isso é linkedin_share_repository.py).
"""

from config.database import SessionLocal
from repositories.linkedin_share_repository import LinkedInShareRepository
from social.linkedin.publisher import publicar_post


def publicar_artigos_pendentes(limite: int = 2) -> list[dict]:
    """
    Busca artigos publicados no blog que ainda não foram
    compartilhados no LinkedIn, e publica cada um.

    Parâmetros:
        limite: quantos artigos processar nesta chamada
                (evita estourar limite diário do LinkedIn).

    Retorna:
        Lista de resultados, um dict por artigo processado.
    """

    if SessionLocal is None:
        raise RuntimeError(
            "Configuração de banco ausente. Defina DATABASE_URL "
            "(ou DB_NAME/DB_USER/DB_PASSWORD) no .env."
        )

    db = SessionLocal()

    try:
        repo = LinkedInShareRepository(db)
        pendentes = repo.buscar_pendentes(limite=limite)
        resultados = []

        for artigo in pendentes:
            # Reserva a linha ANTES de chamar a API.
            repo.marcar_pendente(artigo.id)

            try:
                url_artigo = (
                    f"https://digitaltech.digital/artigos/{artigo.slug}"
                )

                resultado = publicar_post(
                    titulo=artigo.titulo,
                    url=url_artigo,
                    resumo=artigo.resumo,
                    imagem_url=artigo.imagem_url,
                )

                repo.marcar_publicado(
                    artigo.id,
                    resultado["post_id"],
                )

                resultados.append({
                    "artigo_id": artigo.id,
                    "ok": True,
                })

            except (RuntimeError, ValueError) as erro:
                repo.marcar_erro(
                    artigo.id,
                    str(erro),
                )

                resultados.append({
                    "artigo_id": artigo.id,
                    "ok": False,
                    "erro": str(erro),
                })

        return resultados

    finally:
        db.close()