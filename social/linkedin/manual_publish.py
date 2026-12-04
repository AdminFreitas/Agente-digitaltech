"""
Publicação de um único artigo já publicado no LinkedIn.
A cópia social e o link rastreável são montados a partir do artigo do Neon.
"""
import re
from urllib.parse import urlencode, quote

from config.database import SessionLocal
from repositories.social_publication_repository import SocialPublicationRepository
from social.linkedin.config import LINKEDIN_PERSON_URN
from social.linkedin.publisher import publicar_post, ResultadoPublicacaoIndeterminado


SLUG_ARTIGO_INICIAL = (
    "automatizando-a-remocao-de-recursos-orfaos-na-aws-com-lambda-eventbridge-e-tags"
)


def _titulo_publicacao(artigo: dict) -> str:
    """Prefere o H1 editorial quando o título armazenado foi truncado."""
    for linha in (artigo.get("conteudo_md") or "").splitlines():
        if linha.startswith("# "):
            return linha[2:].strip()
    return artigo["titulo"].strip().rstrip(".")


def _limpar_markdown(texto: str) -> str:
    texto = re.sub(r"^#{1,6}\s*", "", texto, flags=re.MULTILINE)
    texto = re.sub(r"^\s*[-*+]\s+", "", texto, flags=re.MULTILINE)
    texto = re.sub(r"\*\*(.*?)\*\*", r"\1", texto)
    texto = re.sub(r"\*(.*?)\*", r"\1", texto)
    texto = texto.replace(chr(96), "")
    texto = re.sub(r"\[(.*?)\]\((.*?)\)", r"\1", texto)
    texto = re.sub(r"\n{3,}", "\n\n", texto)
    return texto.strip()


def _extrair_intro(conteudo_md: str, limite: int = 360) -> str:
    """Extrai apenas o início editorial útil; nunca despeja o artigo inteiro."""
    blocos = re.split(r"\n\s*\n", conteudo_md or "")
    for bloco in blocos:
        # Ignora títulos e tabelas para não repetir o título do post
        # nem publicar estrutura Markdown como se fosse texto editorial.
        if (bloco or "").lstrip().startswith("#"):
            continue
        limpo = _limpar_markdown(bloco)
        if not limpo or limpo.startswith("|"):
            continue
        if len(limpo) < 45:
            continue
        return limpo[:limite].rsplit(" ", 1)[0].rstrip(" ,;:") + ("…" if len(limpo) > limite else "")
    return ""


def _texto_social(artigo: dict) -> str:
    """Copy curta e contextual, sem nova chamada a LLM nem consumo de quota Gemini."""
    if artigo["slug"] == SLUG_ARTIGO_INICIAL:
        return (
            "Recursos esquecidos na AWS podem continuar gerando custos mesmo quando "
            "já não entregam valor.\n\n"
            "O guia mostra como combinar tags Owner e TTL com AWS Lambda e EventBridge "
            "para localizar recursos candidatos à remoção e aplicar critérios de ciclo "
            "de vida antes de qualquer exclusão.\n\n"
            "A ideia é reduzir desperdício sem remover recursos que ainda tenham "
            "dependências importantes.\n\n"
            "Como sua equipe controla recursos sem uso na nuvem?\n\n"
            "Acesse o DigitalTech para conhecer outros guias práticos e siga o perfil "
            "para acompanhar as próximas publicações.\n\n"
            "#AWS #FinOps #CloudComputing"
        )

    intro = _extrair_intro(artigo.get("conteudo_md") or "")
    partes = []
    if intro:
        partes.append(intro)
    partes.append(
        "No DigitalTech você encontra outros conteúdos práticos sobre tecnologia. "
        "Acesse o site e siga o perfil para acompanhar os próximos artigos."
    )
    partes.append("#Tecnologia #Desenvolvimento")
    return "\n\n".join(partes)


def publicar_artigo_no_linkedin(artigo_id: int) -> dict:
    if not isinstance(artigo_id, int) or artigo_id <= 0:
        raise ValueError("Informe um artigo_id inteiro e positivo.")
    if not LINKEDIN_PERSON_URN:
        raise RuntimeError("LINKEDIN_PERSON_URN não configurado.")
    if SessionLocal is None:
        raise RuntimeError("DATABASE_URL não configurado.")

    db = SessionLocal()
    repo = SocialPublicationRepository(db)
    publicacao_id = None
    try:
        artigo = repo.buscar_artigo(artigo_id)
        if not artigo:
            raise ValueError(
                f"Artigo {artigo_id} não encontrado ou ainda não está publicado."
            )
        if not artigo["slug"] or not artigo["imagem_url"]:
            raise ValueError("O artigo precisa ter slug e imagem de destaque.")

        url_base = f"https://digitaltech.digital/artigos/{artigo['slug']}"
        parametros = urlencode({
            "utm_source": "linkedin",
            "utm_medium": "organic_social",
            "utm_campaign": f"artigo_{artigo_id}",
            "utm_content": "post_imagem",
        })
        url_artigo = f"{url_base}?{parametros}"

        publicacao_id = repo.reservar_linkedin(
            artigo_id=artigo_id,
            conta_destino=LINKEDIN_PERSON_URN,
            imagem_url=artigo["imagem_url"],
            url_com_utm=url_artigo,
        )

        titulo = _titulo_publicacao(artigo)
        resultado = publicar_post(
            titulo=titulo,
            url=url_artigo,
            resumo=artigo["resumo"] or "",
            conteudo_md=_texto_social(artigo),
            imagem_url=artigo["imagem_url"],
            imagem_alt_text=artigo["imagem_alt"] or titulo,
        )
        post_url = (
            "https://www.linkedin.com/feed/update/"
            + quote(resultado["post_id"], safe=":")
        )
        repo.marcar_publicado(
            publicacao_id, resultado["post_id"], resultado["texto"], post_url
        )
        return {
            "ok": True,
            "artigo_id": artigo_id,
            "titulo": titulo,
            "publicacao_id": publicacao_id,
            "post_id": resultado["post_id"],
            "post_url": post_url,
            "image_urn": resultado["image_urn"],
            "artigo_url": url_artigo,
        }
    except ResultadoPublicacaoIndeterminado as erro:
        if publicacao_id is not None:
            repo.marcar_requer_conferencia(publicacao_id, str(erro))
        raise
    except Exception as erro:
        if publicacao_id is not None:
            repo.marcar_erro(publicacao_id, str(erro))
        raise
    finally:
        db.close()
