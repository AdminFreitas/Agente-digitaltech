"""
scripts/rodar_agente.py — Ponto de entrada para automação via cron local

Gera e publica um artigo e/ou uma notícia por execução. Publica
imediatamente por padrão (PUBLICAR_IMEDIATAMENTE = True) — pensado
pra rodar sem supervisão. Se preferir revisar antes de publicar,
troque PUBLICAR_IMEDIATAMENTE para False abaixo e publique manualmente
depois (POST /artigos/publicar/{id} ou /noticias/publicar/{id}).

rodar_artigo() e rodar_noticia() também são importadas por
pipeline/workflow.py (ponto de entrada do GitHub Actions self-hosted
runner) — é a MESMA lógica pros dois jeitos de disparar o agente, pra
nunca ter dois comportamentos diferentes do mesmo pipeline por estarem
implementados em dois lugares separados.

Uso (linha de comando):
    python -m scripts.rodar_agente --artigo
    python -m scripts.rodar_agente --noticia
    python -m scripts.rodar_agente --artigo --noticia

Cada geração abre suas próprias sessões curtas do banco internamente
(gerar_artigos.py e gerar_noticias.py já cuidam disso) — este script
só abre sessão diretamente para ler os títulos recentes usados como
contexto do sugerir_tema(), e fecha essa sessão logo em seguida.
"""

import argparse
import os
import sys
from datetime import datetime

from config.database import SessionLocal
from agents import pesquisador
from repositories.artigo_repository import ArtigoRepository
from pipeline.gerar_artigos import gerar_e_processar_artigo
from pipeline.gerar_noticias import SemNoticiaNova, gerar_e_processar_noticia
from editorial.discovery import carregar_topicos_last30days, selecionar_topicos_artigo
from editorial.evergreen_strategy import selecionar_categoria_evergreen, construir_estrategia_evergreen


PUBLICAR_IMEDIATAMENTE = True

CATEGORIAS_ARTIGOS = [
    "Inteligência Artificial",
    "Programação",
    "Banco de Dados",
    "Cibersegurança",
    "Cloud e DevOps",
    "Desenvolvimento Web",
    "Engenharia de Software",
    # Lançamentos de hardware, gadgets e modelos de dispositivos são pauta do Radar Tech.
    # A categoria Hardware sai da seleção automática de artigos evergreen para evitar
    # que notícias/comparativos de produtos sejam publicados no blog de artigos.
    "Open Source",
    "Carreira",
]


def _log(mensagem: str) -> None:
    agora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{agora}] {mensagem}", flush=True)


def _buscar_temas_recentes(limite: int = 30) -> list[str]:
    """
    Busca os títulos mais recentes no banco para servir de contexto ao
    sugerir_tema() (evita repetir assunto). Protegido por try/except
    porque a assinatura exata de ArtigoRepository.listar_todos() ainda
    não foi confirmada — se ela não aceitar 'limite', ou qualquer outra
    coisa falhar aqui, a geração do artigo não deve travar por causa
    disso, só perde o contexto de "não repita esses temas".
    """
    db = SessionLocal()
    try:
        artigos = ArtigoRepository(db).listar_todos(limite=limite)
        return [a.titulo for a in artigos]
    except TypeError as e:
        _log(
            f"AVISO: listar_todos() não aceitou 'limite' ({e}) — "
            "seguindo sem temas recentes"
        )
        return []
    except Exception as e:
        _log(
            f"AVISO: falha ao buscar temas recentes ({e}) — "
            "seguindo sem temas recentes"
        )
        return []
    finally:
        db.close()


def _buscar_catalogo_artigos(limite: int = 200) -> list[dict] | None:
    """Lê o catálogo atual para orientar cobertura editorial e links."""
    db = SessionLocal()
    try:
        return ArtigoRepository(db).listar_catalogo_publicado_para_links(limite=limite)
    except Exception as erro:
        _log(f"ERRO: catálogo editorial indisponível: {erro}")
        return None
    finally:
        db.close()

def rodar_artigo(publicar: bool | None = None) -> bool:
    """
    Gera um artigo evergreen. Retorna True em sucesso, False em falha
    real — nunca lança exceção, quem chama decide o que fazer com o
    resultado (ex.: exit code pro cron/GitHub Actions perceber falha).
    """
    publicar_imediatamente = (
        PUBLICAR_IMEDIATAMENTE if publicar is None else publicar
    )

    catalogo = _buscar_catalogo_artigos(limite=200)
    if catalogo is None:
        _log('Geração cancelada: não foi possível ler o catálogo publicado com segurança.')
        return False
    categoria = selecionar_categoria_evergreen(CATEGORIAS_ARTIGOS, catalogo)
    temas_recentes = [str(item.get('titulo') or '') for item in catalogo[:30]]
    sinais_recentes = []
    try:
        sinais_recentes = carregar_topicos_last30days(os.getenv('ARTIGOS_LAST30DAYS_JSON'))
        tendencias = selecionar_topicos_artigo(sinais_recentes, categoria)
        _log(f'Sinais Last30Days: {len(tendencias)} tópico(s) alinhado(s) à categoria {categoria}.')
    except Exception as erro:
        _log(f'AVISO: Last30Days indisponível para artigos: {erro}')
        tendencias = []

    estrategia = construir_estrategia_evergreen(categoria, catalogo, tendencias)
    _log(f"Cluster editorial prioritário: {estrategia.get('cluster_prioritario') or 'não definido'}; lacunas: {estrategia.get('lacunas_catalogo') or []}")

    try:
        tema = pesquisador.sugerir_tema(
            categoria,
            temas_recentes=temas_recentes,
            tendencias=tendencias,
            estrategia=estrategia,
        )
    except Exception as e:
        _log(f"FALHA ao sugerir tema: {e}")
        return False

    _log(f"Tema sugerido ({categoria}): {tema}")

    try:
        resultado = gerar_e_processar_artigo(
            tema,
            categoria,
            publicar_imediatamente=publicar_imediatamente,
        )
        _log(f"Artigo OK: {resultado}")

        return True

    except Exception as e:
        _log(f"FALHA ao gerar artigo: {e}")
        return False


def rodar_noticia(publicar: bool | None = None) -> bool:
    """
    Gera uma notícia via RSS. Retorna True em sucesso — inclusive
    quando não havia nada de novo pra gerar (ValueError esperado do
    pipeline: feeds sem novidade, tudo duplicado etc. — isso não é uma
    falha real). Só retorna False em erro inesperado.
    """
    publicar_imediatamente = (
        PUBLICAR_IMEDIATAMENTE if publicar is None else publicar
    )

    try:
        resultado = gerar_e_processar_noticia(
            publicar_imediatamente=publicar_imediatamente
        )
        _log(f"Notícia OK: {resultado}")

        return True

    except SemNoticiaNova as e:
        _log(f"Sem notícia nova: {e}")
        return True

    except Exception as e:
        _log(f"FALHA ao gerar notícia: {e}")
        return False


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Gera artigo e/ou notícia — para uso via cron."
    )
    parser.add_argument(
        "--artigo",
        action="store_true",
        help="Gera um artigo evergreen",
    )
    parser.add_argument(
        "--noticia",
        action="store_true",
        help="Gera uma notícia via RSS",
    )

    args = parser.parse_args()

    if not args.artigo and not args.noticia:
        parser.error("Use --artigo, --noticia, ou os dois.")

    ok_artigo = True
    ok_noticia = True

    if args.artigo:
        ok_artigo = rodar_artigo()

    if args.noticia:
        ok_noticia = rodar_noticia()

    sys.exit(0 if (ok_artigo and ok_noticia) else 1)