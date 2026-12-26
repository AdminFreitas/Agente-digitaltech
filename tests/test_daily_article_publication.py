from unittest.mock import patch

import rodar_agente
from services.daily_publication_limits import LimiteDiarioAtingido


def _preparar_contexto():
    return (
        patch.object(rodar_agente.random, "choice", return_value="Cibersegurança"),
        patch.object(rodar_agente, "_buscar_temas_recentes", return_value=[]),
        patch.object(rodar_agente, "carregar_topicos_last30days", return_value=[]),
        patch.object(rodar_agente, "selecionar_topicos_artigo", return_value=[]),
        patch.object(rodar_agente.pesquisador, "sugerir_tema", return_value="Tema de teste"),
    )


def test_segunda_execucao_diaria_encerra_sem_duplicar_artigo_publicado():
    patches = _preparar_contexto()
    with (
        patches[0], patches[1], patches[2], patches[3], patches[4],
        patch.object(
            rodar_agente,
            "gerar_e_processar_artigo",
            side_effect=LimiteDiarioAtingido("limite_diario_atingido"),
        ),
        patch.object(rodar_agente, "_artigo_ja_publicado_hoje", return_value=True),
    ):
        assert rodar_agente.rodar_artigo() is True


def test_cota_reservada_sem_publicacao_confirmada_permanece_falha():
    patches = _preparar_contexto()
    with (
        patches[0], patches[1], patches[2], patches[3], patches[4],
        patch.object(
            rodar_agente,
            "gerar_e_processar_artigo",
            side_effect=LimiteDiarioAtingido("reserva_indeterminada"),
        ),
        patch.object(rodar_agente, "_artigo_ja_publicado_hoje", return_value=False),
    ):
        assert rodar_agente.rodar_artigo() is False


def test_execucao_diaria_nao_considera_rascunho_como_publicacao():
    patches = _preparar_contexto()
    with (
        patches[0], patches[1], patches[2], patches[3], patches[4],
        patch.object(
            rodar_agente,
            "gerar_e_processar_artigo",
            return_value={"status": "rascunho", "slug": "artigo-teste"},
        ),
    ):
        assert rodar_agente.rodar_artigo() is False
