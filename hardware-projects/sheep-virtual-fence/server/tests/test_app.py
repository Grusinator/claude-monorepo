import json

from fastapi.testclient import TestClient

from flockfence.app import create_app, parse_import

from .conftest import SQUARE

TOKEN = "secret-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def client(service):
    return TestClient(create_app(service, TOKEN))


# verifies: REQ-FUN-06
def test_writes_require_token(service):
    c = client(service)
    assert c.post("/api/fences", json={"name": "x", "vertices": SQUARE}).status_code == 401
    assert c.post("/api/fences", json={"name": "x", "vertices": SQUARE}, headers=AUTH).status_code == 200
    assert c.get("/api/fences").status_code == 200  # reads are open on the LAN


# verifies: REQ-FUN-04 REQ-FUN-07
def test_fence_crud_assign_and_export(service, db):
    c = client(service)
    db.add_device(101, "Dolly")
    f = c.post("/api/fences", json={"name": "North", "vertices": SQUARE}, headers=AUTH).json()
    assert f["area_m2"] > 30000
    r = c.post(f"/api/fences/{f['id']}/assign", json={}, headers=AUTH).json()
    assert r["assigned"] == [101]
    gj = c.get(f"/api/fences/{f['id']}/geojson").json()
    assert gj["geometry"]["coordinates"][0][0] == gj["geometry"]["coordinates"][0][-1]
    v1 = f["version"]
    f2 = c.put(f"/api/fences/{f['id']}", json={"vertices": SQUARE[::-1]}, headers=AUTH).json()
    assert f2["version"] != v1  # every geometry edit gets a new version -> collars resync


# verifies: REQ-FUN-04
def test_invalid_fence_rejected(service):
    c = client(service)
    bow = [SQUARE[0], SQUARE[2], SQUARE[1], SQUARE[3]]
    r = c.post("/api/fences", json={"name": "bad", "vertices": bow}, headers=AUTH)
    assert r.status_code == 400 and "cross" in r.json()["detail"]


# verifies: REQ-SAF-05
def test_config_is_clamped(service, db):
    c = client(service)
    db.add_device(101, "Dolly")
    r = c.put("/api/devices/101/config", json={"pulse_ms": 9999, "max_pulses_event": 9}, headers=AUTH).json()
    assert r["pulse_ms"] == 1000 and r["max_pulses_event"] == 3
    assert r["cfg_ver"] == 2


# verifies: REQ-SAF-12 REQ-FUN-17
def test_commands(service, db):
    c = client(service)
    db.add_device(101, "Dolly")
    assert c.post("/api/devices/101/commands", json={"cmd": "locate", "arg": 30}, headers=AUTH).status_code == 200
    assert c.post("/api/devices/101/commands", json={"cmd": "explode"}, headers=AUTH).status_code == 400


# verifies: REQ-FUN-07
def test_parse_geojson_and_kml():
    ring = [[lon, lat] for lat, lon in SQUARE] + [[SQUARE[0][1], SQUARE[0][0]]]
    gj = json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [ring]}}]})
    assert parse_import(gj) == SQUARE
    kml = "<kml><Polygon><coordinates>" + " ".join(f"{lon},{lat},0" for lat, lon in SQUARE) + "</coordinates></Polygon></kml>"
    assert parse_import(kml) == SQUARE


# verifies: REQ-FUN-06
def test_index_served(service):
    assert "FlockFence" in client(service).get("/").text


# verifies: REQ-FUN-13
def test_assign_dry_run_lists_sheep_outside(service, db):
    import json as _json
    c = client(service)
    db.add_device(101, "Dolly")
    db.update_device(101, status_json=_json.dumps({"lat": 55.6250, "lon": 11.8516}))  # north of SQUARE
    f = c.post("/api/fences", json={"name": "sq", "vertices": SQUARE}, headers=AUTH).json()
    r = c.post(f"/api/fences/{f['id']}/assign", json={"dry_run": True}, headers=AUTH).json()
    assert r["outside"][0]["id"] == 101 and r["outside"][0]["dist_m"] < -300
    assert db.device(101)["fence_id"] is None  # dry run changes nothing


# verifies: REQ-FUN-06
def test_index_cache_busts_assets(service):
    html = client(service).get("/").text
    assert "__V__" not in html and "app.js?v=" in html
