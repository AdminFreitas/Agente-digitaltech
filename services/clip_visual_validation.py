"""Validação visual de capas editoriais com CLIP ONNX (best-effort, fail-closed).

O modelo é carregado sob demanda e armazenado em cache local. Falhas de
instalação, download ou inferência retornam estado inconclusivo; nunca aprovam
um candidato por fallback. A decisão visual é independente da licença e da
integridade, que continuam obrigatórias no pipeline chamador.
"""
from __future__ import annotations

import hashlib
import io
import math
import os
import tempfile
import threading
from pathlib import Path
from typing import Any
from urllib.request import urlopen

from PIL import Image, ImageOps, UnidentifiedImageError

MODEL_REPO = "Xenova/clip-vit-base-patch32"
MODEL_REVISION = "6ef1ebc8b0766a7a8d11b146462c99cdf74dd22d"
MODEL_FILES = {
    "vision": {
        "name": "onnx/vision_model_quantized.onnx",
        "sha256": "583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299",
    },
    "text": {
        "name": "onnx/text_model_quantized.onnx",
        "sha256": "73baab855d406190da9faa498cfedf65f15cf309f4cc7385b7b032e6d08e5c3a",
    },
    "tokenizer": {"name": "tokenizer.json", "sha256": None},
}
MODEL_BASE_URL = (
    f"https://huggingface.co/{MODEL_REPO}/resolve/{MODEL_REVISION}/"
)
MODEL_CACHE_DIR = Path(
    os.getenv(
        "DIGITALTECH_CLIP_CACHE_DIR",
        str(Path.home() / ".cache" / "digitaltech" / "clip-vit-base-patch32"),
    )
)
IMAGE_MEAN = (0.48145466, 0.4578275, 0.40821073)
IMAGE_STD = (0.26862954, 0.26130258, 0.27577711)
IMAGE_SIZE = 224
MAX_IMAGE_BYTES = 12 * 1024 * 1024
MAX_TEXT_LENGTH = 77

# Limiares conservadores: zona intermediária é inconclusiva, nunca aprovada.
def _float_env(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


MIN_ACCEPT_SCORE = _float_env("DIGITALTECH_CLIP_MIN_SCORE", 0.22)
MIN_ACCEPT_MARGIN = _float_env("DIGITALTECH_CLIP_MIN_MARGIN", 0.02)
MAX_REJECT_SCORE = _float_env("DIGITALTECH_CLIP_MAX_REJECT_SCORE", 0.16)
MIN_REJECT_GAP = _float_env("DIGITALTECH_CLIP_MIN_REJECT_GAP", 0.025)

NEGATIVE_PROMPTS = (
    "An unrelated photograph of food, cooking, a meal or dessert.",
    "An unrelated photograph of a bathroom, toilet, shower or sink.",
    "An unrelated photograph of a pet or wild animal.",
    "An unrelated photograph of a natural landscape, mountain or beach.",
)

_runtime_lock = threading.Lock()
_runtime: "ClipRuntime | None" = None
_runtime_error: str | None = None


class ClipUnavailable(RuntimeError):
    """Dependência, pesos ou runtime ONNX indisponíveis."""


def _download_file(filename: str, expected_sha256: str | None) -> Path:
    MODEL_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    target = MODEL_CACHE_DIR / filename
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file() and target.stat().st_size:
        if expected_sha256 is None or _sha256(target) == expected_sha256:
            return target
        target.unlink(missing_ok=True)

    url = MODEL_BASE_URL + filename
    digest = hashlib.sha256()
    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".part", dir=target.parent
    )
    try:
        with os.fdopen(fd, "wb") as output, urlopen(url, timeout=45) as response:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                output.write(chunk)
                digest.update(chunk)
        actual = digest.hexdigest()
        if expected_sha256 and actual != expected_sha256:
            raise ClipUnavailable(
                f"SHA-256 divergente para {filename}: {actual}"
            )
        os.replace(temporary_name, target)
        return target
    except Exception:
        try:
            os.unlink(temporary_name)
        except OSError:
            pass
        raise


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class ClipRuntime:
    """Duas torres ONNX e tokenizer BPE; dependências carregadas sob demanda."""

    def __init__(self) -> None:
        try:
            import numpy as np
            import onnxruntime as ort
            from tokenizers import Tokenizer
        except Exception as exc:
            raise ClipUnavailable(
                f"Dependências onnxruntime/tokenizers indisponíveis: {type(exc).__name__}"
            ) from exc

        vision_path = _download_file(
            MODEL_FILES["vision"]["name"], MODEL_FILES["vision"]["sha256"]
        )
        text_path = _download_file(
            MODEL_FILES["text"]["name"], MODEL_FILES["text"]["sha256"]
        )
        tokenizer_path = _download_file(
            MODEL_FILES["tokenizer"]["name"], MODEL_FILES["tokenizer"]["sha256"]
        )
        options = ort.SessionOptions()
        options.intra_op_num_threads = max(
            1, min(2, int(os.getenv("DIGITALTECH_CLIP_THREADS", "2")))
        )
        options.inter_op_num_threads = 1
        options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.np = np
        self.vision = ort.InferenceSession(
            str(vision_path), sess_options=options, providers=["CPUExecutionProvider"]
        )
        self.text = ort.InferenceSession(
            str(text_path), sess_options=options, providers=["CPUExecutionProvider"]
        )
        self.tokenizer = Tokenizer.from_file(str(tokenizer_path))
        self.tokenizer.enable_truncation(max_length=MAX_TEXT_LENGTH)
        eos_id = self.tokenizer.token_to_id("<|endoftext|>")
        if eos_id is None:
            raise ClipUnavailable("Tokenizer CLIP sem token EOS reconhecível.")
        self.tokenizer.enable_padding(
            length=MAX_TEXT_LENGTH, pad_id=eos_id, pad_token="<|endoftext|>"
        )

    def _text_embedding(self, prompt: str) -> np.ndarray:
        encoded = self.tokenizer.encode(prompt)
        ids = self.np.asarray([encoded.ids], dtype=self.np.int64)
        attention = self.np.asarray([encoded.attention_mask], dtype=self.np.int64)
        feed = {}
        for model_input in self.text.get_inputs():
            if model_input.name == "input_ids":
                feed[model_input.name] = ids
            elif model_input.name == "attention_mask":
                feed[model_input.name] = attention
            elif model_input.name == "position_ids":
                feed[model_input.name] = self.np.arange(
                    ids.shape[1], dtype=self.np.int64
                )[None, :]
            else:
                raise ClipUnavailable(
                    f"Entrada ONNX de texto não reconhecida: {model_input.name}"
                )
        output = self.text.run(None, feed)[0]
        return _normalizar_vetor(output)

    def _image_embedding(self, image_bytes: bytes) -> np.ndarray:
        with Image.open(io.BytesIO(image_bytes)) as source:
            source = ImageOps.exif_transpose(source).convert("RGB")
            width, height = source.size
            scale = IMAGE_SIZE / min(width, height)
            resized = source.resize(
                (round(width * scale), round(height * scale)),
                Image.Resampling.BICUBIC,
            )
            left = (resized.width - IMAGE_SIZE) // 2
            top = (resized.height - IMAGE_SIZE) // 2
            cropped = resized.crop(
                (left, top, left + IMAGE_SIZE, top + IMAGE_SIZE)
            )
            pixels = self.np.asarray(cropped, dtype=self.np.float32) / 255.0
        pixels = (pixels - self.np.asarray(IMAGE_MEAN, dtype=self.np.float32)) / self.np.asarray(IMAGE_STD, dtype=self.np.float32)
        tensor = self.np.transpose(pixels, (2, 0, 1))[None, ...].astype(self.np.float32)
        input_name = self.vision.get_inputs()[0].name
        output = self.vision.run(None, {input_name: tensor})[0]
        return _normalizar_vetor(output)

    def similarities(self, image_bytes: bytes, prompts: list[str]) -> list[float]:
        image_vector = self._image_embedding(image_bytes)
        scores = []
        for prompt in prompts:
            text_vector = self._text_embedding(prompt)
            scores.append(float(self.np.dot(image_vector, text_vector)))
        return scores


def _normalizar_vetor(value: Any) -> np.ndarray:
    try:
        import numpy as np
    except Exception as exc:
        raise ClipUnavailable(f"NumPy indisponível: {type(exc).__name__}") from exc
    vetor = np.asarray(value, dtype=np.float32).reshape(-1)
    norma = float(np.linalg.norm(vetor))
    if not norma or not np.isfinite(norma):
        raise ClipUnavailable("CLIP retornou embedding vazio ou não finito.")
    return vetor / norma


def _obter_runtime() -> ClipRuntime:
    global _runtime, _runtime_error
    if _runtime is not None:
        return _runtime
    if _runtime_error is not None:
        raise ClipUnavailable(_runtime_error)
    with _runtime_lock:
        if _runtime is not None:
            return _runtime
        if _runtime_error is not None:
            raise ClipUnavailable(_runtime_error)
        try:
            _runtime = ClipRuntime()
        except Exception as exc:
            _runtime_error = (
                f"CLIP indisponível nesta execução: {type(exc).__name__}: {str(exc)[:180]}"
            )
            raise ClipUnavailable(_runtime_error) from exc
    return _runtime


def _texto_alvo(titulo: str, tema: str, categoria: str) -> str:
    """Prefere inglês para o CLIP, preservando termos técnicos não traduzíveis."""
    try:
        from services.imagem_service import _traduzir_consulta_imagem

        titulo_modelo = _traduzir_consulta_imagem(str(titulo or ""))
        tema_modelo = _traduzir_consulta_imagem(str(tema or ""))
        categoria_modelo = _traduzir_consulta_imagem(str(categoria or ""))
    except Exception:
        titulo_modelo, tema_modelo, categoria_modelo = titulo, tema, categoria
    partes = [
        str(titulo_modelo or titulo or "").strip(),
        str(tema_modelo or tema or "").strip(),
        f"Editorial category: {str(categoria_modelo or categoria or '').strip()}",
    ]
    contexto = " ".join(parte for parte in partes if parte.strip())
    return f"A photograph that visually illustrates this editorial subject: {contexto}"[:900]


def decidir_por_scores(
    score_alvo: float,
    scores_negativos: list[float] | tuple[float, ...],
) -> dict[str, Any]:
    """Classifica scores já calculados; função pura para testes reproduzíveis."""
    if not scores_negativos or not all(
        math.isfinite(float(score)) for score in [score_alvo, *scores_negativos]
    ):
        return {
            "status": "inconclusiva",
            "motivo": "scores_ausentes_ou_invalidos",
            "score": None,
            "margem": None,
        }
    maior_negativo = max(float(score) for score in scores_negativos)
    margem = float(score_alvo) - maior_negativo
    if score_alvo >= MIN_ACCEPT_SCORE and margem >= MIN_ACCEPT_MARGIN:
        status, motivo = "aprovada", "similaridade_visual_suficiente"
    elif score_alvo <= MAX_REJECT_SCORE and margem <= -MIN_REJECT_GAP:
        status, motivo = "reprovada", "imagem_visualmente_incompativel"
    else:
        status, motivo = "inconclusiva", "similaridade_na_zona_de_incerteza"
    return {
        "status": status,
        "motivo": motivo,
        "score": round(float(score_alvo), 5),
        "score_negativo_maximo": round(maior_negativo, 5),
        "margem": round(margem, 5),
        "limiares": {
            "aprovacao_score": MIN_ACCEPT_SCORE,
            "aprovacao_margem": MIN_ACCEPT_MARGIN,
            "reprovacao_score_maximo": MAX_REJECT_SCORE,
            "reprovacao_margem": -MIN_REJECT_GAP,
        },
        "modelo": f"{MODEL_REPO}@{MODEL_REVISION}",
    }


def avaliar_imagem(
    conteudo: bytes,
    titulo: str,
    tema: str = "",
    categoria: str = "",
    runtime: Any = None,
) -> dict[str, Any]:
    """Compara pixels e assunto editorial sem aprovar falhas ou dúvidas."""
    if not conteudo or len(conteudo) > MAX_IMAGE_BYTES:
        return {
            "status": "imagem_invalida",
            "motivo": "arquivo_vazio_ou_acima_de_12mb",
            "modelo": f"{MODEL_REPO}@{MODEL_REVISION}",
        }
    try:
        with Image.open(io.BytesIO(conteudo)) as image:
            image.verify()
        with Image.open(io.BytesIO(conteudo)) as image:
            image.load()
            if image.width < 320 or image.height < 320:
                return {
                    "status": "imagem_invalida",
                    "motivo": "dimensoes_minimas_nao_atendidas",
                    "largura": image.width,
                    "altura": image.height,
                }
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        return {
            "status": "imagem_invalida",
            "motivo": "bytes_nao_decodificaveis",
            "erro": f"{type(exc).__name__}: {str(exc)[:180]}",
        }

    try:
        engine = runtime if runtime is not None else _obter_runtime()
        prompt_alvo = _texto_alvo(titulo, tema, categoria)
        scores = engine.similarities(
            conteudo, [prompt_alvo, *NEGATIVE_PROMPTS]
        )
        if len(scores) != 1 + len(NEGATIVE_PROMPTS):
            raise ClipUnavailable("CLIP retornou quantidade inesperada de scores.")
        return decidir_por_scores(scores[0], scores[1:])
    except Exception as exc:
        return {
            "status": "modelo_indisponivel",
            "motivo": "falha_de_carregamento_ou_inferencia",
            "erro": f"{type(exc).__name__}: {str(exc)[:220]}",
            "modelo": f"{MODEL_REPO}@{MODEL_REVISION}",
        }


def modelo_esta_disponivel() -> bool:
    """Smoke check sem forçar download de pesos."""
    try:
        import onnxruntime  # noqa: F401
        import tokenizers  # noqa: F401
        return True
    except Exception:
        return False
