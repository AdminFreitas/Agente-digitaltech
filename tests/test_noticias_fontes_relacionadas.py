from agents.editor_chefe import EditorChefe
from agents.pesquisador import CandidatoNoticia, _deduplicar_por_similaridade


def test_deduplicacao_preserva_url_de_veiculo_independente():
    titulo = "Microsoft corrige vulnerabilidade crítica no Windows"
    principal = CandidatoNoticia(
        titulo=titulo,
        resumo="Atualização de segurança para o Windows.",
        fonte="Microsoft Security Blog",
        link="https://www.microsoft.com/security/blog/2026/12/26/windows-fix/",
        confiabilidade=95,
    )
    independente = CandidatoNoticia(
        titulo=titulo,
        resumo="Cobertura independente da atualização de segurança.",
        fonte="Ars Technica",
        link="https://arstechnica.com/security/2026/12/windows-security-update/",
        confiabilidade=75,
    )

    resultado = _deduplicar_por_similaridade([principal, independente])

    assert len(resultado) == 1
    assert resultado[0].link == principal.link
    assert any(
        fonte.get("link") == independente.link
        for fonte in resultado[0].fontes_adicionais
    )
    assert resultado[0].total_fontes == 2


def test_editor_chefe_propaga_fontes_adicionais_ate_item_de_pauta():
    url_principal = "https://www.microsoft.com/security/blog/2026/12/26/windows-fix/"
    url_secundaria = "https://arstechnica.com/security/2026/12/windows-security-update/"
    candidato = {
        "titulo": "Microsoft corrige vulnerabilidade crítica no Windows",
        "resumo": "Atualização de segurança para o Windows.",
        "fonte": "Microsoft Security Blog",
        "link": url_principal,
        "fontes_adicionais": [{
            "fonte": "Ars Technica",
            "titulo": "Cobertura independente da atualização",
            "link": url_secundaria,
        }],
    }

    pauta = EditorChefe().montar_pauta([candidato], "Tecnologia")

    assert len(pauta) == 1
    assert url_secundaria in pauta[0].links_relacionados
