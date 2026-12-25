from unittest.mock import Mock

from repositories.artigo_repository import ArtigoRepository


def test_criar_persists_markdown_without_duplicate_html():
    db = Mock()
    db.execute.return_value.fetchone.return_value = (321,)
    repository = ArtigoRepository(db)
    body = "# Conteúdo principal\n\nTexto em Markdown."

    article_id = repository.criar(
        slug="conteudo-enxuto",
        titulo="Conteúdo enxuto",
        categoria_id=1,
        resumo="Resumo",
        conteudo_markdown=body,
        status="rascunho",
    )

    statement = db.execute.call_args.args[0].text
    params = db.execute.call_args.args[1]
    assert article_id == 321
    assert ":conteudo_md, :conteudo_html" in statement
    assert params["conteudo_md"] == body
    assert params["conteudo_html"] == ""
    db.commit.assert_called_once()


def test_update_clears_legacy_html_when_markdown_changes():
    db = Mock()
    repository = ArtigoRepository(db)
    body = "## Conteúdo atualizado"

    repository.atualizar(321, {"conteudo_md": body})

    statement = db.execute.call_args.args[0].text
    params = db.execute.call_args.args[1]
    assert "conteudo_html = :conteudo_html" in statement
    assert params["conteudo_md"] == body
    assert params["conteudo_html"] == ""
    db.commit.assert_called_once()
