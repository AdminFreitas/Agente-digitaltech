"""Geração, validação e persistência permanente de capas editoriais."""
from __future__ import annotations

import io
import time
import textwrap
from typing import Any

import httpx
from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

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


def _carregar_fonte(tamanho: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Carrega uma fonte comum do sistema, com fallback portátil do Pillow."""
    for caminho in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    ):
        try:
            return ImageFont.truetype(caminho, tamanho)
        except OSError:
            continue
    return ImageFont.load_default()


def _gerar_capa_local(titulo: str, tema: str, categoria: str) -> bytes:
    """Cria arte editorial original localmente, sem IA, API externa ou cobrança."""
    largura, altura = COVER_SIZE
    imagem = Image.new("RGB", COVER_SIZE)
    pixels = imagem.load()
    for y in range(altura):
        progresso = y / max(1, altura - 1)
        cor = (
            int(8 + 9 * progresso),
            int(16 + 15 * progresso),
            int(35 + 24 * progresso),
        )
        for x in range(largura):
            pixels[x, y] = cor

    desenho = ImageDraw.Draw(imagem, "RGBA")
    # Grade técnica discreta e formas abstratas, desenhadas localmente.
    for x in range(0, largura, 48):
        desenho.line((x, 0, x, altura), fill=(85, 150, 190, 24), width=1)
    for y in range(0, altura, 48):
        desenho.line((0, y, largura, y), fill=(85, 150, 190, 24), width=1)

    assunto = f"{categoria} {tema} {titulo}".lower()
    if any(p in assunto for p in ("banco", "dados", "sql", "database")):
        simbolo = "DATABASE"
        for nivel in range(3):
            top = 185 + nivel * 70
            desenho.ellipse((790, top, 1080, top + 58), outline=(42, 211, 190, 210), width=5)
            desenho.arc((790, top, 1080, top + 105), 0, 180, fill=(42, 211, 190, 190), width=5)
            desenho.line((790, top + 29, 790, top + 78), fill=(42, 211, 190, 180), width=5)
            desenho.line((1080, top + 29, 1080, top + 78), fill=(42, 211, 190, 180), width=5)
    elif any(p in assunto for p in ("segurança", "ciber", "cyber", "proteção", "vulnerabilidade")):
        simbolo = "SECURITY"
        desenho.polygon([(935, 125), (1080, 185), (1060, 370), (935, 465), (810, 370), (790, 185)], outline=(42, 211, 190, 220), fill=(20, 100, 125, 55))
        desenho.line([(865, 290), (920, 345), (1015, 235)], fill=(105, 235, 200, 240), width=18)
    elif any(p in assunto for p in ("rede", "network", "internet", "tcp", "dns")):
        simbolo = "NETWORK"
        pontos = [(935, 155), (810, 260), (1060, 260), (850, 420), (1020, 420), (935, 315)]
        for i, p in enumerate(pontos):
            for q in pontos[i + 1:]:
                desenho.line((*p, *q), fill=(42, 211, 190, 90), width=4)
        for x, y in pontos:
            desenho.ellipse((x - 18, y - 18, x + 18, y + 18), fill=(42, 211, 190, 220))
    elif any(p in assunto for p in ("cloud", "nuvem", "kubernetes", "docker", "devops")):
        simbolo = "CLOUD"
        desenho.ellipse((805, 230, 970, 390), fill=(28, 150, 175, 85), outline=(42, 211, 190, 220), width=5)
        desenho.ellipse((900, 175, 1065, 390), fill=(28, 150, 175, 85), outline=(42, 211, 190, 220), width=5)
        desenho.rounded_rectangle((780, 300, 1090, 410), radius=55, fill=(28, 150, 175, 85), outline=(42, 211, 190, 220), width=5)
    else:
        simbolo = "TECH"
        desenho.ellipse((800, 145, 1080, 425), outline=(42, 211, 190, 170), width=5)
        desenho.ellipse((850, 195, 1030, 375), outline=(85, 160, 230, 160), width=4)
        desenho.arc((820, 165, 1060, 405), 20, 300, fill=(42, 211, 190, 220), width=8)
        desenho.line((825, 365, 1050, 190), fill=(42, 211, 190, 140), width=4)

    destaque = _carregar_fonte(22)
    titulo_fonte = _carregar_fonte(48)
    categoria_fonte = _carregar_fonte(20)
    desenho.rounded_rectangle((72, 74, 390, 118), radius=18, fill=(42, 211, 190, 32), outline=(42, 211, 190, 125), width=2)
    desenho.text((91, 84), "DIGITALTECH  /  " + simbolo, font=destaque, fill=(112, 232, 215, 255))

    texto = " ".join((titulo or tema or "Tecnologia").split())
    linhas = textwrap.wrap(texto, width=27)[:4]
    y = 190
    for linha in linhas:
        desenho.text((75, y), linha, font=titulo_fonte, fill=(245, 249, 255, 255), stroke_width=1, stroke_fill=(7, 15, 30, 180))
        y += 62

    rotulo = " ".join((categoria or "Tecnologia").upper().split())[:48]
    desenho.rounded_rectangle((75, 500, 380, 548), radius=16, fill=(20, 175, 160, 42), outline=(42, 211, 190, 120), width=2)
    desenho.text((94, 512), rotulo, font=categoria_fonte, fill=(130, 240, 220, 255))
    desenho.text((75, 580), "TECNOLOGIA EM UM MINUTO", font=_carregar_fonte(15), fill=(155, 180, 205, 220))

    output = io.BytesIO()
    imagem.save(output, format="JPEG", quality=90, optimize=True, progressive=True)
    return output.getvalue()


def _validar_adequacao_tematica_local(titulo: str, tema: str, categoria: str) -> dict[str, Any]:
    """Valida localmente os metadados usados para compor a capa."""
    if not any(str(valor or "").strip() for valor in (titulo, tema, categoria)):
        raise ValueError("Não há contexto temático suficiente para gerar a capa.")
    return {
        "relevante": True,
        "justificativa": "Composição gráfica construída a partir do título, tema e categoria.",
        "metodo": "regras_locais_sem_IA",
    }


def _verificar_capa_publicada(
    url: str,
    tentativas: int = 90,
    intervalo: int = 20,
) -> None:
    """Aguarda a publicação da imagem pela Vercel e confirma HTTP 200 + image/*.

    O commit do asset no GitHub e o deploy de produção da Vercel são assíncronos.
    Já houve deploy que levou mais de 20 minutos para ficar READY; a janela
    anterior de 60 segundos encerrava o artigo antes da propagação do asset.
    A janela agora é de até 30 minutos, abaixo do timeout de 45 minutos do job.
    Se a URL não ficar pública nesse prazo, o artigo continua bloqueado.
    """
    ultimo_status = None
    ultimo_erro = None
    total_tentativas = max(1, int(tentativas))
    for tentativa in range(total_tentativas):
        try:
            response = httpx.get(
                url,
                params={"_dt_verify": tentativa},
                timeout=15,
                follow_redirects=True,
                headers={
                    "User-Agent": "DigitalTechBot/1.0",
                    "Cache-Control": "no-cache",
                    "Pragma": "no-cache",
                },
            )
            ultimo_status = response.status_code
            content_type = response.headers.get("Content-Type", "").lower()
            if response.status_code == 200 and content_type.startswith("image/"):
                print(
                    f"[Imagens] Capa pública confirmada após {tentativa + 1} tentativa(s).",
                    flush=True,
                )
                return
            ultimo_erro = (
                f"HTTP {response.status_code}, Content-Type={content_type or 'ausente'}"
            )
        except httpx.HTTPError as erro:
            ultimo_erro = str(erro)

        if tentativa < total_tentativas - 1:
            if tentativa == 0 or (tentativa + 1) % 9 == 0:
                print(
                    f"[Imagens] Aguardando deploy da capa "
                    f"({tentativa + 1}/{total_tentativas}); último resultado: "
                    f"{ultimo_erro or f'HTTP {ultimo_status}'}.",
                    flush=True,
                )
            time.sleep(max(1, int(intervalo)))

    raise RuntimeError(
        f"A capa foi enviada ao GitHub, mas ainda não está acessível no site "
        f"após {total_tentativas * max(1, int(intervalo))} segundos: "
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
    """Cria capa original sem serviços pagos; usa imagem licenciada como alternativa."""
    if not slug or not titulo:
        raise ValueError("Slug e título são obrigatórios para criar a capa.")

    registrar_evento_imagem("capa_geracao_iniciada", slug, "iniciado", {
        "metodo": "Pillow local — sem IA generativa ou API paga"
    })
    erro_geracao_detalhe = "Geração local não executada."

    try:
        bytes_gerados = _gerar_capa_local(titulo, tema, categoria)
        bytes_validos = _normalizar_gerada(bytes_gerados)
        adequacao = _validar_adequacao_tematica_local(titulo, tema, categoria)
        registrar_evento_imagem("capa_gerada_localmente", slug, "sucesso", {
            **adequacao,
            "formato": "JPEG",
            "largura": COVER_SIZE[0],
            "altura": COVER_SIZE[1],
            "bytes": len(bytes_validos),
        })
        url = publicar_imagem_capa(slug, bytes_validos, "jpg")
        _verificar_capa_publicada(url)
        registrar_evento_imagem("capa_armazenada", slug, "sucesso", {
            "url": url,
            "fonte": "DigitalTech — composição gráfica original local",
        })
        return {
            "imagem_url": url,
            "imagem_fonte": "DigitalTech — composição gráfica original gerada localmente com Pillow",
            "imagem_query": f"{categoria}: {tema or titulo}",
            "imagem_alt": f"Capa editorial sobre {titulo}",
            "imagem_autor": "DigitalTech",
            "imagem_link": None,
        }
    except Exception as erro_geracao:
        # Variáveis de exceção são limpas ao sair do bloco except pelo Python.
        # Guardamos o texto em uma variável independente para a auditoria posterior.
        erro_geracao_detalhe = str(erro_geracao)[:1000]
        registrar_evento_imagem("capa_geracao_local_falhou", slug, "fallback", {
            "erro": erro_geracao_detalhe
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
            "erro_geracao_local": erro_geracao_detalhe[:800],
            "erro_fallback": str(erro)[:1000],
        })
        raise RuntimeError(
            f"Não foi possível criar nem localizar uma capa válida para '{slug}'. "
            "O artigo não será salvo nem publicado sem imagem."
        ) from erro


