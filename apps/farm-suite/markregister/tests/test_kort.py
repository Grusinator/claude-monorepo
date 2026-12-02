"""T1.4: the map page, drawing fields and editing boundaries through the API."""

import pytest
from shapely.geometry import mapping
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import cli, omraader
from markregister.config import Settings
from markregister.models import AuditLog, Dyrkningsomraade, Mark, MarkVersion
from tests.geofixtures import rect, to_wgs84
from tests.helpers import csrf_from, login


def gj(geom) -> dict:
    return mapping(to_wgs84(geom))


@pytest.fixture
def api(client, user):
    login(client, user)
    token = csrf_from(client.get("/sessioner"))
    client.headers.update({"x-csrf-token": token})
    return client


def new_field(api, marknr="1", geom=None, **extra):
    body = {
        "saeson": 2027,
        "marknr": marknr,
        "navn": "Bakken",
        "geometry": gj(geom or rect(0, 0, 100, 1000)),
        **extra,
    }
    return api.post("/api/marker", json=body)


# --- page and background maps ---


def test_map_page_without_token_offers_openstreetmap_only(api):
    page = api.get("/kort?saeson=2027")
    assert page.status_code == 200
    assert 'id="kort"' in page.text and "vendor/leaflet/leaflet.js" in page.text
    assert "tile.openstreetmap.org" in page.text and "Luftfoto (Dataforsyningen)" not in page.text
    assert "token fra Dataforsyningen" in page.text


def test_orthophoto_layer_comes_first_when_a_token_is_set():
    layers = Settings(dataforsyningen_token="abc123").map_layers()
    assert layers[0]["navn"] == "Luftfoto (Dataforsyningen)"
    assert "token=abc123" in layers[0]["url"] and "{token}" not in layers[0]["url"]
    assert layers[1]["navn"].startswith("Kort")


def test_csp_allows_tiles_from_the_map_servers_only(api):
    csp = api.get("/kort").headers["content-security-policy"]
    img = next(d for d in csp.split("; ") if d.startswith("img-src"))
    assert "https://tile.openstreetmap.org" in img and "https://api.dataforsyningen.dk" in img
    assert "script-src 'self'" in csp  # scripts still only from the app


def test_vendored_libraries_are_served_by_the_app(api):
    for path in (
        "vendor/leaflet/leaflet.js",
        "vendor/leaflet/leaflet.css",
        "vendor/geoman/leaflet-geoman.min.js",
        "vendor/geoman/leaflet-geoman.css",
        "kort.js",
    ):
        assert api.get(f"/static/{path}").status_code == 200, path


def test_tile_numbers_match_web_mercator():
    from pyproj import Transformer

    x, y = Transformer.from_crs(4326, 3857, always_xy=True).transform(9.5, 56.2)
    half = 20037508.342789244  # half the width of the Web Mercator world in metres
    n = 2**15
    assert cli.tile_xy(9.5, 56.2, 15) == (
        int((x + half) / (2 * half) * n),
        int((half - y) / (2 * half) * n),
    )


def test_orthophoto_check_needs_a_token(monkeypatch, capsys):
    monkeypatch.setattr(
        "markregister.config.get_settings", lambda: Settings(dataforsyningen_token=None)
    )
    assert cli.check_orthophoto() == 1
    assert "TOKEN er ikke sat" in capsys.readouterr().err


# --- drawing a new field ---


def test_drawn_field_is_saved_in_utm32_with_one_part_and_audited(api, app_db, user):
    r = new_field(api)
    assert r.status_code == 201
    assert abs(r.json()["areal_ha"] - 10.0) < 0.01  # WGS 84 -> UTM 32 round trip
    with Session(app_db) as db:
        mv = db.scalar(select(MarkVersion))
        assert (
            db.scalar(select(Dyrkningsomraade).where(Dyrkningsomraade.mark_version_id == mv.id))
            is not None
        )
        audit = db.scalar(select(AuditLog).where(AuditLog.handling == "mark_oprettet"))
        assert audit.bruger_id == user.id and audit.efter["saeson"] == 2027


def test_field_overlapping_more_than_1_percent_needs_confirmation(api, app_db):
    new_field(api, "1")
    r = new_field(api, "2", rect(90, 0, 100, 1000))  # 1 ha of 10 ha overlaps: 10 %
    assert r.status_code == 409
    overlap = r.json()["overlap"]
    assert overlap[0]["marknr"] == "1" and abs(overlap[0]["procent"] - 10.0) < 0.2
    with Session(app_db) as db:
        assert db.scalar(select(Mark).where(Mark.marknr == "2")) is None  # nothing saved
    assert new_field(api, "2", rect(90, 0, 100, 1000), bekraeft_overlap=True).status_code == 201


def test_tiny_overlap_from_drawing_is_accepted_without_question(api):
    new_field(api, "1")
    assert new_field(api, "2", rect(99.5, 0, 100, 1000)).status_code == 201  # 0.5 %


def test_same_field_number_twice_in_a_year_is_refused(api):
    new_field(api, "1")
    r = new_field(api, "1", rect(500, 0, 50, 50))
    assert r.status_code == 409 and "findes allerede" in r.json()["detail"]


@pytest.mark.parametrize(
    "body, status",
    [
        (
            {
                "saeson": 2027,
                "marknr": "1",
                "geometry": {"type": "Point", "coordinates": [9.5, 56]},
            },
            422,
        ),
        ({"saeson": 2027, "marknr": "1", "geometry": {"type": "Nonsense"}}, 422),
        ({"marknr": "1", "geometry": None}, 422),
    ],
)
def test_bad_input_is_refused(api, body, status):
    assert api.post("/api/marker", json=body).status_code == status


def test_missing_field_number_is_refused(api):
    r = new_field(api, "  ")
    assert r.status_code == 409 and "marknummer" in r.json()["detail"]


def test_json_writes_need_the_csrf_header(client, user):
    login(client, user)
    r = client.post(
        "/api/marker", json={"saeson": 2027, "marknr": "1", "geometry": gj(rect(0, 0, 10, 10))}
    )
    assert r.status_code == 403


def test_writes_need_login(client):
    assert client.post("/api/marker", json={}).status_code == 401


# --- editing a boundary ---


def test_editing_a_boundary_updates_area_and_audits_before_and_after(api, app_db):
    mark_id = new_field(api).json()["mark_id"]
    r = api.put(
        f"/api/marker/{mark_id}/geometri",
        json={"saeson": 2027, "geometry": gj(rect(0, 0, 120, 1000))},
    )
    assert r.status_code == 200
    body = r.json()
    assert abs(body["areal_ha_foer"] - 10.0) < 0.01 and abs(body["areal_ha"] - 12.0) < 0.01
    with Session(app_db) as db:
        part = db.scalar(select(Dyrkningsomraade))
        assert abs(float(part.areal_ha) - 12.0) < 0.01  # the single part followed
        audit = db.scalar(select(AuditLog).where(AuditLog.handling == "mark_graense_aendret"))
        assert (
            abs(audit.foer["areal_ha"] - 10.0) < 0.01 and abs(audit.efter["areal_ha"] - 12.0) < 0.01
        )


def test_editing_a_split_field_reports_what_happened_to_the_strips(api, app_db):
    mark_id = new_field(api).json()["mark_id"]
    with Session(app_db) as db:
        mv = db.scalar(select(MarkVersion))
        omraader.replace_parts(
            db, mv, [("1a", rect(0, 0, 40, 1000)), ("1b", rect(40, 0, 60, 1000))]
        )
        db.commit()
    r = api.put(
        f"/api/marker/{mark_id}/geometri",
        json={"saeson": 2027, "geometry": gj(rect(0, 0, 80, 1000))},
    )
    assert r.status_code == 200
    assert any("1b er beskåret" in w for w in r.json()["advarsler"])


def test_editing_a_field_that_is_not_in_the_year_is_refused(api):
    mark_id = new_field(api).json()["mark_id"]
    r = api.put(
        f"/api/marker/{mark_id}/geometri", json={"saeson": 2030, "geometry": gj(rect(0, 0, 10, 10))}
    )
    assert r.status_code == 409
