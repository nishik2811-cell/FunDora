from datetime import timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.config import Settings
from app.main import create_app
from app.models import Base, LoginSession, User, utcnow
from app.security import hash_password


@pytest.fixture
def client(tmp_path, request):
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'test.db'}", storage_dir=tmp_path / "images", origin="http://testserver"),
                     run_worker=getattr(request, 'param', False))
    Base.metadata.create_all(app.state.engine)
    with app.state.sessions.begin() as db:
        db.add(User(username="screener", name="Test screener", role="screener", password_hash=hash_password("test-only-password")))
    with TestClient(app) as client:
        yield client


def signin(client):
    return client.post("/api/auth/login", headers={"Origin": "http://testserver"}, json={"username": "screener", "password": "test-only-password"})


def test_auth_cookie_csrf_logout_and_replay(client):
    assert client.get("/api/auth/me").status_code == 401
    response = signin(client)
    assert response.status_code == 200
    assert response.json()["user"]["role"] == "screener"
    old_token = client.cookies["dr_session"]
    assert "HttpOnly" in response.headers.get_list("set-cookie")[0]
    assert client.get("/api/auth/me").status_code == 200
    assert client.post("/api/auth/logout", headers={"Origin": "http://testserver"}).status_code == 403
    csrf = client.cookies["dr_csrf"]
    assert client.post("/api/auth/logout", headers={"Origin": "https://evil.example", "X-CSRF-Token": csrf}).status_code == 403
    assert client.post("/api/auth/logout", headers={"Origin": "http://testserver", "X-CSRF-Token": csrf}).status_code == 204
    client.cookies.set("dr_session", old_token)
    assert client.get("/api/auth/me").status_code == 401


def test_login_validation_does_not_reflect_password(client):
    password = "SECRET" * 100
    response = client.post("/api/auth/login", json={"username": "screener", "password": password})
    assert response.status_code == 422
    assert "SECRET" not in response.text
    assert response.json()["request_id"]


def test_wrong_origin_and_credentials(client):
    assert client.post("/api/auth/login", json={"username": "screener", "password": "test-only-password"}).status_code == 403
    response = client.post("/api/auth/login", headers={"Origin": "http://testserver"}, json={"username": "screener", "password": "wrong"})
    assert response.status_code == 401
    assert "wrong" not in response.text


def test_expiry_and_disabled_user(client):
    signin(client)
    with client.app.state.sessions.begin() as db:
        session = db.scalar(select(LoginSession))
        session.expires_at = utcnow() - timedelta(seconds=1)
    assert client.get("/api/auth/me").status_code == 401
    signin(client)
    with client.app.state.sessions.begin() as db:
        db.scalar(select(User)).active = False
    assert client.get("/api/auth/me").status_code == 401


def test_unavailable_model_is_not_ungradable(client):
    signin(client)
    response = client.get("/api/model")
    if response.status_code == 503:
        assert response.json()["error"]["code"] == "model_unavailable"
        assert "gradable" not in response.json()
    else:
        assert response.status_code == 200
        assert isinstance(response.json()["ready"], bool)


def test_login_rate_limit(client):
    for _ in range(10):
        assert signin(client).status_code == 200
    assert signin(client).status_code == 429


def test_compiled_frontend_deep_links_keep_api_and_assets_distinct(tmp_path):
    directory = tmp_path / "frontend"
    directory.mkdir()
    (directory / "index.html").write_text("<!doctype html><title>FunDora test build</title>")
    (directory / "app.js").write_text("// test asset")
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'static.db'}", frontend_dir=directory,
                              origin="http://testserver"), run_worker=False)
    with TestClient(app) as client:
        assert "FunDora test build" in client.get("/screenings/example").text
        assert client.get("/app.js").status_code == 200
        assert client.get("/missing.js").status_code == 404
        assert client.get("/api/missing").status_code == 404
        assert client.get("/api/missing").headers["content-type"].startswith("application/json")
        assert client.get("/api/health").json() == {"status": "ok"}
