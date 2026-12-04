"""
social_service.py — Orquestração de publicação em redes sociais

Responsabilidade única:
- Decidir QUAIS artigos publicar e QUANDO em cada rede, coordenando
  repository (dados) e publisher (API externa) de cada uma.

Não é responsabilidade deste módulo:
- Falar diretamente com a API de nenhuma rede (isso é publisher.py de
  cada rede).
- Executar SQL (isso é cada *_share_repository.py).

Cada rede é isolada: se uma falhar (token vencido, imagem inválida
etc.), isso NÃO impede a tentativa de publicar nas outras.
`publicar_todas_redes_pendentes()` reúne o resultado de cada uma
separadamente.
"""

from config.database import SessionLocal
from repositories.linkedin_share_repository import LinkedInShareRepository
from repositories.instagram_share_repository import InstagramShareRepository
from repositories.facebook_share_repository import FacebookShareRepository
from social.linkedin.publisher import publicar_post as publicar_linkedin
from social.instagram.publisher import publicar_post as publicar_instagram
from social.facebook.publisher import publicar_post as publicar_facebook


def _publicar_pendentes_generico(
    repository_cls,
    publicar_post_fn,
    nome_rede: str,
    limite: int,
) -> list[dict]:
    """
    Lógica compartilhada por todas as redes: busca artigos pendentes,
    reserva a linha, tenta publicar, registra sucesso ou erro.

    `repository_cls` precisa expor: buscar_pendentes, marcar_pendente,
    marcar_publicado, marcar_erro -- exatamente a interface que
    LinkedInShareRepository, InstagramShareRepository e
    FacebookShareRepository já seguem.
    """

    if SessionLocal is None:
        raise RuntimeError(
            "Configuração de banco ausente. Defina DATABASE_URL "
            "(ou DB_NAME/DB_USER/DB_PASSWORD) no .env."
        )

    db = SessionLocal()

    try:
        repo = repository_cls(db)
        pendentes = repo.buscar_pendentes(limite=limite)
        resultados = []

        for artigo in pendentes:
            # Reserva a linha ANTES de chamar a API.
            repo.marcar_pendente(artigo.id)

            try:
                url_artigo = (
                    f"https://digitaltech.digital/artigos/{artigo.slug}"
                )

                resultado = publicar_post_fn(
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
                    "rede": nome_rede,
                    "artigo_id": artigo.id,
                    "ok": True,
                })

            except (RuntimeError, ValueError) as erro:
                repo.marcar_erro(
                    artigo.id,
                    str(erro),
                )

                resultados.append({
                    "rede": nome_rede,
                    "artigo_id": artigo.id,
                    "ok": False,
                    "erro": str(erro),
                })

        return resultados

    finally:
        db.close()


def publicar_artigos_pendentes(limite: int = 2) -> list[dict]:
    """Publica artigos pendentes no LinkedIn. Mantido por compatibilidade
    com quem já chama esta função pelo nome antigo."""

    return _publicar_pendentes_generico(
        LinkedInShareRepository, publicar_linkedin, "linkedin", limite
    )


def publicar_instagram_pendentes(limite: int = 2) -> list[dict]:
    """Publica artigos pendentes no Instagram."""

    return _publicar_pendentes_generico(
        InstagramShareRepository, publicar_instagram, "instagram", limite
    )


def publicar_facebook_pendentes(limite: int = 2) -> list[dict]:
    """Publica artigos pendentes na Página do Facebook."""

    return _publicar_pendentes_generico(
        FacebookShareRepository, publicar_facebook, "facebook", limite
    )


def publicar_todas_redes_pendentes() -> dict[str, list[dict]]:
    """
    Chama a publicação pendente de cada rede já conectada, isolando
    falhas: se uma rede inteira quebrar (ex.: credencial ausente), as
    outras ainda são tentadas.

    À medida que novas redes forem entrando (TikTok, e-mail,
    WhatsApp...), basta adicionar uma linha aqui -- não precisa mexer
    em quem chama esta função (publicar_redes_sociais.py).
    """

    redes = {
        "linkedin": lambda: publicar_artigos_pendentes(),
        "instagram": lambda: publicar_instagram_pendentes(),
        "facebook": lambda: publicar_facebook_pendentes(),
    }

    resultado_geral: dict[str, list[dict]] = {}

    for nome_rede, funcao in redes.items():
        try:
            resultado_geral[nome_rede] = funcao()
        except Exception as erro:
            resultado_geral[nome_rede] = [{
                "rede": nome_rede,
                "ok": False,
                "erro": f"Falha ao processar a rede inteira: {erro}",
            }]

    return resultado_geral
