"""
config.py — Configuração do publicador Facebook

Responsabilidade:
- Carregar credenciais e configurações da Página do Facebook (via Graph API do Meta).
- Não publica conteúdo.
- Não gera conteúdo.
- Não interfere no GitHub ou no blog.

Reaproveita o mesmo App do Meta criado para o Instagram (INSTRUCOES-META.md
do passo 1) -- é a mesma Graph API, só muda o endpoint e o tipo de token.
"""

import os
from pathlib import Path

from dotenv import load_dotenv


# ---------------------------------------------------------------------------
# Localização do .env
# ---------------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_PATH = PROJECT_ROOT / ".env"

load_dotenv(dotenv_path=ENV_PATH)


# ---------------------------------------------------------------------------
# Credenciais Facebook (Meta Graph API)
# ---------------------------------------------------------------------------

# IMPORTANTE: isto precisa ser um Page Access Token (token da Página),
# não um token de usuário. Um token de usuário não tem permissão para
# postar como a Página. Veja INSTRUCOES-META-FACEBOOK.md.
FACEBOOK_ACCESS_TOKEN = os.getenv("FACEBOOK_ACCESS_TOKEN", "").strip()

FACEBOOK_PAGE_ID = os.getenv("FACEBOOK_PAGE_ID", "").strip()

FACEBOOK_APP_SECRET = os.getenv("FACEBOOK_APP_SECRET", "").strip()


# ---------------------------------------------------------------------------
# Configurações da API
# ---------------------------------------------------------------------------

FACEBOOK_API_BASE_URL = "https://graph.facebook.com"

FACEBOOK_API_VERSION = "v21.0"


# ---------------------------------------------------------------------------
# Limite diário
# ---------------------------------------------------------------------------

# O Facebook não documenta um limite fixo de posts/dia para Páginas como
# o Instagram faz, mas publicar em excesso é sinal de spam para o
# algoritmo (e pode acionar revisão de conta). Mantemos o mesmo teto
# conservador usado nas outras redes.
MAX_POSTS_FACEBOOK_POR_DIA = int(
    os.getenv("MAX_POSTS_FACEBOOK_POR_DIA", "2")
)


def validar_configuracao() -> dict:
    """
    Verifica se as configurações mínimas para publicação estão disponíveis.
    """

    erros = []

    if not FACEBOOK_ACCESS_TOKEN:
        erros.append("FACEBOOK_ACCESS_TOKEN não configurado.")

    if not FACEBOOK_PAGE_ID:
        erros.append("FACEBOOK_PAGE_ID não configurado.")

    return {
        "ok": len(erros) == 0,
        "erros": erros,
    }
