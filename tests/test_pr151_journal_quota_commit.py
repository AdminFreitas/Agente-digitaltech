from unittest.mock import MagicMock, patch

from services import automatic_publication as journal


def test_iniciar_execucao_confirma_reserva_diaria_sem_journal():
    db = MagicMock()

    with patch.object(journal, "_journal_disponivel", return_value=False):
        run_id = journal.iniciar_execucao(db, "artigo", "artigo-sem-journal")

    assert run_id is None
    db.commit.assert_called_once()
    db.execute.assert_not_called()
