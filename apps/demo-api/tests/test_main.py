from fastapi.testclient import TestClient

from demo_api.config import Settings, get_settings
from demo_api.main import app

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_hello_uses_settings():
    app.dependency_overrides[get_settings] = lambda: Settings(greeting="Hej")
    try:
        r = client.get("/hello/Claude")
    finally:
        app.dependency_overrides.clear()
    assert r.json() == {"message": "Hej, Claude!"}


def test_item_lifecycle():
    r = client.post("/items", json={"name": "write tests"})
    assert r.status_code == 201
    item = r.json()
    assert item["name"] == "write tests" and item["done"] is False

    assert client.get(f"/items/{item['id']}").json() == item
    assert item in client.get("/items").json()

    assert client.delete(f"/items/{item['id']}").status_code == 204
    assert client.get(f"/items/{item['id']}").status_code == 404


def test_item_validation():
    assert client.post("/items", json={"name": ""}).status_code == 422
