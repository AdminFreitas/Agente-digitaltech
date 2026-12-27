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
import random
import sys
from datetime import datetime

from sqlalchemy import text

from config.database import SessionLocal
from agents import pesquisador
from repositories.artigo_repository import ArtigoRepository
from pipeline.gerar_artigos import gerar_e_processar_artigo
from pipeline.gerar_noticias import SemNoticiaNova, gerar_e_processar_noticia
from editorial.discovery import carregar_topicos_last30days, selecionar_topicos_artigo
from services.daily_publication_limits import LimiteDiarioAtingido, data_local_referencia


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



def _artigo_ja_publicado_hoje() -> bool:
    """Confirma se a cota diária de artigos já foi consumida por publicação confirmada."""
    db = SessionLocal()
    try:
        return bool(db.execute(
            text("""
                SELECT EXISTS (
                    SELECT 1
                    FROM public.daily_publication_reservations
                    WHERE channel = 'site'
                      AND category = 'artigo'
                      AND local_date = :dia
                      AND status = 'published'
                )
            """),
            {"dia": data_local_referencia()},
        ).scalar_one())
    finally:
        db.close()


def _falha_pesquisa_recuperavel(erro: Exception) -> bool:
    """Permite nova pauta somente quando a falha ocorreu antes da geração editorial."""
    mensagem = str(erro).casefold()
    marcadores = (
        "pesquisa_insuficiente",
        "erro_extracao",
        "erro_descoberta",
        "falha_na_descoberta_de_fontes",
        "fontes_tematicamente_insuficientes",
        "pauta_repetida_antes_da_geracao",
    )
    return any(marcador in mensagem for marcador in marcadores)


def rodar_artigo(publicar: bool | None = None) -> bool:
    """
    Gera um artigo evergreen. Se a pesquisa da pauta falhar antes da geração,
    tenta até duas pautas alternativas da mesma categoria. Falhas posteriores
    não são repetidas para evitar duplicidade ou publicação incerta.
    """
    publicar_imediatamente = (
        PUBLICAR_IMEDIATAMENTE if publicar is None else publicar
    )

    categoria = random.choice(CATEGORIAS_ARTIGOS)
    temas_recentes = _buscar_temas_recentes(limite=30)
    try:
        sinais_recentes = carregar_topicos_last30days(os.getenv('ARTIGOS_LAST30DAYS_JSON'))
        tendencias = selecionar_topicos_artigo(sinais_recentes, categoria)
        _log(f'Sinais Last30Days: {len(tendencias)} tópico(s) alinhado(s) à categoria {categoria}.')
    except Exception as erro:
        _log(f'AVISO: Last30Days indisponível para artigos: {erro}')
        tendencias = []

    try:
        tema = pesquisador.sugerir_tema(
            categoria,
            temas_recentes=temas_recentes,
            tendencias=tendencias,
        )
    except Exception as erro:
        _log(f"FALHA ao sugerir tema: {erro}")
        return False

    temas_tentados = []
    for tentativa in range(3):
        _log(f"Tema sugerido ({categoria}) — tentativa {tentativa + 1}/3: {tema}")

        try:
            resultado = gerar_e_processar_artigo(
                tema,
                categoria,
                publicar_imediatamente=publicar_imediatamente,
            )
            _log(f"Artigo OK: {resultado}")
            if publicar_imediatamente and resultado.get("status") != "publicado":
                _log(
                    "FALHA: o pipeline terminou sem confirmar status='publicado'; "
                    f"status_recebido={resultado.get('status')!r}"
                )
                return False
            return True

        except LimiteDiarioAtingido as erro:
            try:
                ja_publicado = _artigo_ja_publicado_hoje()
            except Exception as consulta_erro:
                _log(f"FALHA ao confirmar a cota diária do artigo: {consulta_erro}")
                return False
            if ja_publicado:
                _log(
                    "Cota diária já consumida por artigo publicado; "
                    "tentativa de recuperação encerrada sem duplicar conteúdo."
                )
                return True
            _log(
                "FALHA: cota diária reservada ou indeterminada sem publicação "
                f"confirmada; requer recuperação: {erro}"
            )
            return False

        except Exception as erro:
            _log(f"FALHA ao gerar artigo: {erro}")
            if not _falha_pesquisa_recuperavel(erro) or tentativa >= 2:
                return False

            temas_tentados.append(tema)
            try:
                tema_alternativo = pesquisador.sugerir_tema(
                    categoria,
                    temas_recentes=[*temas_recentes, *temas_tentados],
                    tendencias=[],
                )
            except Exception as erro_tema:
                _log(f"FALHA ao sugerir pauta alternativa: {erro_tema}")
                return False

            if not tema_alternativo or tema_alternativo in temas_tentados:
                _log("FALHA: não há outra pauta distinta disponível para pesquisa.")
                return False

            tema = tema_alternativo
            _log(
                "Pesquisa insuficiente; nenhuma gravação/publicação foi iniciada. "
                "Tentando outra pauta da mesma categoria."
            )

    return False

def _noticia_ja_publicada_hoje() -> bool:
    """Confirma se a cota diária de notícias foi consumida por publicação confirmada."""
    db = SessionLocal()
    try:
        return bool(db.execute(
            text("""
                SELECT EXISTS (
                    SELECT 1
                    FROM public.daily_publication_reservations
                    WHERE channel = 'site'
                      AND category = 'noticia'
                      AND local_date = :dia
                      AND status = 'published'
                )
            """),
            {"dia": data_local_referencia()},
        ).scalar_one())
    finally:
        db.close()


def rodar_noticia(publicar: bool | None = None) -> bool:
    """
    Gera uma notícia via RSS. Retorna True em sucesso — inclusive
    quando não havia novidade ou a publicação do dia já foi confirmada.
    Uma reserva pendente/indeterminada sem publicação confirmada continua
    sendo falha, para impedir uma segunda publicação no mesmo dia.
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

    except LimiteDiarioAtingido as e:
        try:
            ja_publicada = _noticia_ja_publicada_hoje()
        except Exception as consulta_erro:
            _log(f"FALHA ao confirmar a cota diária da notícia: {consulta_erro}")
            return False
        if ja_publicada:
            _log(
                "Cota diária já consumida por notícia publicada; "
                "execução de recuperação encerrada sem duplicar conteúdo."
            )
            return True
        _log(
            "FALHA: cota diária reservada ou indeterminada sem publicação "
            f"confirmada; requer recuperação antes de nova tentativa: {e}"
        )
        return False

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