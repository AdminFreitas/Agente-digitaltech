from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from services import automatic_publication as journal


class FakeResult:
    def __init__(self, row=None, rows=None):
        self.row = row
        self.rows = rows or []

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.rows


def test_iniciar_execucao_registra_tipo_e_slug_e_confirma():
    db = MagicMock()
    db.execute.return_value = FakeResult(row=(17,))

    run_id = journal.iniciar_execucao(db, "artigo", "artigo-de-teste")

    assert run_id == 17
    params = db.execute.call_args.args[1]
    assert params == {"tipo": "artigo", "slug": "artigo-de-teste"}
    assert "ON CONFLICT (content_type, slug)" in str(db.execute.call_args.args[0])
    db.commit.assert_called_once()


@pytest.mark.parametrize("content_type", ["manual", "", None])
def test_iniciar_execucao_rejeita_tipo_fora_da_lista(content_type):
    with pytest.raises(ValueError, match="Tipo de publicação automática inválido"):
        journal.iniciar_execucao(MagicMock(), content_type, "slug-valido")


def test_iniciar_execucao_rejeita_slug_vazio():
    with pytest.raises(ValueError, match="Slug obrigatório"):
        journal.iniciar_execucao(MagicMock(), "artigo", "  ")


def test_marcar_publicada_confirma_estado():
    db = MagicMock()

    journal.marcar_publicada(db, 9)

    sql = str(db.execute.call_args.args[0])
    assert "status = 'published'" in sql
    assert db.execute.call_args.args[1] == {"id": 9}
    db.commit.assert_called_once()


def test_marcar_pendente_sanitiza_credenciais_e_limita_tamanho():
    db = MagicMock()

    journal.marcar_pendente(
        db,
        12,
        "Bearer abc123 token=segredo https://api.exemplo.test/path?key=segredo",
    )

    params = db.execute.call_args.args[1]
    assert "abc123" not in params["erro"]
    assert "segredo" not in params["erro"]
    assert "[REDACTED]" in params["erro"]
    db.commit.assert_called_once()


def test_vincular_conteudo_nao_commita_transacao_do_registro():
    db = MagicMock()

    journal.vincular_conteudo(db, 3, 81)

    assert db.execute.call_args.args[1] == {
        "content_id": 81,
        "id": 3,
    }
    db.commit.assert_not_called()


def test_recuperacao_publica_artigo_automatico_pendente():
    db = MagicMock()
    with (
        patch.object(
            journal,
            "_reservar_pendentes",
            return_value=[{"id": 5, "content_id": 81, "slug": "artigo-pendente"}],
        ),
        patch.object(journal, "SessionLocal", return_value=db),
        patch(
            "repositories.artigo_repository.ArtigoRepository"
        ) as repo_class,
        patch("agents.publisher.publicar") as publicar,
    ):
        repo_class.return_value.buscar_por_id.return_value = SimpleNamespace(
            status="rascunho"
        )

        resultado = journal.recuperar_publicacoes_pendentes("artigo")

    publicar.assert_called_once_with(db, 81)
    assert resultado == {
        "recuperadas": ["artigo-pendente"],
        "falhas": [],
    }
    db.commit.assert_called_once()
    db.close.assert_called_once()


def test_recuperacao_nao_republica_conteudo_ja_publicado():
    db = MagicMock()
    with (
        patch.object(
            journal,
            "_reservar_pendentes",
            return_value=[{"id": 6, "content_id": 82, "slug": "ja-publicado"}],
        ),
        patch.object(journal, "SessionLocal", return_value=db),
        patch(
            "repositories.artigo_repository.ArtigoRepository"
        ) as repo_class,
        patch("agents.publisher.publicar") as publicar,
    ):
        repo_class.return_value.buscar_por_id.return_value = SimpleNamespace(
            status="publicado"
        )

        resultado = journal.recuperar_publicacoes_pendentes("artigo")

    publicar.assert_not_called()
    assert resultado["recuperadas"] == ["ja-publicado"]
    assert resultado["falhas"] == []


def test_recuperacao_de_noticia_usa_publicador_de_noticias():
    db = MagicMock()
    with (
        patch.object(
            journal,
            "_reservar_pendentes",
            return_value=[{"id": 7, "content_id": 91, "slug": "noticia-pendente"}],
        ),
        patch.object(journal, "SessionLocal", return_value=db),
        patch(
            "repositories.noticia_repository.NoticiaRepository"
        ) as repo_class,
        patch("agents.publisher.publicar_noticia") as publicar_noticia,
    ):
        repo_class.return_value.buscar_por_id.return_value = SimpleNamespace(
            status="rascunho"
        )

        resultado = journal.recuperar_publicacoes_pendentes("noticia")

    publicar_noticia.assert_called_once_with(db, 91)
    assert resultado["recuperadas"] == ["noticia-pendente"]


def test_recuperacao_registra_falha_e_deixa_execucao_pendente():
    db = MagicMock()
    with (
        patch.object(
            journal,
            "_reservar_pendentes",
            return_value=[{"id": 8, "content_id": 92, "slug": "artigo-com-falha"}],
        ),
        patch.object(journal, "SessionLocal", return_value=db),
        patch(
            "repositories.artigo_repository.ArtigoRepository"
        ) as repo_class,
        patch("agents.publisher.publicar", side_effect=RuntimeError("GitHub indisponível")),
    ):
        repo_class.return_value.buscar_por_id.return_value = SimpleNamespace(
            status="rascunho"
        )

        resultado = journal.recuperar_publicacoes_pendentes("artigo")

    assert resultado["recuperadas"] == []
    assert resultado["falhas"][0]["slug"] == "artigo-com-falha"
    assert db.execute.call_count >= 1
    db.close.assert_called_once()
