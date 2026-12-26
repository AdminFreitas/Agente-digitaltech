from types import SimpleNamespace
from unittest.mock import patch

from pipeline.gerar_radar import _pesquisar_fontes_com_retry


def _evidencia(url, papel, conteudo):
    return {
        "url": url,
        "source_role": papel,
        "fonte_extraida": True,
        "conteudo_fonte": conteudo,
    }


def test_radar_busca_segunda_fonte_independente_antes_de_bloquear():
    iniciais = [
        _evidencia(
            "https://github.com/acme/projeto",
            "primary",
            "Documentação oficial do projeto com descrição técnica, histórico de alterações e contexto suficiente para verificar a implementação.",
        ),
        _evidencia(
            "https://revista.example.org/acme",
            "independent",
            "Publicação editorial independente que descreve a atualização técnica, apresenta contexto próprio e confirma os detalhes observados.",
        ),
    ]
    segunda_independente = _evidencia(
        "https://security.example.net/acme",
        "independent",
        "Análise de segurança publicada por outra organização, com apuração própria, detalhes técnicos verificáveis e confirmação independente da alteração.",
    )

    with patch(
        "pipeline.gerar_radar.pesquisador._descobrir_e_extrair_fontes",
        return_value=([segunda_independente], []),
    ) as descoberta:
        evidencias, validacao, erros, tentativas = _pesquisar_fontes_com_retry(
            "Acme projeto",
            [SimpleNamespace(title="Atualização do Acme")],
            iniciais,
        )

    assert validacao["aprovada"] is True
    assert validacao["total_grupos_independentes"] == 2
    assert len(evidencias) == 3
    assert erros == []
    assert tentativas == 1
    descoberta.assert_called_once()


def test_radar_bloqueia_pauta_quando_retentativas_nao_encontram_segunda_fonte():
    iniciais = [
        _evidencia(
            "https://github.com/acme/projeto",
            "primary",
            "Documentação oficial do projeto com descrição técnica, histórico de alterações e contexto suficiente para verificar a implementação.",
        ),
        _evidencia(
            "https://revista.example.org/acme",
            "independent",
            "Publicação editorial independente que descreve a atualização técnica, apresenta contexto próprio e confirma os detalhes observados.",
        ),
    ]

    with patch(
        "pipeline.gerar_radar.pesquisador._descobrir_e_extrair_fontes",
        side_effect=[
            ([], ["falha_google_news"]),
            ([], ["feed_sem_fontes_novas"]),
        ],
    ) as descoberta:
        evidencias, validacao, erros, tentativas = _pesquisar_fontes_com_retry(
            "Acme projeto",
            [SimpleNamespace(title="Atualização do Acme")],
            iniciais,
            max_tentativas=2,
        )

    assert validacao["aprovada"] is False
    assert validacao["total_grupos_independentes"] == 1
    assert tentativas == 2
    assert erros == ["falha_google_news", "feed_sem_fontes_novas"]
    assert len(evidencias) == 2
    assert descoberta.call_count == 2

def test_radar_pesquisa_complementar_mesmo_sem_extracao_inicial():
    fontes_descobertas = [
        _evidencia(
            "https://github.com/acme/projeto",
            "primary",
            "Documentação oficial do projeto com descrição técnica, histórico de alterações e contexto suficiente para verificar a implementação.",
        ),
        _evidencia(
            "https://revista.example.org/acme",
            "independent",
            "Publicação editorial independente que descreve a atualização técnica, apresenta contexto próprio e confirma os detalhes observados.",
        ),
        _evidencia(
            "https://security.example.net/acme",
            "independent",
            "Análise de segurança publicada por outra organização, com apuração própria, detalhes técnicos verificáveis e confirmação independente da alteração.",
        ),
    ]

    with patch(
        "pipeline.gerar_radar.pesquisador._descobrir_e_extrair_fontes",
        return_value=(fontes_descobertas, []),
    ) as descoberta:
        evidencias, validacao, erros, tentativas = _pesquisar_fontes_com_retry(
            "Acme projeto",
            [SimpleNamespace(title="Atualização do Acme")],
            [],
        )

    assert validacao["aprovada"] is True
    assert len(evidencias) == 3
    assert erros == []
    assert tentativas == 1
    descoberta.assert_called_once()
