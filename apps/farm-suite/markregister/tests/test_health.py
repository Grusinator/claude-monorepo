from fastapi.testclient import TestClient

from markregister.db import get_engine, make_engine
from markregister.main import app


def test_health_ok_when_db_up(engine):
    app.dependency_overrides[get_engine] = lambda: engine
    try:
        r = TestClient(app).get("/health")
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "db": "ok"}


def test_health_503_when_db_down():
    # Nothing listens on port 1: the connection fails fast.
    dead = make_engine("postgresql+psycopg://x:y@127.0.0.1:1/none", connect_timeout_s=1)
    app.dependency_overrides[get_engine] = lambda: dead
    try:
        r = TestClient(app).get("/health")
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 503
    assert r.json() == {"status": "degraded", "db": "error"}


def test_login_page_renders_for_mobile(client):
    r = client.get("/login")
    assert r.status_code == 200
    assert "Log ind" in r.text
    assert 'name="viewport"' in r.text
