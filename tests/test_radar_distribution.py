from unittest.mock import Mock

from social.radar_distribution import distribuir_radar
from social.radar_publishers import ResultadoPublicacaoIndeterminado


class FakeResult:
    def __init__(self, rows=None, scalar=None):
        self.rows = rows or []
        self.scalar_value = scalar

    def mappings(self):
        return self

    def all(self):
        return self.rows

    def scalar(self):
        return self.scalar_value

    def scalar_one(self):
        return self.scalar_value


class FakeDB:
    def __init__(self, imagem_url="https://cdn.example.test/radar.png",
                 site_count=0, radar_count=0, reservation_id=71):
        self.calls = []
        self.commits = 0
        self.rollbacks = 0
        self.imagem_url = imagem_url
        self.site_count = site_count
        self.radar_count = radar_count
        self.reservation_id = reservation_id

    def execute(self, statement, params=None):
        query = str(statement)
        params = params or {}
        self.calls.append((query, dict(params)))
        if "pg_advisory_xact_lock" in query:
            return FakeResult()
        if "FROM social_publicacoes sp" in query:
            return FakeResult(scalar=self.site_count)
        if "FROM radar_social_publications" in query and "COUNT(*)" in query:
            return FakeResult(scalar=self.radar_count)
        if "SELECT ru.id" in query:
            return FakeResult(rows=[{
                "id": 7,
                "topic": "developer tools",
                "title": "Sinal tecnológico",
                "resumo": "Resumo com evidências reais.",
                "descricao": "Análise.",
                "classificacao": "tendencia_identificada",
                "evidencias": [{
                    "tipo": "imagem_item_visual",
                    "produto": "Acme Tool",
                    "imagem_url": self.imagem_url,
                }],
                "fontes": ["https://source.example.test"],
                "data_atualizacao": None,
                "indicadores": {},
                "imagem_url": self.imagem_url,
            }])
        if "UPDATE radar_social_publications" in query and "RETURNING id" in query:
            return FakeResult(scalar=None)
        if "INSERT INTO radar_social_publications" in query:
            return FakeResult(scalar=self.reservation_id)
        return FakeResult()

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        pass


def publishers_for(platforms=("linkedin",)):
    return {
        platform: Mock(return_value={
            "external_id": platform + "-post",
            "external_url": "https://social.example.test/" + platform,
        })
        for platform in platforms
    }


def test_distribuicao_linkedin_reserva_cota_e_persiste_publicacao():
    db = FakeDB()
    publishers = publishers_for()

    result = distribuir_radar(
        db=db, publishers=publishers, platforms=("linkedin",), radar_update_id=7
    )

    publishers["linkedin"].assert_called_once()
    assert publishers["linkedin"].call_args.args[0]["imagem_url"] == db.imagem_url
    assert result["linkedin"][0]["ok"] is True
    assert result["linkedin"][0]["external_id"] == "linkedin-post"
    reservation = next(
        params for query, params in db.calls
        if "INSERT INTO radar_social_publications" in query
    )
    assert reservation["platform"] == "linkedin"
    assert "attempted_at" in next(
        query for query, _ in db.calls
        if "INSERT INTO radar_social_publications" in query
    )
    assert any("SET status='published'" in query for query, _ in db.calls)


def test_distribuicao_bloqueia_linkedin_quando_cota_global_atingida():
    db = FakeDB(site_count=1, radar_count=1)
    publishers = publishers_for()

    result = distribuir_radar(
        db=db, publishers=publishers, platforms=("linkedin",), radar_update_id=7
    )

    publishers["linkedin"].assert_not_called()
    assert result["linkedin"][0]["ok"] is False
    assert "máximo de 2 publicações" in result["linkedin"][0]["error"]
    assert db.rollbacks == 1
    assert not any("INSERT INTO radar_social_publications" in q for q, _ in db.calls)


def test_distribuicao_sem_imagem_nao_reserva_nem_publica():
    db = FakeDB(imagem_url="")
    publishers = publishers_for()

    result = distribuir_radar(
        db=db, publishers=publishers, platforms=("linkedin",), radar_update_id=7
    )

    publishers["linkedin"].assert_not_called()
    assert result["linkedin"] == []
    assert len(result["ignorados_sem_imagem"]) == 1
    assert not any("pg_advisory_xact_lock" in q for q, _ in db.calls)


def test_resultado_indeterminado_preserva_reserva_e_bloqueia_retry_automatico():
    db = FakeDB()
    publisher = Mock(side_effect=ResultadoPublicacaoIndeterminado("resposta perdida"))

    result = distribuir_radar(
        db=db, publishers={"linkedin": publisher},
        platforms=("linkedin",), radar_update_id=7,
    )

    assert result["linkedin"][0]["indeterminado"] is True
    failure_update = next(
        params for query, params in db.calls
        if "SET status=:status" in query
    )
    assert failure_update["status"] == "reserved"
    assert failure_update["id"] == db.reservation_id


def test_publicacao_existente_nao_chama_publisher_novamente():
    db = FakeDB(reservation_id=None)
    publishers = publishers_for()

    result = distribuir_radar(
        db=db, publishers=publishers, platforms=("linkedin",), radar_update_id=7
    )

    publishers["linkedin"].assert_not_called()
    assert result["linkedin"] == []
    assert db.commits == 1


def test_plataforma_desconhecida_e_rejeitada_antes_de_acessar_banco():
    db = Mock()

    try:
        distribuir_radar(db=db, platforms=("rede-inexistente",))
    except ValueError as error:
        assert "Plataformas inválidas" in str(error)
    else:
        raise AssertionError("Era esperada ValueError.")

    db.execute.assert_not_called()
