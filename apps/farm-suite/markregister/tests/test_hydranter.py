"""Hydrants (PO 2026-12-13): placed on the map under Data, shown on Kort og liste."""

import json

import pytest
from pyproj import Transformer
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import hydranter, marker
from markregister.models import AuditLog, Hydrant
from tests.geofixtures import X0, Y0, rect
from tests.helpers import csrf_from, login

S = 2026
LON, LAT = Transformer.from_crs(25832, 4326, always_xy=True).transform(X0 + 50, Y0 + 50)


@pytest.fixture
def web(client, user, app_db):
    with Session(app_db) as db:
        marker.create_field(db, S, "3", "Mosen", rect(0, 0, 100, 100), confirm_overlap=True)
        db.commit()
    login(client, user)
    client.headers.update({"x-csrf-token": csrf_from(client.get("/bedrift/hydranter"))})
    return client


def test_a_hydrant_is_placed_named_moved_and_deleted(web, app_db):
    page = web.get("/bedrift/hydranter")
    assert page.status_code == 200 and "Ingen hydranter endnu" in page.text
    assert 'href="/bedrift/hydranter"' in page.text  # a tab under Data

    r = web.post(
        "/api/hydranter", json={"navn": " Ved laden ", "note": "2 tommer", "lon": LON, "lat": LAT}
    )
    assert r.status_code == 201 and r.json() == {"navn": "Ved laden"}
    with Session(app_db) as db:
        h = db.scalar(select(Hydrant))
        lon, lat = hydranter.lon_lat(h)
    assert abs(lon - LON) < 1e-6 and abs(lat - LAT) < 1e-6
    page = web.get("/bedrift/hydranter").text
    assert "Ved laden" in page and "2 tommer" in page

    # shown on the map under Kort og liste
    fc = web.get("/api/hydranter").json()
    assert [f["properties"]["navn"] for f in fc["features"]] == ["Ved laden"]
    assert "data-hydranter=" in web.get(f"/bedrift?aar={S}").text

    # renamed and moved 0.001 degrees north; the note can be cleared
    r = web.put(
        f"/api/hydranter/{h.id}", json={"navn": "Laden", "note": "", "lon": LON, "lat": LAT + 0.001}
    )
    assert r.status_code == 200
    with Session(app_db) as db:
        h = db.get(Hydrant, h.id)
        assert (h.navn, h.note) == ("Laden", None)
        assert abs(hydranter.lon_lat(h)[1] - (LAT + 0.001)) < 1e-6
    # renamed without a point: it stays where it is
    assert web.put(f"/api/hydranter/{h.id}", json={"navn": "Laden 2"}).status_code == 200
    with Session(app_db) as db:
        assert abs(hydranter.lon_lat(db.get(Hydrant, h.id))[1] - (LAT + 0.001)) < 1e-6

    assert web.delete(f"/api/hydranter/{h.id}").json() == {"navn": "Laden 2"}
    with Session(app_db) as db:
        assert db.scalar(select(Hydrant)) is None
        done = set(db.scalars(select(AuditLog.handling).where(AuditLog.handling.like("hydrant_%"))))
    assert done == {"hydrant_oprettet", "hydrant_rettet", "hydrant_slettet"}


@pytest.mark.parametrize(
    ("body", "error"),
    [
        ({"navn": "", "lon": LON, "lat": LAT}, "Giv hydranten et navn."),
        ({"navn": "x" * 61, "lon": LON, "lat": LAT}, "højst være 60 tegn"),
        ({"navn": "A"}, "Sæt hydranten på kortet."),
        ({"navn": "A", "lon": "øst", "lat": LAT}, "Sæt hydranten på kortet."),
        ({"navn": "A", "lon": 2.35, "lat": 48.85}, "skal ligge i Danmark"),
    ],
)
def test_a_hydrant_needs_a_name_and_a_place_in_denmark(web, app_db, body, error):
    r = web.post("/api/hydranter", json=body)
    assert r.status_code == 422 and error in r.json()["detail"]
    with Session(app_db) as db:
        assert db.scalar(select(Hydrant)) is None


def test_an_unknown_hydrant(web):
    assert web.delete("/api/hydranter/999999").status_code == 422
    assert (
        web.put("/api/hydranter/999999", json={"navn": "A"}).json()["detail"]
        == "Hydranten findes ikke."
    )


def test_the_map_data_is_plain_geojson(web):
    web.post("/api/hydranter", json={"navn": "<b>A</b>", "lon": LON, "lat": LAT})
    page = web.get(f"/bedrift?aar={S}").text
    assert "<b>A</b>" not in page  # escaped in the attribute; the map adds it as text
    fc = web.get("/api/hydranter").json()
    assert json.dumps(fc["features"][0]["geometry"]["type"]) == '"Point"'
