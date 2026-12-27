"""
Publicador de posts com imagem nativa no LinkedIn.
O módulo não acessa banco de dados nem agenda publicações.
"""
import io
import re
from html.parser import HTMLParser

import markdown
import requests
from PIL import Image

from .config import (
    LINKEDIN_ACCESS_TOKEN,
    LINKEDIN_PERSON_URN,
    LINKEDIN_API_BASE_URL,
    LINKEDIN_API_VERSION,
    validar_configuracao,
)

MAX_COMMENTARY_CHARS = 3000


class ResultadoPublicacaoIndeterminado(RuntimeError):
    """A API pode ter aceitado o post; exige conferência antes de retry."""


def _headers() -> dict:
    if not LINKEDIN_ACCESS_TOKEN:
        raise RuntimeError("LINKEDIN_ACCESS_TOKEN não configurado.")
    return {
        "Authorization": f"Bearer {LINKEDIN_ACCESS_TOKEN}",
        "Content-Type": "application/json",
        "X-Restli-Protocol-Version": "2.0.0",
        "LinkedIn-Version": LINKEDIN_API_VERSION,
    }


def _preparar_imagem(conteudo: bytes, content_type: str) -> tuple[bytes, str]:
    if not conteudo or len(conteudo) > 12 * 1024 * 1024:
        raise ValueError("Imagem vazia ou acima do limite de 12 MB.")
    try:
        with Image.open(io.BytesIO(conteudo)) as imagem:
            imagem.verify()
        with Image.open(io.BytesIO(conteudo)) as imagem:
            formatos = {
                "JPEG": "image/jpeg",
                "PNG": "image/png",
                "GIF": "image/gif",
            }
            mime = formatos.get(imagem.format or "")
            if not mime:
                raise ValueError(
                    f"Formato de imagem não suportado pelo LinkedIn: {imagem.format}."
                )
            if imagem.width < 640 or imagem.height < 360:
                raise ValueError(
                    f"Resolução insuficiente para capa: {imagem.width}x{imagem.height}."
                )
            # Usa o formato detectado no arquivo, não o Content-Type informado pelo servidor.
            return conteudo, mime
    except (OSError, ValueError) as erro:
        raise RuntimeError(
            f"Não foi possível validar a imagem para o LinkedIn: {erro}"
        ) from erro


def _fazer_upload_imagem(url_imagem: str) -> str:
    if not url_imagem or not url_imagem.strip():
        raise ValueError("O artigo não possui imagem de destaque.")
    if not LINKEDIN_PERSON_URN:
        raise RuntimeError("LINKEDIN_PERSON_URN não configurado.")

    try:
        imagem_response = requests.get(url_imagem.strip(), timeout=30)
        imagem_response.raise_for_status()
    except requests.RequestException as erro:
        raise RuntimeError(f"Não foi possível baixar a imagem do artigo: {erro}") from erro

    imagem_bytes, content_type = _preparar_imagem(
        imagem_response.content, imagem_response.headers.get("Content-Type", "")
    )
    endpoint = f"{LINKEDIN_API_BASE_URL}/rest/images?action=initializeUpload"
    response = requests.post(
        endpoint,
        headers=_headers(),
        json={"initializeUploadRequest": {"owner": LINKEDIN_PERSON_URN}},
        timeout=30,
    )
    if response.status_code != 200:
        try:
            detalhe = response.json()
        except ValueError:
            detalhe = response.text
        raise RuntimeError(
            f"Erro ao inicializar upload da imagem no LinkedIn. HTTP {response.status_code}: {detalhe}"
        )

    try:
        dados = response.json()["value"]
        upload_url, image_urn = dados["uploadUrl"], dados["image"]
    except (KeyError, TypeError, ValueError) as erro:
        raise RuntimeError(
            f"Resposta inesperada da Images API do LinkedIn: {response.text}"
        ) from erro

    if not isinstance(image_urn, str) or not image_urn.strip():
        raise RuntimeError(
            "Images API do LinkedIn não retornou um Image URN válido; "
            "a publicação com imagem foi interrompida."
        )

    upload_response = requests.put(
        upload_url, headers={"Content-Type": content_type},
        data=imagem_bytes, timeout=60,
    )
    if upload_response.status_code not in (200, 201):
        try:
            detalhe = upload_response.json()
        except ValueError:
            detalhe = upload_response.text
        raise RuntimeError(
            f"Erro ao enviar imagem para o LinkedIn. HTTP {upload_response.status_code}: {detalhe}"
        )
    return image_urn


class _TextoHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.partes = []

    def handle_data(self, data):
        self.partes.append(data)

    def handle_starttag(self, tag, attrs):
        if tag in {"p", "br", "li", "h1", "h2", "h3", "pre"}:
            self.partes.append("\n")

    def texto(self):
        return "".join(self.partes)


def _markdown_para_texto(conteudo_md: str) -> str:
    if not conteudo_md or not conteudo_md.strip():
        return ""
    html = markdown.markdown(
        conteudo_md, extensions=["fenced_code", "tables", "sane_lists"]
    )
    parser = _TextoHTML()
    parser.feed(html)
    texto = parser.texto()
    texto = re.sub(r"[ \t]+\n", "\n", texto)
    # Uma quebra simples separa blocos sem criar grandes vazios no feed.
    texto = re.sub(r"\n{2,}", "\n", texto)
    return texto.strip()


def montar_payload_post(
    titulo: str,
    url: str,
    resumo: str,
    image_urn: str | None = None,
    image_alt_text: str | None = None,
    conteudo_md: str = "",
) -> dict:
    if image_urn is not None and (not isinstance(image_urn, str) or not image_urn.strip()):
        raise ValueError("Image URN inválido para publicação no LinkedIn.")
    if not titulo or not titulo.strip():
        raise ValueError("O título não pode estar vazio.")
    if not url or not url.strip():
        raise ValueError("A URL do artigo não pode estar vazia.")
    link = f"Leia o artigo completo: {url.strip()}"
    blocos = [titulo.strip()]
    if resumo and resumo.strip():
        blocos.append(resumo.strip())
    editorial = _markdown_para_texto(conteudo_md)
    if editorial:
        blocos.append(editorial)

    # O LinkedIn limita o commentary a 3.000 caracteres. Preserva título,
    # resumo e link; o conteúdo editorial é truncado somente se necessário.
    rodape = "\n" + link
    cabecalho = "\n".join(blocos)
    limite_corpo = MAX_COMMENTARY_CHARS - len(rodape)
    if len(cabecalho) > limite_corpo:
        cabecalho = cabecalho[:limite_corpo - 1].rstrip() + "…"
    commentary = cabecalho + rodape

    payload = {
        "author": LINKEDIN_PERSON_URN,
        "commentary": commentary,
        "visibility": "PUBLIC",
        "distribution": {
            "feedDistribution": "MAIN_FEED",
            "targetEntities": [],
            "thirdPartyDistributionChannels": [],
        },
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }

    # A Posts API aceita publicações orgânicas somente textuais. O campo
    # content é incluído exclusivamente quando existe uma imagem validada.
    if image_urn:
        media = {"id": image_urn.strip()}
        if image_alt_text and image_alt_text.strip():
            media["altText"] = image_alt_text.strip()
        payload["content"] = {"media": media}

    return payload


def publicar_post(
    titulo: str,
    url: str,
    resumo: str = "",
    imagem_url: str | None = None,
    imagem_alt_text: str | None = None,
    conteudo_md: str = "",
    audit_slug: str | None = None,
    audit_article_id: int | None = None,
) -> dict:
    if not LINKEDIN_PERSON_URN:
        raise RuntimeError("LINKEDIN_PERSON_URN não configurado.")
    image_urn = None
    if isinstance(imagem_url, str) and imagem_url.strip():
        try:
            image_urn = _fazer_upload_imagem(imagem_url)
            if not isinstance(image_urn, str) or not image_urn.strip():
                raise RuntimeError("Upload não retornou Image URN válido.")
            if audit_slug:
                from services.image_audit import registrar_evento_imagem
                registrar_evento_imagem(
                    "linkedin_upload_confirmado", audit_slug, "sucesso",
                    {"image_urn": image_urn},
                    artigo_id=audit_article_id,
                )
        except Exception as erro:
            if audit_slug:
                from services.image_audit import registrar_evento_imagem
                registrar_evento_imagem(
                    "linkedin_upload_falhou", audit_slug, "erro",
                    {"erro": str(erro)[:1000]},
                    artigo_id=audit_article_id,
                )
            raise
    payload = montar_payload_post(
        titulo=titulo, url=url, resumo=resumo, image_urn=image_urn,
        image_alt_text=imagem_alt_text, conteudo_md=conteudo_md,
    )
    try:
        response = requests.post(
            f"{LINKEDIN_API_BASE_URL}/rest/posts",
            headers=_headers(), json=payload, timeout=30,
        )
    except requests.RequestException as erro:
        raise ResultadoPublicacaoIndeterminado(
            "Falha de comunicação durante a criação do post. "
            "O resultado pode ser indeterminado; conferir o perfil antes de tentar novamente."
        ) from erro
    if response.status_code >= 500:
        raise ResultadoPublicacaoIndeterminado(
            f"LinkedIn retornou HTTP {response.status_code} ao criar o post; "
            "conferir o perfil antes de tentar novamente."
        )
    if response.status_code not in (200, 201):
        try:
            detalhe = response.json()
        except ValueError:
            detalhe = response.text
        raise RuntimeError(
            f"Erro ao publicar no LinkedIn. HTTP {response.status_code}: {detalhe}"
        )

    post_id = response.headers.get("x-restli-id")
    if not post_id:
        raise ResultadoPublicacaoIndeterminado(
            "O LinkedIn respondeu com sucesso, mas não retornou x-restli-id. "
            "Resultado indeterminado: conferir a conta antes de tentar novamente."
        )
    return {
        "ok": True, "post_id": post_id, "image_urn": image_urn,
        "status_code": response.status_code,
        "texto": payload["commentary"],
        "mensagem": "Publicação criada no LinkedIn com sucesso.",
    }


def testar_configuracao() -> dict:
    resultado = validar_configuracao()
    return {
        "ok": resultado["ok"],
        "access_token": bool(LINKEDIN_ACCESS_TOKEN),
        "person_urn": bool(LINKEDIN_PERSON_URN),
        "api_version": LINKEDIN_API_VERSION,
        "erros": resultado["erros"],
    }
