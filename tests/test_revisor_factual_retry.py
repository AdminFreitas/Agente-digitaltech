from agents import revisor


def _artigo():
    return {
        "titulo": "Mudanças no mercado de tecnologia",
        "excerpt": "Uma análise baseada em fonte extraída.",
        "conteudo_markdown": (
            "A reportagem descreve mudanças recentes no mercado. "
            "Não há dados oficiais que indiquem se os preços continuarão elevados."
        ),
        "evidencias": [{
            "url": "https://example.com/reportagem",
            "url_canonica_fonte": "https://example.com/reportagem",
            "fonte_extraida": True,
            "conteudo_fonte": "A reportagem descreve mudanças recentes no mercado.",
            "titulo_fonte": "Reportagem de tecnologia",
        }],
    }


def _verificacao(aprovada):
    return {
        "estado": "ok",
        "aprovada": aprovada,
        "afirmacoes": [] if aprovada else [{
            "texto": "Não há dados oficiais que indiquem se os preços continuarão elevados.",
            "suportada": False,
            "fonte": "",
            "motivo": "A fonte não comprova a ausência de dados oficiais.",
        }],
    }


def test_revisor_corrige_afirmacao_negativa_sem_enfraquecer_verificacao(monkeypatch):
    artigo = _artigo()
    verificacoes = iter([
        _verificacao(False),  # verificação inicial
        _verificacao(False),  # após revisão editorial comum
        _verificacao(True),   # após correção factual direcionada
    ])
    prompts = []

    monkeypatch.setattr(revisor, "verificar_artigo", lambda _artigo: next(verificacoes))

    def gerar_texto(prompt):
        prompts.append(prompt)
        if len(prompts) == 1:
            return artigo["conteudo_markdown"]
        return "A reportagem descreve mudanças recentes no mercado."

    monkeypatch.setattr(revisor, "gerar_texto", gerar_texto)

    resultado = revisor.revisar_artigo(artigo)

    assert resultado["verificacao_factual"]["aprovada"] is True
    assert "Não há dados oficiais" not in resultado["conteudo_markdown"]
    assert len(prompts) == 2
    assert "não há dados oficiais" in prompts[1].lower()


def test_revisor_mantem_bloqueio_apos_limite_de_correcoes(monkeypatch):
    artigo = _artigo()
    verificacoes = iter([_verificacao(False)] * 4)
    chamadas = []

    monkeypatch.setattr(revisor, "verificar_artigo", lambda _artigo: next(verificacoes))

    def gerar_texto(prompt):
        chamadas.append(prompt)
        return artigo["conteudo_markdown"]

    monkeypatch.setattr(revisor, "gerar_texto", gerar_texto)

    resultado = revisor.revisar_artigo(artigo)

    assert resultado["verificacao_factual"]["estado"] == "ok"
    assert resultado["verificacao_factual"]["aprovada"] is False
    assert len(chamadas) == 3  # revisão comum + duas correções direcionadas
