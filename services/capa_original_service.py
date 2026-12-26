"""Geração, validação e persistência permanente de capas editoriais."""
from __future__ import annotations

import io
import time
import textwrap
from typing import Any
from urllib.parse import urljoin

import httpx
from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

from services.github_service import publicar_imagem_capa, url_imagem_capa_github
from services import clip_visual_validation
from services.image_audit import registrar_evento_imagem
from services.imagem_service import buscar_imagem_capa

MAX_IMAGE_BYTES = 12 * 1024 * 1024
# O banco de imagens já filtra candidatos com pelo menos 320 px em cada
# dimensão. Não exigir 640x360 evita reprovar fotos legítimas em orientação
# retrato ou miniaturas grandes; a capa é servida no tamanho original.
MIN_WIDTH = 320
MIN_HEIGHT = 320
MIN_PIXELS = 320 * 320
COVER_SIZE = (1200, 630)
SUPPORTED_FORMATS = {"JPEG", "PNG", "GIF", "WEBP"}


def _normalizar_gerada(conteudo: bytes) -> bytes:
    if not conteudo or len(conteudo) > MAX_IMAGE_BYTES:
        raise ValueError("Imagem gerada vazia ou acima do limite de 12 MB.")
    try:
        with Image.open(io.BytesIO(conteudo), formats=list(SUPPORTED_FORMATS)) as source:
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


def _validar_original_licenciada(conteudo: bytes, content_type: str = "") -> bytes:
    """Valida os bytes reais; Content-Type incorreto/ausente não reprova sozinho.

    O MIME informado pelo servidor é registrado, mas a decisão de formato é
    tomada pelo decodificador Pillow. Assim, CDN com application/octet-stream
    não faz uma imagem íntegra ser confundida com arquivo inválido.
    """
    if not conteudo or len(conteudo) > MAX_IMAGE_BYTES:
        raise ValueError("Imagem licenciada vazia ou acima do limite de 12 MB.")
    tipo = (content_type or "").split(";", 1)[0].strip().lower()
    try:
        with Image.open(io.BytesIO(conteudo)) as source:
            source.verify()
        with Image.open(io.BytesIO(conteudo)) as source:
            formato = str(source.format or "").upper()
            if formato not in SUPPORTED_FORMATS:
                raise ValueError(
                    f"Formato real {formato or 'desconhecido'} não suportado para a capa."
                )
            largura, altura = source.size
            if (
                largura < MIN_WIDTH
                or altura < MIN_HEIGHT
                or largura * altura < MIN_PIXELS
            ):
                raise ValueError(
                    f"Resolução insuficiente: {largura}x{altura}; "
                    f"mínimo {MIN_WIDTH}x{MIN_HEIGHT} e {MIN_PIXELS} pixels."
                )
            # verify() checa a estrutura; load() força a decodificação dos pixels.
            source.load()
    except (UnidentifiedImageError, OSError) as erro:
        raise ValueError(
            f"Bytes não formam uma imagem íntegra (Content-Type={tipo or 'ausente'}): {erro}"
        ) from erro
    # Mantém os bytes originais para respeitar as condições da licença.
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


def _classificar_contexto_visual(titulo: str, tema: str, categoria: str) -> str:
    """Dá prioridade ao assunto explícito do título; usa o corpo só como fallback."""
    principal = _classificar_assunto_visual(titulo)
    if principal != "TECH":
        return principal
    return _classificar_assunto_visual(f"{categoria} {tema}")


def _classificar_assunto_visual(assunto: str) -> str:
    """Classifica o tema editorial para produzir uma ilustração específica, não genérica."""
    texto = str(assunto or "").lower()
    regras = (
        ("RESEARCH", ("torrentfreak", "z-library", "citação", "citacao", "bibliografia", "referência inexistente")),
        ("OBSERVABILITY", ("grafana", "alloy", "loki", "observabilidade", "monitoramento de logs")),
        ("CACHE", ("cache http", "cache do navegador", "cache-control", "etag")),
        ("CODEHOST", ("cursor", "github", "hospedagem de código", "repositório", "repositorio")),
        ("MATH", ("palomar", "lean", "matemática", "matematica", "prova formal", "formalização")),
        ("RETRO", ("commodore", "c64", "agi-64", "sierra", "jogos clássicos", "retro")),
        ("EMAIL", ("gmail", "email", "e-mail", "correio eletrônico")),
        ("MEMORY", ("micron", "sk hynix", "memória ram", "memoria ram", "dram", "hbm", "semicondutor")),
        ("HEALTH", ("neko health", "escaneamento corporal", "body scan", "biometria")),
        ("GOVERNANCE", ("doj", "antitruste", "andreessen", "conselhos", "governança", "governanca")),
        ("AI", ("modelo de linguagem", "modelos de linguagem", "llm", "inteligência artificial", "inteligencia artificial", "generativa", "gpt")),
        ("PYTHON", ("python", "asyncio", "taskgroup", "programação assíncrona", "back-end python")),
        ("CAREER", ("júnior", "junior", "carreira", "desenvolvedor", "habilidades profissionais")),
        ("DATABASE", ("banco", "dados", "sql", "database", "postgresql")),
        ("SECURITY", ("segurança", "ciber", "cyber", "proteção", "vulnerabilidade", "senha", "owasp", "front-end", "xss", "injeção")),
        ("NETWORK", ("rede", "network", "internet", "tcp", "dns")),
        ("CLOUD", ("cloud", "nuvem", "kubernetes", "docker", "devops", "edge")),
    )
    for simbolo, termos in regras:
        if any(termo in texto for termo in termos):
            return simbolo
    return "TECH"


def _gerar_capa_local(titulo: str, tema: str, categoria: str) -> bytes:
    """Cria arte editorial original e temática localmente, sem API externa ou cobrança."""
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
    for x in range(0, largura, 48):
        desenho.line((x, 0, x, altura), fill=(85, 150, 190, 24), width=1)
    for y in range(0, altura, 48):
        desenho.line((0, y, largura, y), fill=(85, 150, 190, 24), width=1)

    simbolo = _classificar_contexto_visual(titulo, tema, categoria)

    if simbolo == "AI":
        pontos = [(820, 190), (940, 145), (1060, 205), (850, 330), (1010, 365), (930, 485)]
        for i, (x1, y1) in enumerate(pontos):
            for x2, y2 in pontos[i + 1:]:
                desenho.line((x1, y1, x2, y2), fill=(42, 211, 190, 95), width=4)
        for x, y in pontos:
            desenho.ellipse((x-22, y-22, x+22, y+22), fill=(42, 211, 190, 220), outline=(170, 255, 235, 220), width=3)
        desenho.ellipse((895, 260, 985, 350), outline=(95, 170, 255, 210), width=5)
    elif simbolo == "PYTHON":
        desenho.rounded_rectangle((790, 165, 1100, 445), radius=28, outline=(42, 211, 190, 220), width=6, fill=(15, 60, 85, 70))
        desenho.text((835, 220), "{ }", font=_carregar_fonte(105), fill=(110, 235, 215, 245))
        desenho.line((835, 375, 1035, 375), fill=(95, 170, 255, 210), width=7)
        desenho.line((835, 410, 980, 410), fill=(95, 170, 255, 160), width=7)
    elif simbolo == "CAREER":
        desenho.line((825, 440, 825, 190), fill=(42, 211, 190, 230), width=8)
        desenho.line((825, 440, 1085, 440), fill=(42, 211, 190, 230), width=8)
        for y in (390, 330, 270, 210):
            desenho.line((825, y, 1020, y), fill=(95, 170, 255, 190), width=7)
        desenho.line((1010, 250, 1080, 180), fill=(42, 211, 190, 240), width=9)
        desenho.polygon([(1080, 180), (1045, 190), (1070, 215)], fill=(42, 211, 190, 240))
    elif simbolo == "RETRO":
        desenho.rounded_rectangle((770, 160, 1110, 435), radius=35, outline=(42, 211, 190, 230), width=8, fill=(10, 28, 52, 255))
        desenho.rounded_rectangle((805, 190, 1075, 385), radius=12, outline=(95, 170, 255, 210), width=5)
        for x, y in ((850, 235), (900, 270), (950, 235), (1000, 300), (875, 335), (1020, 235)):
            desenho.rectangle((x, y, x+18, y+18), fill=(42, 211, 190, 220))
        desenho.line((940, 435, 940, 475), fill=(42, 211, 190, 220), width=8)
        desenho.line((860, 475, 1020, 475), fill=(42, 211, 190, 220), width=8)
    elif simbolo == "EMAIL":
        desenho.rounded_rectangle((780, 205, 1100, 420), radius=25, outline=(42, 211, 190, 230), width=7, fill=(18, 75, 100, 65))
        desenho.line((790, 220, 940, 335, 1090, 220), fill=(105, 230, 210, 240), width=9)
        desenho.line((790, 405, 900, 315), fill=(95, 170, 255, 180), width=6)
        desenho.line((1090, 405, 980, 315), fill=(95, 170, 255, 180), width=6)
    elif simbolo == "MEMORY":
        desenho.rounded_rectangle((855, 205, 1040, 390), radius=22, outline=(42, 211, 190, 230), width=8, fill=(18, 75, 100, 100))
        desenho.text((895, 255), "RAM", font=_carregar_fonte(45), fill=(130, 240, 220, 255))
        for x in range(870, 1030, 35):
            desenho.line((x, 175, x, 205), fill=(95, 170, 255, 220), width=7)
            desenho.line((x, 390, x, 420), fill=(95, 170, 255, 220), width=7)
        for y in range(220, 380, 35):
            desenho.line((825, y, 855, y), fill=(95, 170, 255, 220), width=7)
            desenho.line((1040, y, 1070, y), fill=(95, 170, 255, 220), width=7)
    elif simbolo == "HEALTH":
        desenho.ellipse((805, 150, 1085, 430), outline=(42, 211, 190, 130), width=6)
        desenho.ellipse((850, 195, 1040, 385), outline=(95, 170, 255, 210), width=5)
        desenho.rounded_rectangle((915, 235, 975, 350), radius=28, outline=(130, 240, 220, 240), width=5)
        desenho.ellipse((920, 195, 970, 245), outline=(130, 240, 220, 240), width=5)
        desenho.line((945, 265, 945, 330), fill=(42, 211, 190, 230), width=7)
    elif simbolo == "GOVERNANCE":
        desenho.line((945, 170, 945, 435), fill=(42, 211, 190, 220), width=8)
        desenho.line((830, 240, 1060, 240), fill=(42, 211, 190, 220), width=8)
        desenho.line((945, 435, 865, 465), fill=(95, 170, 255, 200), width=8)
        desenho.line((945, 435, 1025, 465), fill=(95, 170, 255, 200), width=8)
        for x in (850, 1040):
            desenho.line((x, 240, x-35, 350), fill=(95, 170, 255, 210), width=5)
            desenho.line((x, 240, x+35, 350), fill=(95, 170, 255, 210), width=5)
            desenho.arc((x-55, 320, x+55, 385), 0, 180, fill=(130, 240, 220, 230), width=6)
    elif simbolo == "CODEHOST":
        pontos = [(820, 210), (1055, 210), (940, 335), (820, 455), (1055, 455)]
        for a, b in ((0, 2), (1, 2), (2, 3), (2, 4)):
            desenho.line((*pontos[a], *pontos[b]), fill=(42, 211, 190, 210), width=8)
        for x, y in pontos:
            desenho.ellipse((x-24, y-24, x+24, y+24), fill=(95, 170, 255, 235), outline=(170, 255, 235, 230), width=4)
    elif simbolo == "MATH":
        desenho.rounded_rectangle((790, 155, 1090, 450), radius=20, outline=(42, 211, 190, 180), width=5, fill=(18, 75, 100, 50))
        desenho.text((835, 205), "∑  ∀  ∃", font=_carregar_fonte(42), fill=(130, 240, 220, 255))
        desenho.text((840, 295), "x² + y²", font=_carregar_fonte(38), fill=(95, 170, 255, 235))
        desenho.line((835, 370, 1045, 370), fill=(42, 211, 190, 210), width=5)
        desenho.ellipse((1015, 390, 1065, 440), outline=(130, 240, 220, 230), width=5)
    elif simbolo == "RESEARCH":
        desenho.rounded_rectangle((805, 155, 1030, 455), radius=15, outline=(42, 211, 190, 210), width=6, fill=(18, 75, 100, 70))
        for y in (225, 275, 325, 375):
            desenho.line((845, y, 980, y), fill=(95, 170, 255, 180), width=7)
        desenho.line((845, 275, 930, 275), fill=(255, 150, 120, 230), width=8)
        desenho.ellipse((970, 330, 1100, 460), outline=(130, 240, 220, 245), width=9)
        desenho.line((1070, 430, 1120, 480), fill=(130, 240, 220, 245), width=12)
    elif simbolo == "CACHE":
        for nivel in range(3):
            x1, y1 = 805 + nivel * 24, 205 + nivel * 72
            desenho.rounded_rectangle((x1, y1, x1 + 250, y1 + 52), radius=12, outline=(42, 211, 190, 220), width=5, fill=(18, 75, 100, 70))
            desenho.line((x1 + 24, y1 + 26, x1 + 210, y1 + 26), fill=(95, 170, 255, 190), width=5)
        desenho.arc((1000, 355, 1110, 465), 0, 300, fill=(130, 240, 220, 235), width=8)
        desenho.line((1055, 410, 1055, 375), fill=(130, 240, 220, 235), width=7)
        desenho.line((1055, 410, 1085, 430), fill=(130, 240, 220, 235), width=7)
    elif simbolo == "OBSERVABILITY":
        desenho.line((790, 440, 1100, 440), fill=(42, 211, 190, 200), width=5)
        for x, altura in ((825, 105), (885, 175), (945, 125), (1005, 220), (1065, 155)):
            desenho.rounded_rectangle((x, 440 - altura, x + 28, 440), radius=7, fill=(42, 211, 190, 180), outline=(130, 240, 220, 230), width=3)
        desenho.line((810, 285, 875, 245, 930, 270, 990, 205, 1065, 225), fill=(95, 170, 255, 230), width=7)
        for x, y in ((810, 285), (875, 245), (930, 270), (990, 205), (1065, 225)):
            desenho.ellipse((x - 8, y - 8, x + 8, y + 8), fill=(170, 255, 235, 255))
    elif simbolo == "DATABASE":
        for nivel in range(3):
            top = 185 + nivel * 70
            desenho.ellipse((790, top, 1080, top + 58), outline=(42, 211, 190, 210), width=5)
            desenho.arc((790, top, 1080, top + 105), 0, 180, fill=(42, 211, 190, 190), width=5)
            desenho.line((790, top + 29, 790, top + 78), fill=(42, 211, 190, 180), width=5)
            desenho.line((1080, top + 29, 1080, top + 78), fill=(42, 211, 190, 180), width=5)
    elif simbolo == "SECURITY":
        desenho.polygon([(935, 125), (1080, 185), (1060, 370), (935, 465), (810, 370), (790, 185)], outline=(42, 211, 190, 220), fill=(20, 100, 125, 55))
        desenho.line([(865, 290), (920, 345), (1015, 235)], fill=(105, 235, 200, 240), width=18)
    elif simbolo == "NETWORK":
        pontos = [(935, 155), (810, 260), (1060, 260), (850, 420), (1020, 420), (935, 315)]
        for i, ponto in enumerate(pontos):
            for outro in pontos[i + 1:]:
                desenho.line((*ponto, *outro), fill=(42, 211, 190, 90), width=4)
        for x, y in pontos:
            desenho.ellipse((x - 18, y - 18, x + 18, y + 18), fill=(42, 211, 190, 220))
    elif simbolo == "CLOUD":
        desenho.ellipse((805, 230, 970, 390), fill=(28, 150, 175, 85), outline=(42, 211, 190, 220), width=5)
        desenho.ellipse((900, 175, 1065, 390), fill=(28, 150, 175, 85), outline=(42, 211, 190, 220), width=5)
        desenho.rounded_rectangle((780, 300, 1090, 410), radius=55, fill=(28, 150, 175, 85), outline=(42, 211, 190, 220), width=5)
    else:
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
    fallback_url: str | None = None,
    tentativas: int = 2,
    intervalo: int = 3,
) -> str:
    """Confirma a capa no domínio do site ou, se o deploy não a serviu, no GitHub Raw.

    O commit do asset no repositório do site nem sempre dispara imediatamente um
    deploy da Vercel. O fallback GitHub Raw serve o mesmo arquivo já versionado,
    sem liberar publicação com URL não verificada.
    """
    candidatos = [(url, max(1, int(tentativas)), max(1, int(intervalo)), "Vercel")]
    if fallback_url and fallback_url != url:
        candidatos.append((fallback_url, 3, 2, "GitHub Raw"))

    diagnosticos = []
    for candidato, total_tentativas, pausa, provedor in candidatos:
        ultimo_erro = "sem resposta HTTP"
        for tentativa in range(total_tentativas):
            try:
                response = httpx.get(
                    candidato,
                    params={"_dt_verify": tentativa},
                    timeout=15,
                    follow_redirects=True,
                    headers={
                        "User-Agent": "DigitalTechBot/1.0",
                        "Cache-Control": "no-cache",
                        "Pragma": "no-cache",
                    },
                )
                content_type = response.headers.get("Content-Type", "").lower()
                if (
                    response.status_code == 200
                    and content_type.startswith("image/")
                    and bool(response.content)
                ):
                    print(
                        f"[Imagens] Capa pública confirmada via {provedor} "
                        f"após {tentativa + 1} tentativa(s).",
                        flush=True,
                    )
                    return candidato
                ultimo_erro = (
                    f"HTTP {response.status_code}, "
                    f"Content-Type={content_type or 'ausente'}"
                )
            except httpx.HTTPError as erro:
                ultimo_erro = str(erro)

            if tentativa < total_tentativas - 1:
                time.sleep(pausa)
        diagnosticos.append(f"{provedor}: {ultimo_erro}")

    raise RuntimeError(
        "A capa foi enviada ao GitHub, mas nenhuma URL pública foi validada. "
        + " | ".join(diagnosticos)
        + " A publicação do artigo foi bloqueada."
    )


def _baixar_original(url: str) -> tuple[bytes, str]:
    if not url or not url.startswith("https://"):
        raise ValueError("URL da imagem licenciada precisa ser HTTPS.")
    from services.source_extractor import _validar_url_publica

    cabecalhos = {
        "User-Agent": "DigitalTechBot/1.0",
        "Accept": "image/avif,image/webp,image/*,*/*;q=0.8",
    }
    atual = url
    with httpx.Client(timeout=30, follow_redirects=False) as client:
        for _ in range(5):
            # Revalida cada destino para impedir redirecionamento para IP privado.
            _validar_url_publica(atual)
            with client.stream("GET", atual, headers=cabecalhos) as response:
                if response.status_code in {301, 302, 303, 307, 308}:
                    destino = response.headers.get("Location")
                    if not destino:
                        raise ValueError("Redirecionamento da imagem sem Location.")
                    atual = urljoin(atual, destino)
                    continue
                response.raise_for_status()
                tamanho_declarado = response.headers.get("Content-Length")
                try:
                    tamanho_declarado_int = int(tamanho_declarado or 0)
                except (TypeError, ValueError):
                    tamanho_declarado_int = 0
                if tamanho_declarado_int > MAX_IMAGE_BYTES:
                    raise ValueError("Imagem licenciada excede 12 MB.")
                partes: list[bytes] = []
                total = 0
                for parte in response.iter_bytes():
                    if not parte:
                        continue
                    total += len(parte)
                    if total > MAX_IMAGE_BYTES:
                        raise ValueError("Imagem licenciada excede 12 MB durante o download.")
                    partes.append(parte)
                content_type = response.headers.get("Content-Type", "")
                return b"".join(partes), content_type
    raise ValueError("Imagem excedeu o limite de redirecionamentos permitidos.")



def _classificar_falha_candidato(erro: Exception) -> str:
    """Separa indisponibilidade HTTP de arquivo de imagem tecnicamente inválido."""
    if isinstance(erro, httpx.TimeoutException):
        return "falha_temporaria_acesso"
    if isinstance(erro, httpx.NetworkError):
        return "falha_temporaria_acesso"
    if isinstance(erro, httpx.HTTPStatusError):
        status = erro.response.status_code
        if status in {408, 425, 429, 500, 502, 503, 504}:
            return "falha_temporaria_acesso"
        if status in {401, 403, 404, 410}:
            return "acesso_negado_ou_recurso_ausente"
        return "falha_http"
    mensagem = str(erro).casefold()
    if any(sinal in mensagem for sinal in (
        "bytes não formam", "formato real", "resolução insuficiente",
        "imagem licenciada vazia", "acima do limite de 12 mb",
        "arquivo de imagem",
    )):
        return "imagem_invalida_ou_nao_aceita"
    if isinstance(erro, (ValueError, OSError)):
        return "falha_de_validacao_tecnica"
    return "erro_no_candidato"



def criar_capa_artigo(
    slug: str,
    titulo: str,
    tema: str,
    categoria: str,
) -> dict[str, Any]:
    """Busca e hospeda somente imagens reais de bancos com licença verificável.

    Falha de forma fechada quando nenhum banco retorna uma imagem aprovada.
    Não gera imagens por IA nem cria artes locais.
    """
    if not slug or not titulo:
        raise ValueError("Slug e título são obrigatórios para buscar a capa.")

    registrar_evento_imagem("capa_busca_bancos_iniciada", slug, "iniciado", {
        "politica": "somente_bancos_de_imagens",
    })
    candidatos_validados: dict[str, tuple[bytes, str]] = {}
    auditoria_candidatos: list[dict[str, Any]] = []

    def validar_candidato(imagem: dict[str, Any]) -> bool:
        urls = [
            str(imagem.get("imagem_url") or "").strip(),
            str(imagem.get("imagem_url_alternativa") or "").strip(),
        ]
        urls = list(dict.fromkeys(url for url in urls if url))
        if not urls:
            return False
        diagnosticos = []
        for url_candidato in urls:
            try:
                # radar.images já validou HTTPS/redirecionamentos e tentou GET.
                # O download integral abaixo confirma o arquivo de verdade.
                conteudo, content_type = _baixar_original(url_candidato)
                original = _validar_original_licenciada(conteudo, content_type)
                visual = clip_visual_validation.avaliar_imagem(
                    original, titulo=titulo, tema=tema, categoria=categoria
                )
                imagem["imagem_validacao_visual"] = visual
                imagem["imagem_validacao_status"] = visual.get("status")
                imagem["imagem_validacao_motivo"] = visual.get("motivo")
                if visual.get("status") != "aprovada":
                    auditoria_candidatos.append({
                        "status": visual.get("status", "inconclusiva"),
                        "motivo": visual.get("motivo", "sem_motivo"),
                        "fonte": str(imagem.get("imagem_fonte") or "")[:120],
                        "url": url_candidato[:220],
                        "score": visual.get("score"),
                        "margem": visual.get("margem"),
                        "erro": visual.get("erro"),
                    })
                    diagnosticos.append(
                        f"{url_candidato[:100]}: validação visual "
                        f"{visual.get('status')} ({visual.get('motivo')})"
                    )
                    # Reprovada, inconclusiva ou modelo indisponível: não aprovar.
                    # O chamador continuará nos demais candidatos/provedores.
                    continue
                candidatos_validados[url_candidato] = (original, content_type)
                auditoria_candidatos.append({
                    "status": "aprovada",
                    "motivo": visual.get("motivo"),
                    "fonte": str(imagem.get("imagem_fonte") or "")[:120],
                    "url": url_candidato[:220],
                    "score": visual.get("score"),
                    "margem": visual.get("margem"),
                })
                # Atualiza o candidato para a URL efetivamente validada.
                imagem["imagem_url"] = url_candidato
                return True
            except Exception as erro:
                estado = _classificar_falha_candidato(erro)
                auditoria_candidatos.append({
                    "status": estado,
                    "motivo": type(erro).__name__,
                    "fonte": str(imagem.get("imagem_fonte") or "")[:120],
                    "url": url_candidato[:220],
                    "erro": str(erro)[:220],
                })
                diagnosticos.append(
                    f"{url_candidato[:100]}: {estado} | "
                    f"{type(erro).__name__}: {str(erro)[:140]}"
                )
        print(
            "[Imagens] Candidato descartado após testar URLs disponíveis; "
            "a pesquisa continuará | "
            f"fonte={imagem.get('imagem_fonte', 'desconhecida')} | "
            f"diagnosticos={' || '.join(diagnosticos)[:500]}",
            flush=True,
        )
        return False

    try:
        licenciada = buscar_imagem_capa(
            titulo=titulo,
            tema=tema,
            categoria=categoria,
            validador=validar_candidato,
        )
        if auditoria_candidatos:
            registrar_evento_imagem(
                "capa_candidatos_avaliados", slug, "concluido",
                {"candidatos": auditoria_candidatos[:30]},
            )
    except Exception as erro:
        if auditoria_candidatos:
            registrar_evento_imagem(
                "capa_candidatos_avaliados", slug, "concluido",
                {"candidatos": auditoria_candidatos[:30]},
            )
        registrar_evento_imagem("capa_busca_bancos_falhou", slug, "erro", {
            "erro": f"{type(erro).__name__}: {str(erro)[:900]}",
            "candidatos_avaliados": len(auditoria_candidatos),
        })
        raise RuntimeError(
            f"Nenhum banco de imagens forneceu capa aprovada para '{slug}'. "
            "Artigo/notícia bloqueado; geração artificial desabilitada."
        ) from erro

    if not isinstance(licenciada, dict) or not licenciada.get("imagem_url"):
        registrar_evento_imagem("capa_bloqueada_sem_imagem_de_banco", slug, "erro", {})
        raise RuntimeError(
            f"Nenhum banco de imagens forneceu capa aprovada para '{slug}'. "
            "Artigo/notícia bloqueado; geração artificial desabilitada."
        )

    try:
        conteudo, content_type = candidatos_validados.get(
            licenciada["imagem_url"]
        ) or _baixar_original(licenciada["imagem_url"])
        original = _validar_original_licenciada(conteudo, content_type)
        with Image.open(io.BytesIO(original)) as imagem_original:
            formato = imagem_original.format
            largura = imagem_original.width
            altura = imagem_original.height
        extensao = {"JPEG": "jpg", "PNG": "png", "GIF": "gif", "WEBP": "webp"}.get(formato)
        if not extensao or min(largura, altura) < MIN_WIDTH or largura * altura < MIN_PIXELS:
            raise ValueError("Formato ou dimensões da imagem não são aceitos.")

        url = publicar_imagem_capa(slug, original, extensao)
        fallback = url_imagem_capa_github(slug, extensao)
        url = _verificar_capa_publicada(url, fallback_url=fallback)
        resultado = dict(licenciada)
        resultado.update({
            "imagem_url": url,
            "imagem_largura": str(largura),
            "imagem_altura": str(altura),
        })
        registrar_evento_imagem("capa_banco_licenciado_publicada", slug, "sucesso", {
            "url": url,
            "fonte": licenciada.get("imagem_fonte_detalhe") or licenciada.get("imagem_fonte"),
            "fonte_coluna": licenciada.get("imagem_fonte"),
            "autor": licenciada.get("imagem_autor"),
            "credito_url": licenciada.get("imagem_credito_url"),
            "licenca": licenciada.get("imagem_licenca"),
            "licenca_url": licenciada.get("imagem_licenca_url"),
            "consulta": licenciada.get("imagem_query") or licenciada.get("consulta"),
            "alt": licenciada.get("imagem_alt"),
            "largura": largura,
            "altura": altura,
            "validacao_visual": licenciada.get("imagem_validacao_visual"),
        })
        return resultado
    except Exception as erro:
        registrar_evento_imagem("capa_banco_licenciado_falhou", slug, "erro", {
            "erro": f"{type(erro).__name__}: {str(erro)[:900]}",
        })
        raise RuntimeError(
            f"A imagem encontrada para '{slug}' não passou pela validação/hospedagem. "
            "Artigo/notícia bloqueado; nenhum fallback artificial será usado."
        ) from erro
