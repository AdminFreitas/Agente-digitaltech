"""Testes de reserva/idempotência e tratamento de estados Meta sem API/Neon reais."""
from unittest.mock import Mock, patch
import pytest

from social import meta_manual_publish as service
from social.meta_publisher import MetaAPIError, ResultadoPublicacaoIndeterminado


class FakeDB:
    def __init__(self):
        self.commits = 0
    def execute(self, *args, **kwargs):
        return Mock()
    def commit(self):
        self.commits += 1
    def close(self):
        pass


class FakeRepo:
    def __init__(self, db):
        self.db = db
        self.states = []
    def buscar_artigo(self, article_id):
        return {"id": article_id, "titulo": "Título válido", "slug": "artigo",
                "resumo": "Resumo válido", "imagem_url": "https://cdn.test/capa.jpg",
                "imagem_alt": "Capa"}
    def rede_ativa(self, rede):
        return True
    def reservar_publicacao(self, *args):
        if self.states == ["duplicado"]:
            raise RuntimeError("Publicação já registrada; duplicidade bloqueada.")
        return 88
    def marcar_publicado(self, *args):
        self.states.append("publicado")
    def marcar_erro(self, *args):
        self.states.append("erro")
    def marcar_requer_conferencia(self, *args):
        self.states.append("conferencia")


def setup_facebook(monkeypatch, repo):
    db = FakeDB()
    monkeypatch.setattr(service, "SessionLocal", lambda: db)
    monkeypatch.setattr(service, "SocialPublicationRepository", repo)
    monkeypatch.setattr("social.facebook.config.FACEBOOK_ACCESS_TOKEN", "token")
    monkeypatch.setattr("social.facebook.config.FACEBOOK_PAGE_ID", "page")
    return db


def test_publicacao_meta_sucesso(monkeypatch):
    repo = FakeRepo
    db = setup_facebook(monkeypatch, repo)
    monkeypatch.setattr(service, "publicar_facebook",
                        lambda *a: {"post_id": "post-1", "post_url": "https://facebook.com/post-1",
                                    "texto": "post"})
    result = service.publicar_artigo_meta(7, "facebook")
    assert result["ok"] is True
    assert result["publicacao_id"] == 88
    assert db.commits == 0


def test_duplicidade_bloqueada_antes_da_api(monkeypatch):
    class DuplicateRepo(FakeRepo):
        def reservar_publicacao(self, *args):
            raise RuntimeError("Publicação já registrada; duplicidade bloqueada.")
    setup_facebook(monkeypatch, DuplicateRepo)
    api = Mock()
    monkeypatch.setattr(service, "publicar_facebook", api)
    with pytest.raises(RuntimeError, match="duplicidade"):
        service.publicar_artigo_meta(7, "facebook")
    api.assert_not_called()


def test_resultado_indeterminado_exige_conferencia(monkeypatch):
    class TrackingRepo(FakeRepo):
        last = None
        def __init__(self, db):
            super().__init__(db)
            TrackingRepo.last = self
    setup_facebook(monkeypatch, TrackingRepo)
    def uncertain(*args):
        raise ResultadoPublicacaoIndeterminado("timeout")
    monkeypatch.setattr(service, "publicar_facebook", uncertain)
    with pytest.raises(ResultadoPublicacaoIndeterminado):
        service.publicar_artigo_meta(7, "facebook")
    assert TrackingRepo.last.states == ["conferencia"]


def test_token_invalido_fica_registrado_e_pausa_rede(monkeypatch):
    class TrackingRepo(FakeRepo):
        last = None
        def __init__(self, db):
            super().__init__(db)
            TrackingRepo.last = self
    db = setup_facebook(monkeypatch, TrackingRepo)
    monkeypatch.setattr(service, "publicar_facebook",
                        lambda *a: (_ for _ in ()).throw(MetaAPIError("token inválido", 401)))
    with pytest.raises(MetaAPIError):
        service.publicar_artigo_meta(7, "facebook")
    assert TrackingRepo.last.states == ["erro"]
    assert db.commits == 1
