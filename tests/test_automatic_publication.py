from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.exc import IntegrityError

from services import automatic_publication as journal
from repositories.artigo_repository import ArtigoRepository
from repositories.noticia_repository import NoticiaRepository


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
    sql = str(db.execute.call_args.args[0])
    assert "ON CONFLICT (content_type, slug)" in sql
    assert "DO UPDATE" in sql
    assert "content_id IS NULL" in sql
    assert "content_type = EXCLUDED.content_type" in sql
    db.commit.assert_called_once()


def test_iniciar_execucao_bloqueia_slug_ja_registrado_sem_liberar_lease():
    db = MagicMock()
    db.execute.return_value = FakeResult(row=None)

    with pytest.raises(RuntimeError, match="publicacao_automatica_ja_registrada_para_slug"):
        journal.iniciar_execucao(db, "artigo", "artigo-em-processamento")

    sql = str(db.execute.call_args.args[0])
    assert "ON CONFLICT (content_type, slug)" in sql
    assert "status = 'failed'" in sql
    assert "content_id IS NULL" in sql
    db.commit.assert_not_called()


def test_iniciar_execucao_reaproveita_falha_sem_conteudo():
    db = MagicMock()
    db.execute.return_value = FakeResult(row=(18,))

    run_id = journal.iniciar_execucao(db, "artigo", "artigo-com-falha-de-persistencia")

    sql = str(db.execute.call_args.args[0])
    assert run_id == 18
    assert "DO UPDATE" in sql
    assert "status = 'pending'" in sql
    assert "automatic_publication_runs.status = 'failed'" in sql
    assert "automatic_publication_runs.content_id IS NULL" in sql
    assert "created_at = NOW()" in sql
    db.commit.assert_called_once()


def test_falha_pre_persistencia_libera_journal_sem_conteudo():
    db = MagicMock()

    journal.marcar_falha_sem_conteudo(db, 21, "falha simulada")

    sql = str(db.execute.call_args.args[0])
    assert "status = 'failed'" in sql
    assert "content_id IS NULL" in sql
    assert db.execute.call_args.args[1] == {
        "id": 21,
        "erro": "falha simulada",
    }
    db.commit.assert_called_once()


def test_lease_supera_timeout_maximo_dos_workflows():
    assert journal.LEASE_MINUTOS > 45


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
    db.execute.return_value.rowcount = 1

    journal.vincular_conteudo(db, 3, 81)

    assert db.execute.call_args.args[1] == {
        "content_id": 81,
        "id": 3,
        "lease_minutos": journal.LEASE_MINUTOS,
    }
    sql = str(db.execute.call_args.args[0])
    assert "status = 'processing'" in sql
    assert "GREATEST(attempts, 1)" in sql
    assert "lease_until" in sql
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


def test_artigo_vincula_journal_antes_do_commit():
    db = MagicMock()
    db.execute.side_effect = [
        FakeResult(row=(123,)),
        SimpleNamespace(rowcount=1),
    ]

    artigo_id = ArtigoRepository(db).criar(
        slug="artigo-automatico",
        titulo="Artigo automático",
        categoria_id=1,
        resumo="Resumo",
        conteudo_markdown="Conteúdo validado",
        imagem_url="https://cdn.exemplo.test/capa.jpg",
        automatic_run_id=44,
    )

    assert artigo_id == 123
    assert db.execute.call_count == 2
    assert "content_type='artigo'" in str(db.execute.call_args_list[1].args[0])
    assert "status='processing'" in str(db.execute.call_args_list[1].args[0])
    assert "lease_until=NOW()" in str(db.execute.call_args_list[1].args[0])
    assert db.execute.call_args_list[1].args[1] == {
        "content_id": 123,
        "run_id": 44,
    }
    db.commit.assert_called_once()


def test_investigacao_vincula_journal_na_mesma_transacao():
    db = MagicMock()
    db.execute.side_effect = [
        FakeResult(row=SimpleNamespace(id=124, status="rascunho")),
        SimpleNamespace(rowcount=1),
    ]

    resultado = ArtigoRepository(db).salvar_investigacao(
        slug="investigacao-automatica",
        titulo="Investigação automática",
        categoria_id=2,
        resumo="Resumo",
        conteudo_markdown="Conteúdo validado",
        subtitulo=None,
        fontes=[{"url": "https://fonte-primaria.test"}],
        evidencias=[{"url": "https://fonte-primaria.test", "hash": "abc"}],
        editoria_destaque=False,
        imagem_url="https://cdn.exemplo.test/capa.jpg",
        imagem_alt="Capa de investigação digital",
        automatic_run_id=45,
    )

    assert resultado == {"id": 124, "status": "rascunho"}
    assert db.execute.call_count == 2
    assert "content_type='investigacao'" in str(db.execute.call_args_list[1].args[0])
    assert "status='processing'" in str(db.execute.call_args_list[1].args[0])
    assert "lease_until=NOW()" in str(db.execute.call_args_list[1].args[0])
    db.commit.assert_called_once()
    db.rollback.assert_not_called()


def test_investigacao_rejeita_slug_de_artigo_existente_sem_atualiza_lo():
    db = MagicMock()
    artigo_publicado = {
        "id": 77,
        "slug": "artigo-ja-publicado",
        "titulo": "Artigo publicado original",
        "resumo": "Resumo original",
        "status": "publicado",
    }

    def rejeitar_colisao(statement, params):
        sql = str(statement).upper()
        assert "INSERT INTO ARTIGOS" in sql
        assert "ON CONFLICT" not in sql
        assert "DO UPDATE" not in sql
        assert params["slug"] == artigo_publicado["slug"]
        raise IntegrityError(
            str(statement),
            params,
            Exception("duplicate key value violates unique constraint artigos_slug_key"),
        )

    db.execute.side_effect = rejeitar_colisao

    with pytest.raises(IntegrityError):
        ArtigoRepository(db).salvar_investigacao(
            slug="artigo-ja-publicado",
            titulo="Investigação que colide",
            categoria_id=2,
            resumo="Resumo novo",
            conteudo_markdown="Conteúdo novo",
            subtitulo=None,
            fontes=[{"url": "https://fonte-primaria.test"}],
            evidencias=[{"url": "https://fonte-primaria.test", "hash": "abc"}],
            editoria_destaque=False,
            imagem_url="https://cdn.exemplo.test/capa-nova.jpg",
            imagem_alt="Capa nova",
        )

    assert artigo_publicado == {
        "id": 77,
        "slug": "artigo-ja-publicado",
        "titulo": "Artigo publicado original",
        "resumo": "Resumo original",
        "status": "publicado",
    }
    db.commit.assert_not_called()
    db.rollback.assert_called_once()


def test_noticia_vincula_journal_na_transacao_que_grava_imagem():
    db = MagicMock()
    db.execute.side_effect = [
        FakeResult(rows=[SimpleNamespace(id=1, nome="Tecnologia")]),
        FakeResult(row=(125,)),
        MagicMock(),
        MagicMock(),
        SimpleNamespace(rowcount=1),
    ]

    noticia_id = NoticiaRepository(db).criar(
        slug="noticia-automatica",
        titulo="Notícia automática",
        categoria="Tecnologia",
        resumo="Resumo",
        conteudo="Conteúdo validado",
        url_fonte="https://fonte.test/noticia",
        imagem_url="https://cdn.exemplo.test/noticia.jpg",
        imagem_alt="Capa da notícia automática",
        imagem_fonte="Fonte licenciada",
        automatic_run_id=46,
    )

    assert noticia_id == 125
    assert db.execute.call_count == 5
    assert "content_type='noticia'" in str(db.execute.call_args_list[4].args[0])
    assert "status='processing'" in str(db.execute.call_args_list[4].args[0])
    assert "lease_until=NOW()" in str(db.execute.call_args_list[4].args[0])
    db.commit.assert_called_once()
