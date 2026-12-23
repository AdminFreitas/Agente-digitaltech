"""Geração, validação e persistência permanente de capas editoriais."""
from __future__ import annotations

import base64
import io
import json
import os
import time
from typing import Any

import httpx
from PIL import Image, ImageOps, UnidentifiedImageError

from services.github_service import publicar_imagem_capa
from services.image_audit import registrar_evento_imagem
from services.imagem_service import buscar_imagem_capa

MAX_IMAGE_BYTES = 12 * 1024 * 1024
MIN_WIDTH = 640
MIN_HEIGHT = 360
COVER_SIZE = (1200, 630)
SUPPORTED_FORMATS = {"JPEG", "PNG", "GIF"}


def _normalizar_gerada(conteudo: bytes) -> bytes:
    if not conteudo or len(conteudo) > MAX_IMAGE_BYTES:
        raise ValueError("Imagem gerada vazia ou acima do limite de 12 MB.")
    try:
        with Image.open(io.BytesIO(conteudo)) as source:
            source.verify()
        with Image.open(io.BytesIO(conteudo)) as source:
            source.load()
            if source.width < MIN_WIDTH or source.height < MIN_HEIGHT:
                raise ValueError(
                    f"Resolução insuficiente: {source.width}x{source.height}."
                )
            rgb = source.convert("RGB")
            cover = ImageOps.fit(
                rgb, COVER_SIZE, method=Image.Resampling.LANCZOS, centering=(0.5, 0.5)
            )
            output = io.BytesIO()
            cover.save(output, format="JPEG", quality=88, optimize=True, progressive=True)
            result = output.getvalue()
    except (UnidentifiedImageError, OSError) as erro:
        raise ValueError(f"Arquivo de imagem gerada inválido: {erro}") from erro
    if not result or len(result) > MAX_IMAGE_BYTES:
        raise ValueError("Capa normalizada inválida ou acima do limite de 12 MB.")
    return result


def _validar_original_licenciada(conteudo: bytes, content_type: str) -> bytes:
    if not conteudo or len(conteudo) > MAX_IMAGE_BYTES:
        raise ValueError("Imagem licenciada vazia ou acima do limite de 12 MB.")
    tipo = (content_type or "").split(";", 1)[0].strip().lower()
    if not tipo.startswith("image/"):
        raise ValueError(f"Resposta não é uma imagem: Content-Type={tipo or 'ausente'}.")
    try:
        with Image.open(io.BytesIO(conteudo)) as source:
            source.verify()
        with Image.open(io.BytesIO(conteudo)) as source:
            if source.format not in SUPPORTED_FORMATS:
                raise ValueError(
                    f"Formato {source.format or 'desconhecido'} não suportado pelo LinkedIn."
                )
            if source.width < MIN_WIDTH or source.height < MIN_HEIGHT:
                raise ValueError(
                    f"Resolução insuficiente: {source.width}x{source.height}."
                )
    except (UnidentifiedImageError, OSError) as erro:
        raise ValueError(f"Imagem licenciada corrompida ou inválida: {erro}") from erro
    # Preserva os bytes originais: imagens CC BY-ND não podem ser adaptadas.
    return conteudo


def _gerar_com_gemini(titulo: str, tema: str, categoria: str) -> bytes:
    habilitado = os.getenv("GEMINI_IMAGE_ENABLED", "false").strip().lower()
    if habilitado not in {"1", "true", "yes", "on"}:
        raise RuntimeError(
            "Geração de imagem paga desabilitada. Defina GEMINI_IMAGE_ENABLED=true "
            "somente após autorizar o custo da API."
        )
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY não configurada para geração de capas.")
    from google import genai

    modelo = os.getenv("GEMINI_IMAGE_MODEL", "gemini-3.1-flash-image").strip()
    prompt = f"""
Crie uma imagem editorial ORIGINAL para a capa de um artigo do portal brasileiro DigitalTech.
Tema: {tema or titulo}
Título: {titulo}
Categoria: {categoria}
Direção de arte: imagem tecnológica profissional, contemporânea, composição cinematográfica,
visual editorial premium, iluminação realista, contraste equilibrado, profundidade e foco claro.
A imagem deve representar visualmente o assunto técnico específico, sem ser genérica.
Não inclua palavras, letras, números, logotipos, marcas d'água, interfaces com texto legível,
marcas comerciais ou elementos que pareçam capturas de tela. Não reproduza obras ou personagens.
Formato horizontal 16:9, adequada para capa de artigo em portal de tecnologia.
"""
    client = genai.Client(api_key=api_key)
    response = client.interactions.create(
        model=modelo,
        input=prompt,
        response_format={
            "type": "image",
            "mime_type": "image/jpeg",
            "aspect_ratio": "16:9",
            "image_size": "1K",
        },
    )
    imagem = getattr(response, "output_image", None)
    dados = getattr(imagem, "data", None) if imagem else None
    if not dados:
        raise RuntimeError("Gemini não retornou conteúdo de imagem.")
    try:
        return base64.b64decode(dados, validate=True)
    except Exception as erro:
        raise RuntimeError("Gemini retornou dados de imagem em base64 inválidos.") from erro


def _validar_adequacao_tematica(
    conteudo: bytes, titulo: str, tema: str, categoria: str
) -> dict[str, Any]:
    """Usa visão multimodal para reprovar capas visualmente fora do tema."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY ausente para validar a adequação temática.")
    from google import genai
    from google.genai import types

    prompt = f"""
Avalie se a imagem enviada é adequada como capa editorial para este artigo.
Título: {titulo}
Tema: {tema or titulo}
Categoria: {categoria}
Considere: correspondência visual específica com o assunto, ausência de marcas/logotipos,
ausência de texto falso ou ilegível, aparência profissional e ausência de conteúdo enganoso.
Responda somente JSON válido neste formato:
{{"relevante": true ou false, "justificativa": "motivo curto"}}
Se a imagem for apenas um fundo genérico de tecnologia ou não representar o tema, relevante=false.
"""
    modelo = os.getenv("GEMINI_MODEL", "gemini-3.6-flash").strip()
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=modelo,
        contents=[
            types.Part.from_bytes(data=conteudo, mime_type="image/jpeg"),
            prompt,
        ],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0,
        ),
    )
    try:
        resultado = json.loads(response.text or "")
    except (TypeError, json.JSONDecodeError) as erro:
        raise RuntimeError("Validador visual não retornou JSON válido.") from erro
    if resultado.get("relevante") is not True:
        raise ValueError(
            "Capa reprovada na adequação temática: "
            + str(resultado.get("justificativa") or "imagem não corresponde ao tema")
        )
    return resultado


def _verificar_capa_publicada(url: str, tentativas: int = 12, intervalo: int = 5) -> None:
    """Aguarda o deploy do site e confirma que a URL pública serve uma imagem."""
    ultimo_status = None
    ultimo_erro = None
    for tentativa in range(max(1, tentativas)):
        try:
            response = httpx.get(
                url,
                timeout=10,
                follow_redirects=True,
                headers={"User-Agent": "DigitalTechBot/1.0"},
            )
            ultimo_status = response.status_code
            content_type = response.headers.get("Content-Type", "").lower()
            if response.status_code == 200 and content_type.startswith("image/"):
                return
            ultimo_erro = (
                f"HTTP {response.status_code}, Content-Type={content_type or 'ausente'}"
            )
        except httpx.HTTPError as erro:
            ultimo_erro = str(erro)
        if tentativa < tentativas - 1:
            time.sleep(intervalo)
    raise RuntimeError(
        f"A capa foi enviada ao GitHub, mas ainda não está acessível no site: "
        f"{ultimo_erro or f'HTTP {ultimo_status}'}. "
        "A publicação do artigo foi bloqueada."
    )


def _baixar_original(url: str) -> tuple[bytes, str]:
    if not url or not url.startswith(("https://", "http://")):
        raise ValueError("URL da imagem licenciada inválida.")
    with httpx.Client(timeout=30, follow_redirects=True) as client:
        response = client.get(url, headers={"User-Agent": "DigitalTechBot/1.0"})
        response.raise_for_status()
    return response.content, response.headers.get("Content-Type", "")


def criar_capa_artigo(
    slug: str,
    titulo: str,
    tema: str,
    categoria: str,
) -> dict[str, Any]:
    """Gera capa original; se falhar, usa imagem licenciada validada e persistida."""
    if not slug or not titulo:
        raise ValueError("Slug e título são obrigatórios para criar a capa.")
    registrar_evento_imagem("capa_geracao_iniciada", slug, "iniciado", {
        "modelo": os.getenv("GEMINI_IMAGE_MODEL", "gemini-3.1-flash-image")
    })
    erro_geracao = None
    try:
        bytes_gerados = _gerar_com_gemini(titulo, tema, categoria)
        registrar_evento_imagem("capa_gerada_ia", slug, "sucesso", {
            "bytes_recebidos": len(bytes_gerados)
        })
        bytes_validos = _normalizar_gerada(bytes_gerados)
        registrar_evento_imagem("capa_validada", slug, "sucesso", {
            "formato": "JPEG", "largura": COVER_SIZE[0], "altura": COVER_SIZE[1],
            "bytes": len(bytes_validos)
        })
        adequacao = _validar_adequacao_tematica(
            bytes_validos, titulo, tema, categoria
        )
        registrar_evento_imagem("capa_adequacao_verificada", slug, "sucesso", adequacao)
        url = publicar_imagem_capa(slug, bytes_validos, "jpg")
        _verificar_capa_publicada(url)
        registrar_evento_imagem("capa_armazenada", slug, "sucesso", {
            "url": url, "fonte": "Gemini — arte original DigitalTech"
        })
        return {
            "imagem_url": url,
            "imagem_fonte": "Gemini — imagem original gerada por IA para a DigitalTech",
            "imagem_query": f"{categoria}: {tema or titulo}",
            "imagem_alt": f"Ilustração editorial original sobre {titulo}",
            "imagem_autor": "DigitalTech — arte original gerada por IA",
            "imagem_link": None,
        }
    except Exception as erro:
        erro_geracao = erro
        registrar_evento_imagem("capa_geracao_falhou", slug, "fallback", {
            "erro": str(erro)[:1000]
        })

    registrar_evento_imagem("capa_busca_licenciada_iniciada", slug, "iniciado", {})
    try:
        licenciada = buscar_imagem_capa(
            titulo=titulo, tema=tema, categoria=categoria
        )
        if not licenciada or not licenciada.get("imagem_url"):
            raise RuntimeError("Nenhuma imagem licenciada específica foi encontrada.")
        conteudo, content_type = _baixar_original(licenciada["imagem_url"])
        original = _validar_original_licenciada(conteudo, content_type)
        registrar_evento_imagem("capa_licenciada_validada", slug, "sucesso", {
            "fonte": licenciada.get("imagem_fonte"),
            "bytes": len(original),
        })
        formato = Image.open(io.BytesIO(original)).format
        extensao = {"JPEG": "jpg", "PNG": "png", "GIF": "gif"}[formato]
        url = publicar_imagem_capa(slug, original, extensao)
        _verificar_capa_publicada(url)
        resultado = dict(licenciada)
        resultado["imagem_url"] = url
        registrar_evento_imagem("capa_armazenada", slug, "sucesso", {
            "url": url, "fonte": licenciada.get("imagem_fonte")
        })
        return resultado
    except Exception as erro:
        registrar_evento_imagem("capa_pipeline_falhou", slug, "erro", {
            "erro_geracao": str(erro_geracao)[:800] if erro_geracao else None,
            "erro_fallback": str(erro)[:1000],
        })
        raise RuntimeError(
            f"Não foi possível gerar nem localizar uma capa válida para '{slug}'. "
            "O artigo não será salvo nem publicado sem imagem."
        ) from erro
