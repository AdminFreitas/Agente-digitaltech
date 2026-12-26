from unittest.mock import Mock

import pytest

from social.linkedin.daily_limit import MAXIMO_TOTAL_DIA, reservar_cota_diaria


class FakeResult:
    def __init__(self, value):
        self.value = value

    def scalar_one(self):
        return self.value


class FakeDB:
    def __init__(self, site_count=0, radar_count=0):
        self.site_count = site_count
        self.radar_count = radar_count
        self.calls = []

    def execute(self, statement, params=None):
        sql = str(statement)
        self.calls.append((sql, params or {}))
        if "pg_advisory_xact_lock" in sql:
            return FakeResult(None)
        if "FROM social_publicacoes sp" in sql:
            return FakeResult(self.site_count)
        if "FROM radar_social_publications" in sql:
            return FakeResult(self.radar_count)
        raise AssertionError(f"Consulta inesperada: {sql}")


@pytest.mark.parametrize(
    ("site_count", "radar_count", "expected_total", "expected_available"),
    [(0, 0, 0, 2), (1, 0, 1, 1), (0, 1, 1, 1)],
)
def test_reserva_cota_soma_artigos_e_radar(
    site_count, radar_count, expected_total, expected_available
):
    db = FakeDB(site_count=site_count, radar_count=radar_count)

    result = reservar_cota_diaria(db, "radar")

    assert result["total_hoje"] == expected_total
    assert result["disponivel"] == expected_available
    assert result["publicacoes_site_hoje"] == site_count
    assert result["publicacoes_radar_hoje"] == radar_count
    assert "pg_advisory_xact_lock" in db.calls[0][0]
    assert all(call[1].get("fuso") == "America/Sao_Paulo" for call in db.calls[1:])


@pytest.mark.parametrize(("site_count", "radar_count"), [(2, 0), (1, 1), (0, 2), (3, 0)])
def test_reserva_bloqueia_terceira_publicacao_global(site_count, radar_count):
    db = FakeDB(site_count=site_count, radar_count=radar_count)

    with pytest.raises(RuntimeError, match="máximo de 2 publicações"):
        reservar_cota_diaria(db, "artigo")

    assert len(db.calls) == 3
    assert MAXIMO_TOTAL_DIA == 2


def test_categoria_invalida_nao_consulta_banco():
    db = Mock()

    with pytest.raises(ValueError, match="Categoria inválida"):
        reservar_cota_diaria(db, "categoria-desconhecida")

    db.execute.assert_not_called()
