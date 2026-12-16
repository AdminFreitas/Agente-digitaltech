from fastapi.testclient import TestClient

from app import app
from digitaltech_central.db.session import get_db
from digitaltech_central.main import app as central_app


class FakeDB:
    def execute(self, *_args, **_kwargs):
        raise AssertionError("Sem sessão, a autenticação deve falhar antes de consultar o banco.")


def test_central_api_is_mounted_on_the_real_app_entrypoint():
    mounts = [route for route in app.routes if getattr(route, "path", None) == "/api/central"]
    assert len(mounts) == 1
    paths = {getattr(route, "path", "") for route in mounts[0].app.routes}
    assert "/saude" in paths
    assert "/auth/me" in paths
    assert "/webhooks/site/lead" in paths


def test_central_auth_is_not_intercepted_by_legacy_api_key_middleware():
    central_app.dependency_overrides[get_db] = lambda: FakeDB()
    try:
        response = TestClient(app).get("/api/central/auth/me")
        assert response.status_code == 401
        assert response.json()["detail"] == "Sessão Neon Auth ausente"
    finally:
        central_app.dependency_overrides.clear()


def test_cors_never_uses_wildcard_with_credentials():
    from app import CORS_ORIGINS

    assert "*" not in CORS_ORIGINS
