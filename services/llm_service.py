"""
llm_service.py — Fallback Chain de modelos de linguagem (v8.1 — Ollama otimizado)

Mudancas nesta versao:
  - Ollama: num_predict 1200 -> 4000 (evita corte do artigo no meio)
  - Ollama: num_ctx 4096 -> 8192 (mais espaco para prompt + resposta)
"""

import os
import json
import re
import unicodedata
import time
from datetime import date
from typing import Any
from dotenv import load_dotenv

load_dotenv()

# ── Chaves ─────────────────────────────────────────────────────────────────
OPENAI_KEY      = os.getenv("OPENAI_API_KEY")
ANTHROPIC_KEY   = os.getenv("ANTHROPIC_API_KEY")
GEMINI_KEY      = os.getenv("GEMINI_API_KEY")
DEEPSEEK_KEY    = os.getenv("DEEPSEEK_API_KEY")
GROQ_KEY        = os.getenv("GROQ_API_KEY")
HF_KEY          = os.getenv("HUGGINGFACE_API_KEY")
GROK_KEY        = os.getenv("GROK_API_KEY")
PERPLEXITY_KEY  = os.getenv("PERPLEXITY_API_KEY")
MISTRAL_KEY     = os.getenv("MISTRAL_API_KEY")
COHERE_KEY      = os.getenv("COHERE_API_KEY")
TOGETHER_KEY    = os.getenv("TOGETHER_API_KEY")
KIMI_KEY        = os.getenv("KIMI_API_KEY") or os.getenv("MOONSHOT_API_KEY")
OPENROUTER_KEY  = os.getenv("OPENROUTER_API_KEY")
OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")

# ── Configuracoes Ollama ───────────────────────────────────────────────────
OLLAMA_URL    = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL  = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
OLLAMA_MAX_OUTPUT_TOKENS = max(256, min(int(os.getenv("OLLAMA_MAX_OUTPUT_TOKENS", "1600")), 2048))
OLLAMA_TIMEOUT_SECONDS = max(30, min(int(os.getenv("OLLAMA_TIMEOUT_SECONDS", "240")), 300))

# ── Modelos por provedor ───────────────────────────────────────────────────
GROQ_MODEL         = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
GROQ_MAX_OUTPUT_TOKENS = max(256, min(int(os.getenv("GROQ_MAX_OUTPUT_TOKENS", "1600")), 2048))
GROK_MODEL         = os.getenv("GROK_MODEL", "grok-4.1-fast")
GEMINI_MODEL       = os.getenv("GEMINI_MODEL", "gemini-3.6-flash")
GEMINI_MAX_OUTPUT_TOKENS = max(256, min(int(os.getenv("GEMINI_MAX_OUTPUT_TOKENS", "1600")), 2048))
HUGGINGFACE_MODEL  = os.getenv("HUGGINGFACE_MODEL", "Qwen/Qwen3-8B")
OPENAI_MODEL       = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
ANTHROPIC_MODEL    = os.getenv("ANTHROPIC_MODEL", "claude-haiku-4-5-20251001")
DEEPSEEK_MODEL     = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
PERPLEXITY_MODEL   = os.getenv("PERPLEXITY_MODEL", "sonar")
MISTRAL_MODEL      = os.getenv("MISTRAL_MODEL", "mistral-small-latest")
COHERE_MODEL       = os.getenv("COHERE_MODEL", "command-r")
TOGETHER_MODEL     = os.getenv("TOGETHER_MODEL", "meta-llama/Llama-3.3-70B-Instruct-Turbo")
KIMI_MODEL         = os.getenv("KIMI_MODEL", "moonshot-v1-8k")
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "nvidia/nemotron-3.5-lightning:free")
OPENROUTER_FALLBACK_MODELS = [
    model.strip()
    for model in os.getenv(
        "OPENROUTER_FALLBACK_MODELS",
        "google/gemma-4-26b-a4b-it:free,openrouter/free",
    ).split(",")
    if model.strip()
]
# O limite é configurável, com teto defensivo para controlar a saída.
OPENROUTER_MAX_TOKENS = max(256, min(int(os.getenv("OPENROUTER_MAX_TOKENS", "1800")), 2000))

# ── Ordem de fallback ──────────────────────────────────────────────────────
FALLBACK_ORDER = os.getenv(
    "FALLBACK_ORDER",
    "groq,openrouter,gemini,openai,claude,deepseek,grok,perplexity,huggingface,mistral,cohere,together,kimi"
)
FALLBACK_LIST = [p.strip().lower() for p in FALLBACK_ORDER.split(",") if p.strip()]


def _remover_acentos(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _gerar_slug(titulo: str) -> str:
    slug = titulo.lower()
    slug = unicodedata.normalize("NFD", slug)
    slug = slug.encode("ascii", "ignore").decode("utf-8")
    slug = re.sub(r"[^a-z0-9\s-]", "", slug)
    slug = re.sub(r"\s+", "-", slug.strip())
    return re.sub(r"-+", "-", slug)[:80]


def _montar_prompt(tema: str, categoria: str) -> str:
    return f"""Voce e um escritor tecnico brasileiro especializado em tecnologia.

Escreva um artigo completo em Markdown sobre: "{tema}"
Categoria: {categoria}

REGRAS:
1. Escreva APENAS em portugues brasileiro
2. Tom profissional mas acessivel
3. Entre 300 e 500 palavras no corpo
4. Use exemplos de codigo quando relevante
5. Use ## para secoes e ### para subsecoes
6. Termine com conclusao pratica

Responda EXATAMENTE neste formato de texto simples — NAO use JSON e NAO
use blocos de codigo (```) envolvendo a resposta:

TITULO: titulo do artigo aqui, em uma linha
RESUMO: resumo de uma linha, no maximo 120 caracteres
TEMPO_LEITURA: X min
===CORPO===
o artigo completo em markdown vai aqui, pode ter varias linhas e usar ## normalmente
"""


def _montar_artigo(dados: dict, categoria: str, provedor: str) -> dict:
    slug = _gerar_slug(dados["titulo"])
    hoje = date.today().isoformat()
    return {
        "slug": slug,
        "titulo": dados["titulo"],
        "categoria": categoria,
        "excerpt": dados["excerpt"],
        "readTime": dados["readTime"],
        "conteudo_markdown": dados["corpo"].strip(),
        "data": hoje,
        "provedor": provedor,
    }


def _parsear_resposta(texto: str) -> dict:
    texto = texto.strip()
    texto = re.sub(r"^```[a-zA-Z]*\n?", "", texto)
    texto = re.sub(r"\n?```$", "", texto)

    linhas = texto.splitlines()
    titulo = None
    resumo = ""
    tempo_leitura = "5 min"
    indice_corpo = len(linhas)

    for i, linha_original in enumerate(linhas):
        linha = linha_original.strip()
        if not linha:
            continue
        if linha == "===CORPO===":
            indice_corpo = i + 1
            break

        linha_normalizada = _remover_acentos(linha).upper()
        if linha_normalizada.startswith("TITULO:"):
            titulo = linha.split(":", 1)[1].strip()
            continue
        if linha_normalizada.startswith("RESUMO:"):
            resumo = linha.split(":", 1)[1].strip()
            continue
        if linha_normalizada.startswith("TEMPO_LEITURA:"):
            tempo_leitura = linha.split(":", 1)[1].strip()
            continue

        indice_corpo = i
        break

    corpo = "\n".join(linhas[indice_corpo:]).strip()

    if not titulo or not corpo:
        raise ValueError("Resposta incompleta do modelo (faltou titulo ou corpo)")

    return {"titulo": titulo, "excerpt": resumo, "readTime": tempo_leitura, "corpo": corpo}


# ────────────────────────────────────────────────────────────────────────────
# Provedores individuais
# ────────────────────────────────────────────────────────────────────────────

def _tentar_openai(prompt: str) -> str:
    if not OPENAI_KEY:
        raise RuntimeError("OPENAI_API_KEY nao configurada")
    from openai import OpenAI
    client = OpenAI(api_key=OPENAI_KEY)
    resp = client.chat.completions.create(
        model=OPENAI_MODEL,
        messages=[{"role": "user", "content": prompt}],
        timeout=60,
    )
    return resp.choices[0].message.content


def _tentar_claude(prompt: str) -> str:
    if not ANTHROPIC_KEY:
        raise RuntimeError("ANTHROPIC_API_KEY nao configurada")
    import anthropic
    client = anthropic.Anthropic(api_key=ANTHROPIC_KEY)
    resp = client.messages.create(
        model=ANTHROPIC_MODEL,
        max_tokens=2000,
        messages=[{"role": "user", "content": prompt}],
    )
    return resp.content[0].text


def _tentar_gemini(prompt: str) -> str:
    if not GEMINI_KEY:
        raise RuntimeError("GEMINI_API_KEY nao configurada")
    from google import genai
    # Fecha as conexões HTTP do SDK após cada chamada para evitar
    # recursos abertos entre etapas do pipeline no runner do GitHub.
    with genai.Client(api_key=GEMINI_KEY) as client:
        resp = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=prompt,
            config={
                "max_output_tokens": GEMINI_MAX_OUTPUT_TOKENS,
                "temperature": 0.7,
            },
        )
    if not resp.text:
        raise RuntimeError("Resposta vazia do Gemini")
    return resp.text


def _tentar_deepseek(prompt: str) -> str:
    if not DEEPSEEK_KEY:
        raise RuntimeError("DEEPSEEK_API_KEY nao configurada")
    import httpx
    try:
        resp = httpx.post(
            "https://api.deepseek.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {DEEPSEEK_KEY}", "Content-Type": "application/json"},
            json={
                "model": DEEPSEEK_MODEL,
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": 2000,
            },
            timeout=120,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]
    except httpx.HTTPStatusError as e:
        retry_after = e.response.headers.get("Retry-After", "")
        raise RuntimeError(
            f"HTTP {e.response.status_code}: {e.response.text[:200]} Retry-After: {retry_after}"
        )


def _tentar_huggingface(prompt: str) -> str:
    if not HF_KEY:
        raise RuntimeError("HUGGINGFACE_API_KEY nao configurada")
    import httpx
    try:
        resp = httpx.post(
            "https://router.huggingface.co/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {HF_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": HUGGINGFACE_MODEL,
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": 2000,
                "temperature": 0.7,
            },
            timeout=120,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]
    except httpx.HTTPStatusError as e:
        raise RuntimeError(f"HTTP {e.response.status_code}: {e.response.text[:200]}")


def _tentar_groq(prompt: str) -> str:
    if not GROQ_KEY:
        raise RuntimeError("GROQ_API_KEY nao configurada")
    import httpx
    try:
        resp = httpx.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {GROQ_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": GROQ_MODEL,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.7,
                # Limite configurável para reduzir picos de reserva contra o TPM.
                "max_completion_tokens": GROQ_MAX_OUTPUT_TOKENS,
            },
            timeout=120,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]
    except httpx.HTTPStatusError as e:
        headers = e.response.headers
        reset = (
            headers.get("Retry-After")
            or headers.get("x-ratelimit-reset-tokens")
            or headers.get("x-ratelimit-reset-requests")
            or ""
        )
        raise RuntimeError(
            f"HTTP {e.response.status_code}: {e.response.text[:200]} Retry-After: {reset}"
        )


def _tentar_grok(prompt: str) -> str:
    if not GROK_KEY:
        raise RuntimeError("GROK_API_KEY nao configurada")
    import httpx
    try:
        resp = httpx.post(
            "https://api.x.ai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {GROK_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": GROK_MODEL,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.7,
                "max_tokens": 2000,
            },
            timeout=120,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]
    except httpx.HTTPStatusError as e:
        raise RuntimeError(f"HTTP {e.response.status_code}: {e.response.text[:200]}")


# ────────────────────────────────────────────────────────────────────────────
# OLLAMA — PATCH: num_predict 4000, num_ctx 8192
# ────────────────────────────────────────────────────────────────────────────

def _tentar_ollama(prompt: str) -> str:
    import httpx
    payload = {
        "model": OLLAMA_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
        "options": {
            "num_predict": OLLAMA_MAX_OUTPUT_TOKENS,
            "temperature": 0.7,
            "num_ctx": 8192,          # <-- AUMENTADO: mais espaco de contexto
        },
        "keep_alive": "10m",
    }
    print(f"[Ollama] Enviando (timeout={OLLAMA_TIMEOUT_SECONDS}s, model={OLLAMA_MODEL})...")
    inicio = time.monotonic()
    resp = httpx.post(
        f"{OLLAMA_URL}/api/chat",
        json=payload,
        timeout=OLLAMA_TIMEOUT_SECONDS,
    )
    resp.raise_for_status()
    tempo = time.monotonic() - inicio
    dados = resp.json()
    resposta = dados["message"]["content"]
    print(f"[Ollama] ✅ {tempo:.1f}s | prompt_eval={dados.get('prompt_eval_count', '?')} | eval={dados.get('eval_count', '?')}")
    return resposta


def _tentar_perplexity(prompt: str) -> str:
    if not PERPLEXITY_KEY:
        raise RuntimeError("PERPLEXITY_API_KEY nao configurada")
    import httpx
    try:
        resp = httpx.post(
            "https://api.perplexity.ai/chat/completions",
            headers={
                "Authorization": f"Bearer {PERPLEXITY_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": PERPLEXITY_MODEL,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.7,
                "max_tokens": 2000,
            },
            timeout=120,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]
    except httpx.HTTPStatusError as e:
        raise RuntimeError(f"HTTP {e.response.status_code}: {e.response.text[:200]}")


def _tentar_mistral(prompt: str) -> str:
    if not MISTRAL_KEY:
        raise RuntimeError("MISTRAL_API_KEY nao configurada")
    import httpx
    try:
        resp = httpx.post(
            "https://api.mistral.ai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {MISTRAL_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": MISTRAL_MODEL,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.7,
                "max_tokens": 2000,
            },
            timeout=120,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]
    except httpx.HTTPStatusError as e:
        raise RuntimeError(f"HTTP {e.response.status_code}: {e.response.text[:200]}")


def _tentar_cohere(prompt: str) -> str:
    if not COHERE_KEY:
        raise RuntimeError("COHERE_API_KEY nao configurada")
    import httpx
    try:
        resp = httpx.post(
            "https://api.cohere.ai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {COHERE_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": COHERE_MODEL,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.7,
                "max_tokens": 2000,
            },
            timeout=120,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]
    except httpx.HTTPStatusError as e:
        raise RuntimeError(f"HTTP {e.response.status_code}: {e.response.text[:200]}")


def _tentar_together(prompt: str) -> str:
    if not TOGETHER_KEY:
        raise RuntimeError("TOGETHER_API_KEY nao configurada")
    import httpx
    try:
        resp = httpx.post(
            "https://api.together.xyz/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {TOGETHER_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": TOGETHER_MODEL,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.7,
                "max_tokens": 2000,
            },
            timeout=120,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]
    except httpx.HTTPStatusError as e:
        raise RuntimeError(f"HTTP {e.response.status_code}: {e.response.text[:200]}")


def _tentar_kimi(prompt: str) -> str:
    if not KIMI_KEY:
        raise RuntimeError("KIMI_API_KEY / MOONSHOT_API_KEY nao configurada")
    import httpx
    base_url = os.getenv("KIMI_BASE_URL") or os.getenv("MOONSHOT_BASE_URL") or "https://api.moonshot.cn/v1"
    try:
        resp = httpx.post(
            f"{base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {KIMI_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": KIMI_MODEL,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.7,
                "max_tokens": 2000,
            },
            timeout=120,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]
    except httpx.HTTPStatusError as e:
        raise RuntimeError(f"HTTP {e.response.status_code}: {e.response.text[:200]}")


def _tentar_openrouter(prompt: str) -> str:
    if not OPENROUTER_KEY:
        raise RuntimeError("OPENROUTER_API_KEY nao configurada")
    import httpx

    base_url = OPENROUTER_BASE_URL.rstrip("/")
    modelos = []
    for modelo in ([OPENROUTER_MODEL, *OPENROUTER_FALLBACK_MODELS] if OPENROUTER_KEY else []):
        if modelo and modelo not in modelos:
            modelos.append(modelo)

    erros = []
    for modelo in modelos:
        try:
            resp = httpx.post(
                f"{base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {OPENROUTER_KEY}",
                    "Content-Type": "application/json",
                    "HTTP-Referer": os.getenv("OPENROUTER_SITE_URL", "https://digitaltech.digital"),
                    "X-Title": os.getenv("OPENROUTER_APP_NAME", "DigitalTech Agent"),
                },
                json={
                    "model": modelo,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.7,
                    "max_tokens": OPENROUTER_MAX_TOKENS,
                    # Evita consumir todo o limite de saída com raciocínio interno.
                    "reasoning": {"effort": "none", "exclude": True},
                },
                timeout=120,
            )
            resp.raise_for_status()
            payload = resp.json()
            choices = payload.get("choices") or []
            if not choices:
                raise RuntimeError("resposta sem choices")

            choice = choices[0] or {}
            message = choice.get("message") or {}
            content = message.get("content")
            if isinstance(content, list):
                content = "".join(
                    part.get("text", "")
                    for part in content
                    if isinstance(part, dict) and part.get("type") == "text"
                )

            if not isinstance(content, str) or not content.strip():
                usage = payload.get("usage") or {}
                details = usage.get("completion_tokens_details") or {}
                raise RuntimeError(
                    "resposta vazia "
                    f"(finish_reason={choice.get('finish_reason')}, "
                    f"completion_tokens={usage.get('completion_tokens')}, "
                    f"reasoning_tokens={details.get('reasoning_tokens')})"
                )

            modelo_real = payload.get("model") or modelo
            MODELO_POR_PROVEDOR["OpenRouter"] = modelo_real
            print(f"[LLM] OpenRouter respondeu com {modelo_real}")
            return content.strip()

        except httpx.HTTPStatusError as e:
            detalhe = f"HTTP {e.response.status_code}: {e.response.text[:300]}"
            erros.append(f"{modelo}: {detalhe}")
            print(f"[LLM] OpenRouter {modelo} falhou: {detalhe}; tentando próximo modelo gratuito")
            # Chave inválida é um problema comum à conta inteira; não adianta
            # repetir a mesma autenticação em outros modelos.
            if e.response.status_code == 401:
                raise RuntimeError(detalhe) from e
        except Exception as e:
            erros.append(f"{modelo}: {_sanitizar_erro_provedor(e)}")
            print(f"[LLM] OpenRouter {modelo} falhou: {_sanitizar_erro_provedor(e)}; tentando próximo modelo gratuito")

    raise RuntimeError(
        "Todos os modelos gratuitos configurados na OpenRouter falharam: "
        + " | ".join(erros)
    )


# ────────────────────────────────────────────────────────────────────────────
# Mapeamento de provedores
# ────────────────────────────────────────────────────────────────────────────
_PROVEDORES_DISPONIVEIS = {
    "ollama":       ("Ollama local", _tentar_ollama),
    "openai":       ("OpenAI GPT", _tentar_openai),
    "claude":       ("Claude Haiku", _tentar_claude),
    "gemini":       ("Gemini Flash", _tentar_gemini),
    "deepseek":     ("DeepSeek", _tentar_deepseek),
    "huggingface":  ("HuggingFace", _tentar_huggingface),
    "groq":         ("Groq", _tentar_groq),
    "grok":         ("Grok", _tentar_grok),
    "perplexity":   ("Perplexity", _tentar_perplexity),
    "mistral":      ("Mistral AI", _tentar_mistral),
    "cohere":       ("Cohere", _tentar_cohere),
    "together":     ("Together AI", _tentar_together),
    "kimi":         ("Kimi / Moonshot", _tentar_kimi),
    "openrouter":   ("OpenRouter", _tentar_openrouter),
}

MODELO_POR_PROVEDOR = {
    "Ollama local":      OLLAMA_MODEL,
    "OpenAI GPT":        OPENAI_MODEL,
    "Claude Haiku":      ANTHROPIC_MODEL,
    "Gemini Flash":      GEMINI_MODEL,
    "DeepSeek":          DEEPSEEK_MODEL,
    "HuggingFace":       HUGGINGFACE_MODEL,
    "Groq":              GROQ_MODEL,
    "Grok":              GROK_MODEL,
    "Perplexity":        PERPLEXITY_MODEL,
    "Mistral AI":        MISTRAL_MODEL,
    "Cohere":            COHERE_MODEL,
    "Together AI":       TOGETHER_MODEL,
    "Kimi / Moonshot":   KIMI_MODEL,
    "OpenRouter":        OPENROUTER_MODEL,
}


def _construir_fallback_chain() -> list:
    chain = []
    for nome in FALLBACK_LIST:
        if nome in _PROVEDORES_DISPONIVEIS:
            chain.append(_PROVEDORES_DISPONIVEIS[nome])
    if not chain:
        chain.append(_PROVEDORES_DISPONIVEIS["ollama"])
    return chain



def _erro_transitorio(erro: Exception) -> bool:
    """Classifica falhas; cotas esgotadas e autenticação seguem para fallback."""
    mensagem = str(erro).lower()
    if "temporarily rate-limited upstream" in mensagem:
        return False
    # Cotas diárias/mensais não são liberadas por novas tentativas no mesmo workflow.
    if any(token in mensagem for token in (
        "resource_exhausted", "quota exceeded", "quota_exceeded",
        "daily quota", "per day", "per-day", "limit: 0",
        "billing not enabled", "insufficient_quota",
    )):
        return False
    # Erros permanentes de credencial, permissão ou modelo.
    if any(token in mensagem for token in (
        "http 401", "http 403", "http 404", "unauthorized",
        "invalid api key", "permission denied",
    )):
        return False
    # TPM/RPM: avançar para outro provedor, sem repetir chamada que consome cota.
    if "429" in mensagem:
        return False
    marcadores = (
        "408", "409", "425", "429", "500", "502", "503", "504",
        "timeout", "timed out", "temporarily unavailable",
        "connection reset", "connection refused", "server disconnected",
        "remote protocol error",
    )
    return any(marcador in mensagem for marcador in marcadores)


def _aguardar_retry(tentativa: int, erro: Exception | None = None) -> None:
    """Backoff exponencial limitado; respeita Retry-After e headers de reset."""
    espera = min(2 ** max(1, tentativa), 30)
    if erro is not None:
        retry = _segundos_retry_informados(str(erro), getattr(erro, "response", None))
        if retry is not None:
            espera = min(60, retry)
    print(f"[LLM] Aguardando {espera}s antes de repetir a chamada...")
    time.sleep(espera)


_PROVEDOR_COOLDOWNS: dict[str, float] = {}
_ESTADO_PROVEDORES: dict[str, dict[str, Any]] = {}
_PERSISTENCIA_COOLDOWNS_CARREGADA = False


def _slug_provedor(nome: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(nome or "").strip().lower()).strip("_")


def _carregar_cooldowns_persistentes() -> None:
    """Carrega bloqueios de cota do Neon para que sobrevivam entre workflows."""
    global _PERSISTENCIA_COOLDOWNS_CARREGADA
    if _PERSISTENCIA_COOLDOWNS_CARREGADA:
        return
    _PERSISTENCIA_COOLDOWNS_CARREGADA = True
    db = None
    try:
        from config.database import SessionLocal
        from sqlalchemy import text
        if SessionLocal is None:
            return
        db = SessionLocal()
        linhas = db.execute(
            text("SELECT chave, valor FROM configuracoes WHERE chave LIKE :prefixo"),
            {"prefixo": "ai_provider_status_%"},
        ).fetchall()
        agora_epoch = time.time()
        agora_monotonic = time.monotonic()
        for linha in linhas:
            chave, valor = linha[0], linha[1]
            try:
                dados = json.loads(valor or "{}")
            except (TypeError, ValueError):
                continue
            nome = str(
                dados.get("provider")
                or str(chave).removeprefix("ai_provider_status_").replace("_", " ")
            ).strip().lower()
            if nome in {"ollama", "ollama local"}:
                continue
            ate = float(dados.get("cooldown_until_epoch") or 0)
            restante = ate - agora_epoch
            if not nome or restante <= 0:
                continue
            _PROVEDOR_COOLDOWNS[nome] = max(
                _PROVEDOR_COOLDOWNS.get(nome, 0.0),
                agora_monotonic + restante,
            )
            estado = _estado_provedor(nome)
            estado["estado"] = dados.get("estado") or "cota_excedida"
            estado["ultimo_erro"] = dados.get("ultimo_erro")
            print(
                f"[LLM] Cooldown persistente carregado | provedor={nome} | "
                f"restante={int(restante)}s",
                flush=True,
            )
    except Exception as exc:
        print(
            f"[LLM] Não foi possível carregar cooldowns persistentes: {type(exc).__name__}",
            flush=True,
        )
    finally:
        if db is not None:
            db.close()


def _sanitizar_erro_provedor(erro: Exception | str) -> str:
    mensagem = str(erro)[:240]
    mensagem = re.sub(
        r"(?i)(api[_ -]?key|token|secret|authorization)(\s*[:=]\s*)[^\s,;]+",
        r"\1\2[REDACTED]",
        mensagem,
    )
    mensagem = re.sub(
        r"(?i)([?&](?:key|api_key|token|secret)=)[^&\s]+",
        r"\1[REDACTED]",
        mensagem,
    )
    return re.sub(
        r"(?i)(bearer\s+)[A-Za-z0-9._-]+",
        r"\1[REDACTED]",
        mensagem,
    )


def _persistir_cooldown_provedor(
    nome: str, segundos: int, estado: dict[str, Any], erro: Exception
) -> None:
    """Persiste o cooldown no armazenamento chave/valor já existente do Neon."""
    db = None
    try:
        from config.database import SessionLocal
        from sqlalchemy import text
        if SessionLocal is None:
            return
        chave = f"ai_provider_status_{_slug_provedor(nome)}"
        cooldown_ate = int(time.time() + max(1, segundos))
        mensagem = _sanitizar_erro_provedor(erro)
        payload = json.dumps({
            "provider": nome,
            "estado": estado.get("estado") or "indisponivel",
            "ultimo_erro": mensagem,
            "cooldown_until_epoch": cooldown_ate,
            "atualizado_em_epoch": int(time.time()),
        }, ensure_ascii=False)
        db = SessionLocal()
        db.execute(
            text("""
                INSERT INTO configuracoes (chave, valor, descricao)
                VALUES (:chave, :valor, :descricao)
                ON CONFLICT (chave) DO UPDATE SET
                    valor = jsonb_set(
                        COALESCE(NULLIF(configuracoes.valor, '')::jsonb, '{}'::jsonb)
                            || CAST(:valor AS jsonb),
                        '{cooldown_until_epoch}',
                        to_jsonb(GREATEST(
                            COALESCE(
                                (NULLIF(configuracoes.valor, '')::jsonb ->> 'cooldown_until_epoch')::double precision,
                                0
                            ),
                            CAST(:cooldown_until_epoch AS double precision)
                        )),
                        true
                    )::text,
                    atualizado_em = NOW()
            """),
            {
                "chave": chave,
                "valor": payload,
                "descricao": "Cooldown e estado operacional do provedor de IA",
                "cooldown_until_epoch": cooldown_ate,
            },
        )
        db.commit()
    except Exception as exc:
        if db is not None:
            db.rollback()
        print(
            f"[LLM] Não foi possível persistir cooldown de {nome}: {type(exc).__name__}",
            flush=True,
        )
    finally:
        if db is not None:
            db.close()


def _estado_provedor(nome: str) -> dict[str, Any]:
    chave = nome.strip().lower()
    return _ESTADO_PROVEDORES.setdefault(chave, {
        "requisicoes": 0,
        "sucessos": 0,
        "falhas": 0,
        "caracteres_prompt": 0,
        "estado": "disponivel",
        "ultimo_erro": None,
    })


def _registrar_inicio_provedor(nome: str, prompt: str = "") -> None:
    estado = _estado_provedor(nome)
    estado["requisicoes"] += 1
    estado["caracteres_prompt"] += len(str(prompt or ""))
    print(
        f"[LLM] Consumo {nome}: requisicao={estado['requisicoes']} "
        f"prompt_chars={len(str(prompt or ''))} "
        f"prompt_chars_total={estado['caracteres_prompt']}",
        flush=True,
    )


def _registrar_sucesso_provedor(nome: str) -> None:
    estado = _estado_provedor(nome)
    estado["sucessos"] += 1
    estado["estado"] = "disponivel"
    estado["ultimo_erro"] = None


def obter_estado_provedores() -> dict[str, dict[str, Any]]:
    """Retorna métricas locais do workflow, sem estimar tokens ou custo."""
    _carregar_cooldowns_persistentes()
    agora = time.monotonic()
    return {
        nome: {
            **estado,
            "cooldown_restante_segundos": max(
                0, int(_PROVEDOR_COOLDOWNS.get(nome, 0.0) - agora)
            ),
        }
        for nome, estado in _ESTADO_PROVEDORES.items()
    }


def _provedor_em_cooldown(nome: str) -> bool:
    _carregar_cooldowns_persistentes()
    return time.monotonic() < _PROVEDOR_COOLDOWNS.get(nome.strip().lower(), 0.0)


def _segundos_retry_informados(mensagem: str, resposta=None) -> int | None:
    headers = getattr(resposta, "headers", {}) if resposta is not None else {}
    for nome_header in (
        "Retry-After", "x-ratelimit-reset-tokens",
        "x-ratelimit-reset-requests", "retry-after-ms",
    ):
        valor = headers.get(nome_header) if headers else None
        if not valor:
            continue
        correspondencia_header = re.search(
            r"(\d+(?:\.\d+)?)\s*(ms|s|sec|seconds|m|min|minutes|h|hr|hours)?",
            str(valor), re.IGNORECASE,
        )
        if not correspondencia_header:
            continue
        quantidade = float(correspondencia_header.group(1))
        unidade = (correspondencia_header.group(2) or "s").lower()
        fator = 0.001 if unidade == "ms" else (
            3600 if unidade in {"h", "hr", "hours"} else
            60 if unidade in {"m", "min", "minutes"} else 1
        )
        return max(1, min(24 * 60 * 60, int(quantidade * fator + 0.999)))
    correspondencia = re.search(
        r"retry-after\s*[:=]\s*(\d+(?:\.\d+)?)\s*(ms|s|sec|seconds|m|min|minutes|h|hr|hours)?",
        mensagem, re.IGNORECASE,
    )
    if correspondencia:
        valor = float(correspondencia.group(1))
        unidade = (correspondencia.group(2) or "s").lower()
        fator = 0.001 if unidade == "ms" else (
            3600 if unidade in {"h", "hr", "hours"} else
            60 if unidade in {"m", "min", "minutes"} else 1
        )
        return max(1, min(24 * 60 * 60, int(valor * fator + 0.999)))
    correspondencia = re.search(r"retryDelay[^0-9]{0,20}(\d+)\s*s", mensagem, re.IGNORECASE)
    if correspondencia:
        return max(1, min(24 * 60 * 60, int(correspondencia.group(1))))
    correspondencia = re.search(
        r"retry\s+in\s+(\d+)\s*(s|sec|seconds|m|min|minutes|h|hr|hours)",
        mensagem, re.IGNORECASE,
    )
    if correspondencia:
        valor = int(correspondencia.group(1))
        unidade = correspondencia.group(2).lower()
        fator = 3600 if unidade in {"h", "hr", "hours"} else 60 if unidade in {"m", "min", "minutes"} else 1
        return max(1, min(24 * 60 * 60, valor * fator))
    return None


def _registrar_falha_provedor(nome: str, erro: Exception) -> None:
    estado = _estado_provedor(nome)
    estado["falhas"] += 1
    estado["ultimo_erro"] = _sanitizar_erro_provedor(erro)
    estado["estado"] = "cota_excedida" if _erro_limite_provedor(erro) else "indisponivel"
    mensagem = str(erro).lower()
    resposta = getattr(erro, "response", None)
    corpo_resposta = getattr(resposta, "text", "") if resposta is not None else ""
    mensagem = f"{mensagem} {str(corpo_resposta).lower()}"
    nome_normalizado = nome.strip().lower()
    segundos = 0
    if _erro_limite_provedor(erro):
        retry = _segundos_retry_informados(mensagem, resposta)
        cota_diaria = any(token in mensagem for token in (
            "daily quota", "free-models-per-day", "free-tier-per-day",
            "per day", "per-day", "perday", "per_day",
            "requests_per_day", "requestsperday", "free_tier_requests",
            "daily_limit", "daily limit", "quota per day",
        ))
        segundos = retry or (24 * 60 * 60 if cota_diaria and (
            "gemini" in nome_normalizado or "openrouter" in nome_normalizado
        ) else 60)
    elif any(token in mensagem for token in (
        "http 401", "http 403", "unauthorized", "invalid api key", "permission denied",
    )):
        segundos = 60 * 60
    elif any(token in mensagem for token in (
        "http 500", "http 502", "http 503", "http 504",
        "timeout", "timed out", "temporarily unavailable",
        "connection reset", "connection refused", "server disconnected",
    )):
        segundos = 5 * 60
    if segundos:
        _PROVEDOR_COOLDOWNS[nome_normalizado] = time.monotonic() + segundos
        # Ollama é efêmero no runner: cada workflow recria o serviço local.
        # Seu cooldown vale apenas para a execução atual, não para a próxima.
        if nome_normalizado not in {"ollama", "ollama local"}:
            _persistir_cooldown_provedor(nome_normalizado, segundos, estado, erro)
        print(f"[LLM] Provedor {nome} em cooldown por {segundos}s após falha de cota/serviço.")


def _erro_limite_provedor(erro: Exception) -> bool:
    mensagem = str(erro).lower()
    resposta = getattr(erro, "response", None)
    corpo = getattr(resposta, "text", "") if resposta is not None else ""
    mensagem = f"{mensagem} {str(corpo).lower()}"
    return "429" in mensagem or any(token in mensagem for token in (
        "resource_exhausted", "quota exceeded", "quota_exceeded",
        "daily quota", "free-models-per-day", "insufficient_quota",
    ))


PROVEDORES = _construir_fallback_chain()


def gerar_artigo(tema: str, categoria: str = "Tecnologia", tentativas_por_provedor: int = 2) -> dict:
    prompt = _montar_prompt(tema, categoria)
    erros = []

    for nome, funcao in PROVEDORES:
        if _provedor_em_cooldown(nome):
            print(f"[LLM] Ignorando {nome}: provedor em cooldown nesta execução.")
            continue
        for tentativa in range(1, tentativas_por_provedor + 1):
            inicio = time.monotonic()
            try:
                print(f"[LLM] Tentando {nome} (tentativa {tentativa}/{tentativas_por_provedor})...")
                _registrar_inicio_provedor(nome, prompt)
                texto = funcao(prompt)
                tempo_total = time.monotonic() - inicio
                print(f"[LLM] {nome} respondeu em {tempo_total:.1f}s")
            except Exception as e:
                tempo_total = time.monotonic() - inicio
                print(f"[LLM] {nome} falhou apos {tempo_total:.1f}s: {_sanitizar_erro_provedor(e)}")
                _registrar_falha_provedor(nome, e)
                erros.append(f"{nome} (tentativa {tentativa}): {_sanitizar_erro_provedor(e)}")
                if _erro_limite_provedor(e):
                    break
                if _erro_transitorio(e) and tentativa < tentativas_por_provedor:
                    _aguardar_retry(tentativa, e)
                    continue
                break

            preview = texto[:500].replace("\n", "\\n")
            print(f"[LLM] Preview: {preview}...")

            try:
                dados = _parsear_resposta(texto)
                _registrar_sucesso_provedor(nome)
                print(f"[LLM] ✅ Sucesso com {nome} | Titulo: {dados['titulo'][:60]}...")
                return _montar_artigo(dados, categoria, nome)
            except ValueError as e:
                print(f"[LLM] {nome} retornou resposta malformada: {_sanitizar_erro_provedor(e)}")
                _registrar_falha_provedor(nome, e)
                erros.append(f"{nome} (tentativa {tentativa}): malformada — {_sanitizar_erro_provedor(e)}")
                # Resposta inválida não é repetida no mesmo provedor.
                break

    raise RuntimeError("Todos os provedores falharam:\n" + "\n".join(erros))


parsear_resposta_padrao = _parsear_resposta
gerar_slug = _gerar_slug


def gerar_texto(prompt: str, tentativas_por_provedor: int = 2) -> str:
    erros = []
    for nome, funcao in PROVEDORES:
        if _provedor_em_cooldown(nome):
            print(f"[LLM] Ignorando {nome}: provedor em cooldown nesta execução.")
            continue
        for tentativa in range(1, tentativas_por_provedor + 1):
            try:
                print(f"[LLM] (gerar_texto) Tentando {nome} (tentativa {tentativa}/{tentativas_por_provedor})...")
                _registrar_inicio_provedor(nome, prompt)
                texto = funcao(prompt)
                if texto and texto.strip():
                    _registrar_sucesso_provedor(nome)
                    return texto.strip()
                raise RuntimeError("resposta vazia")
            except Exception as e:
                print(f"[LLM] (gerar_texto) {nome} falhou: {_sanitizar_erro_provedor(e)}")
                _registrar_falha_provedor(nome, e)
                erros.append(f"{nome} (tentativa {tentativa}): {_sanitizar_erro_provedor(e)}")
                if _erro_limite_provedor(e):
                    break
                if _erro_transitorio(e) and tentativa < tentativas_por_provedor:
                    _aguardar_retry(tentativa, e)
                    continue
                break
    raise RuntimeError("Todos os provedores falharam:\n" + "\n".join(erros))

def _extrair_json_objeto(texto: str) -> dict:
    bruto = str(texto or "").strip()
    bruto = re.sub(r"^\x60\x60\x60(?:json)?\s*", "", bruto, count=1, flags=re.IGNORECASE)
    bruto = re.sub(r"\s*\x60\x60\x60$", "", bruto, count=1)
    decoder = json.JSONDecoder()
    for indice, caractere in enumerate(bruto):
        if caractere != "{":
            continue
        try:
            dados, _ = decoder.raw_decode(bruto[indice:])
        except json.JSONDecodeError:
            continue
        if isinstance(dados, dict):
            if set(dados) == {"dados"} and isinstance(dados.get("dados"), dict):
                return dados["dados"]
            return dados
    raise ValueError("provedor não retornou um objeto JSON válido")


def _validar_schema_json(valor, schema: dict, caminho: str = "$") -> None:
    tipo = schema.get("type")
    tipos = tipo if isinstance(tipo, list) else [tipo]
    tipos = [item for item in tipos if item]
    validadores = {
        "object": lambda item: isinstance(item, dict),
        "array": lambda item: isinstance(item, list),
        "string": lambda item: isinstance(item, str),
        "boolean": lambda item: isinstance(item, bool),
        "integer": lambda item: isinstance(item, int) and not isinstance(item, bool),
        "number": lambda item: isinstance(item, (int, float)) and not isinstance(item, bool),
        "null": lambda item: item is None,
    }
    if tipos and not any(validadores.get(nome, lambda _: True)(valor) for nome in tipos):
        raise ValueError(f"{caminho} deve respeitar o tipo {', '.join(tipos)}")

    if "enum" in schema and valor not in schema["enum"]:
        raise ValueError(f"{caminho} não pertence aos valores permitidos")

    if isinstance(valor, dict):
        obrigatorios = schema.get("required") or []
        faltantes = [chave for chave in obrigatorios if chave not in valor]
        if faltantes:
            raise ValueError(f"{caminho} sem campos obrigatórios: {', '.join(faltantes)}")
        propriedades = schema.get("properties") or {}
        if schema.get("additionalProperties") is False:
            extras = [chave for chave in valor if chave not in propriedades]
            if extras:
                raise ValueError(f"{caminho} contém campos não permitidos: {', '.join(extras)}")
        for chave, regra in propriedades.items():
            if chave in valor and isinstance(regra, dict):
                _validar_schema_json(valor[chave], regra, f"{caminho}.{chave}")

    if isinstance(valor, list):
        minimo = schema.get("minItems")
        maximo = schema.get("maxItems")
        if minimo is not None and len(valor) < minimo:
            raise ValueError(f"{caminho} exige pelo menos {minimo} itens")
        if maximo is not None and len(valor) > maximo:
            raise ValueError(f"{caminho} permite no máximo {maximo} itens")
        regra_item = schema.get("items")
        if isinstance(regra_item, dict):
            for indice, item in enumerate(valor):
                _validar_schema_json(item, regra_item, f"{caminho}[{indice}]")

    if isinstance(valor, str):
        minimo = schema.get("minLength")
        maximo = schema.get("maxLength")
        if minimo is not None and len(valor) < minimo:
            raise ValueError(f"{caminho} exige no mínimo {minimo} caracteres")
        if maximo is not None and len(valor) > maximo:
            raise ValueError(f"{caminho} permite no máximo {maximo} caracteres")

    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        if schema.get("minimum") is not None and valor < schema["minimum"]:
            raise ValueError(f"{caminho} abaixo do mínimo permitido")
        if schema.get("maximum") is not None and valor > schema["maximum"]:
            raise ValueError(f"{caminho} acima do máximo permitido")


def _gerar_json_com_provedores_gratuitos(
    prompt: str,
    nome_funcao: str,
    descricao_funcao: str,
    schema: dict,
    tentativas_por_modelo: int,
    erros_anteriores: list[str],
) -> dict:
    prompt_json = f"""Responda exclusivamente com um objeto JSON válido, sem Markdown, sem bloco de código e sem texto adicional.
A resposta deve obedecer integralmente ao schema informado. Não omita campos obrigatórios, não crie campos extras e não invente fatos.

Função solicitada: {nome_funcao}
Descrição: {descricao_funcao}
Schema JSON:
{json.dumps(schema, ensure_ascii=False)}

Solicitação:
{prompt}
"""
    erros = list(erros_anteriores)
    inicio_total = time.monotonic()
    provedores_gratuitos = []
    for nome, funcao in PROVEDORES:
        nome_normalizado = nome.strip().lower()
        if nome_normalizado == "groq" and not GROQ_KEY:
            continue
        if nome_normalizado == "gemini" and not GEMINI_KEY:
            continue
        # Ollama é um fallback local gratuito: não depende de chave de API,
        # mas só entra na cadeia quando o workflow o inclui explicitamente.
        if nome_normalizado == "ollama local" and not _provedor_em_cooldown(nome):
            provedores_gratuitos.append((nome, funcao))
            continue
        if nome_normalizado in {"groq", "gemini"} and not _provedor_em_cooldown(nome):
            provedores_gratuitos.append((nome, funcao))
    for nome, funcao in provedores_gratuitos:
        prompt_atual = prompt_json
        for tentativa in range(1, max(1, int(tentativas_por_modelo)) + 1):
            try:
                _registrar_inicio_provedor(nome, prompt_atual)
                texto = funcao(prompt_atual)
                dados = _extrair_json_objeto(texto)
                _validar_schema_json(dados, schema)
                _registrar_sucesso_provedor(nome)
                modelo_real = MODELO_POR_PROVEDOR.get(nome, "")
                tempo_ms = int((time.monotonic() - inicio_total) * 1000)
                print(f"[LLM] JSON estruturado validado com {nome} ({modelo_real or 'modelo configurado'})")
                return {
                    "dados": dados,
                    "provedor": nome,
                    "modelo": modelo_real,
                    "tempo_ms": tempo_ms,
                }
            except Exception as exc:
                _registrar_falha_provedor(nome, exc)
                detalhe = f"{nome} tentativa {tentativa}: {type(exc).__name__}: {str(exc)[:240]}"
                erros.append(detalhe)
                print(f"[LLM] Fallback JSON {detalhe}")
                if _erro_limite_provedor(exc):
                    break
                if _erro_transitorio(exc) and tentativa < max(1, int(tentativas_por_modelo)):
                    _aguardar_retry(tentativa, exc)
                    continue
                # JSON inválido/schema reprovado: não repetir no mesmo provedor.
                break

    raise RuntimeError(
        "Nenhum provedor gratuito conseguiu retornar JSON estruturado válido: "
        + " | ".join(erros)
    )


def gerar_json_com_metadados(
    prompt: str,
    nome_funcao: str,
    descricao_funcao: str,
    schema: dict,
    tentativas_por_modelo: int = 2,
) -> dict:
    """Gera JSON validado por schema; usa OpenRouter gratuito e fallback Groq/Gemini.

    O tool calling do OpenRouter é priorizado quando disponível. Em erro, cota
    esgotada ou ausência de chave, provedores gratuitos de texto podem responder
    com JSON estrito, validado localmente contra o mesmo schema.
    """
    modelos = []
    for modelo in ([OPENROUTER_MODEL, *OPENROUTER_FALLBACK_MODELS] if OPENROUTER_KEY else []):
        modelo = str(modelo or "").strip()
        if not modelo or modelo in modelos:
            continue
        # Proteção explícita: esta função nunca usa endpoint pago.
        if not (modelo.endswith(":free") or modelo == "openrouter/free"):
            print(f"[LLM] Modelo estruturado ignorado por não ser gratuito: {modelo}")
            continue
        modelos.append(modelo)

    if _provedor_em_cooldown("OpenRouter"):
        modelos = []
        print("[LLM] OpenRouter em cooldown; pulando chamadas até o próximo workflow.")
    if not OPENROUTER_KEY:
        print("[LLM] OPENROUTER_API_KEY ausente; usando fallback JSON gratuito.")
    elif not modelos:
        print("[LLM] Nenhum endpoint gratuito do OpenRouter configurado; usando fallback JSON.")

    import httpx

    base_url = OPENROUTER_BASE_URL.rstrip("/")
    erros = []
    inicio_total = time.monotonic()
    ferramentas = [{
        "type": "function",
        "function": {
            "name": nome_funcao,
            "description": descricao_funcao,
            "parameters": schema,
        },
    }]

    quota_openrouter_esgotada = False
    for modelo in modelos:
        if quota_openrouter_esgotada:
            break
        prompt_atual = prompt
        for tentativa in range(1, max(1, int(tentativas_por_modelo)) + 1):
            try:
                _registrar_inicio_provedor("OpenRouter", prompt_atual)
                resposta = httpx.post(
                    f"{base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {OPENROUTER_KEY}",
                        "Content-Type": "application/json",
                        "HTTP-Referer": os.getenv("OPENROUTER_SITE_URL", "https://digitaltech.digital"),
                        "X-Title": os.getenv("OPENROUTER_APP_NAME", "DigitalTech Agent"),
                    },
                    json={
                        "model": modelo,
                        "messages": [{"role": "user", "content": prompt_atual}],
                        "tools": ferramentas,
                        "tool_choice": {
                            "type": "function",
                            "function": {"name": nome_funcao},
                        },
                        "provider": {"require_parameters": True},
                        "temperature": 0.1,
                        "max_tokens": OPENROUTER_MAX_TOKENS,
                        "reasoning": {"effort": "none", "exclude": True},
                    },
                    timeout=120,
                )
                resposta.raise_for_status()
                payload = resposta.json()
                escolhas = payload.get("choices") or []
                mensagem = (escolhas[0] or {}).get("message") or {}
                chamadas = mensagem.get("tool_calls") or []
                chamada = next(
                    (
                        item for item in chamadas
                        if ((item.get("function") or {}).get("name") == nome_funcao)
                    ),
                    None,
                )
                if not chamada:
                    raise ValueError("modelo não retornou a chamada estruturada obrigatória")

                argumentos = (chamada.get("function") or {}).get("arguments")
                if isinstance(argumentos, str):
                    dados = json.loads(argumentos)
                elif isinstance(argumentos, dict):
                    dados = argumentos
                else:
                    raise ValueError("argumentos da ferramenta ausentes ou em formato inválido")

                if not isinstance(dados, dict):
                    raise ValueError("argumentos estruturados não formam um objeto JSON")
                _validar_schema_json(dados, schema)

                _registrar_sucesso_provedor("OpenRouter")
                modelo_real = payload.get("model") or modelo
                MODELO_POR_PROVEDOR["OpenRouter"] = modelo_real
                tempo_ms = int((time.monotonic() - inicio_total) * 1000)
                print(f"[LLM] OpenRouter tool calling validado com {modelo_real}")
                return {
                    "dados": dados,
                    "provedor": "OpenRouter",
                    "modelo": modelo_real,
                    "tempo_ms": tempo_ms,
                }

            except httpx.HTTPStatusError as exc:
                _registrar_falha_provedor("OpenRouter", exc)
                detalhe = f"HTTP {exc.response.status_code}: {exc.response.text[:240]}"
                erros.append(f"{modelo} tentativa {tentativa}: {detalhe}")
                print(f"[LLM] Briefing estruturado {modelo} falhou: {detalhe}")
                if exc.response.status_code in {401, 429}:
                    quota_openrouter_esgotada = True
                    print(
                        f"[LLM] OpenRouter HTTP {exc.response.status_code}; "
                        "interrompendo chamadas ao provedor e acionando fallback externo."
                    )
                    break
                if _erro_transitorio(exc) and tentativa < max(1, int(tentativas_por_modelo)):
                    _aguardar_retry(tentativa, exc)
                    continue
                break
            except Exception as exc:
                _registrar_falha_provedor("OpenRouter", exc)
                erros.append(f"{modelo} tentativa {tentativa}: {type(exc).__name__}: {_sanitizar_erro_provedor(exc)}")
                print(f"[LLM] Briefing estruturado {modelo} falhou: {type(exc).__name__}")
                if _erro_transitorio(exc) and tentativa < max(1, int(tentativas_por_modelo)):
                    _aguardar_retry(tentativa, exc)
                    continue
                # Saída inválida não é repetida no mesmo modelo: segue para outro modelo/provedor.
                break

    return _gerar_json_com_provedores_gratuitos(
        prompt=prompt,
        nome_funcao=nome_funcao,
        descricao_funcao=descricao_funcao,
        schema=schema,
        tentativas_por_modelo=tentativas_por_modelo,
        erros_anteriores=erros,
    )


def gerar_texto_com_metadados(
    prompt: str,
    tentativas_por_provedor: int = 2,
    provedores_excluidos: set[str] | None = None,
) -> dict:
    erros = []
    excluidos = {str(nome).strip().lower() for nome in (provedores_excluidos or set())}
    cadeia = [(nome, funcao) for nome, funcao in PROVEDORES if nome.lower() not in excluidos]
    if not cadeia:
        raise RuntimeError("Nenhum provedor de IA disponível após exclusões de recuperação.")
    for nome, funcao in cadeia:
        if _provedor_em_cooldown(nome):
            print(f"[LLM] Ignorando {nome}: provedor em cooldown nesta execução.")
            continue
        for tentativa in range(1, tentativas_por_provedor + 1):
            try:
                print(f"[LLM] (gerar_texto_com_metadados) Tentando {nome} (tentativa {tentativa}/{tentativas_por_provedor})...")
                inicio = time.monotonic()
                _registrar_inicio_provedor(nome, prompt)
                texto = funcao(prompt)
                tempo_ms = int((time.monotonic() - inicio) * 1000)
                if texto and texto.strip():
                    _registrar_sucesso_provedor(nome)
                    return {
                        "texto": texto.strip(),
                        "provedor": nome,
                        "modelo": MODELO_POR_PROVEDOR.get(nome, ""),
                        "tempo_ms": tempo_ms,
                    }
                raise RuntimeError("resposta vazia")
            except Exception as e:
                print(f"[LLM] (gerar_texto_com_metadados) {nome} falhou: {_sanitizar_erro_provedor(e)}")
                _registrar_falha_provedor(nome, e)
                erros.append(f"{nome} (tentativa {tentativa}): {_sanitizar_erro_provedor(e)}")
                if _erro_limite_provedor(e):
                    break
                if _erro_transitorio(e) and tentativa < tentativas_por_provedor:
                    _aguardar_retry(tentativa, e)
                    continue
                break

    raise RuntimeError("Todos os provedores falharam:\n" + "\n".join(erros))