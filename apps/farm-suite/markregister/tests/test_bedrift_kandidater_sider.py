"""Pages: the farm's address, finding the property from it, tapping parcels, fields per season."""

import pytest
from pyproj import Transformer
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister import afgroeder
from markregister.adapters import datafordeler, sgav
from markregister.config import Settings
from markregister.models import AuditLog, Bedrift, Jordstykke, Mark
from tests import fakes
from tests.helpers import csrf_from, login
from tests.test_ejendom_kandidater import KEY, field_point

TO_WGS = Transformer.from_crs(25832, 4326, always_xy=True).transform


@pytest.fixture
def web(client, user, app_db, monkeypatch):
    xy = field_point("15-0")
    monkeypatch.setattr(sgav, "client", lambda: fakes.sgav())
    monkeypatch.setattr(sgav, "latest_year", lambda today=None: 2026)
    monkeypatch.setattr(datafordeler, "client", lambda: fakes.datafordeler(xy))
    monkeypatch.setattr(
        "markregister.web.bedrift_routes.get_settings", lambda: Settings(datafordeler_api_key=KEY)
    )
    with Session(app_db) as db:
        afgroeder.import_file(db, None)
        db.commit()
    login(client, user)
    token = csrf_from(client.get("/bedrift/oplysninger"))
    client.post(
        "/bedrift/oplysninger", data={"csrf_token": token, "navn": "Gården", "cvr": fakes.OWN}
    )
    client.headers.update({"x-csrf-token": token})
    client.xy = xy
    return client


def post(web, url, **data):
    return web.post(url, data={"csrf_token": web.headers["x-csrf-token"], **data})


def set_address(web):
    found = web.get("/api/adresser?q=markvej 7 haderslev").json()["adresser"]
    assert [a["betegnelse"] for a in found] == ["Markvej 7, 6100 Haderslev"]
    return post(web, "/bedrift/adresse", adresse_id=found[0]["id"])


def test_address_is_searched_saved_and_maps_open_there(web, app_db):
    r = set_address(web)
    assert r.status_code == 303 and "Markvej 7" in web.get(r.headers["location"]).text
    with Session(app_db) as db:
        assert db.scalar(select(Bedrift)).adresse == "Markvej 7, 6100 Haderslev"
    page = web.get("/bedrift/tegn?saeson=2026")
    assert (
        "&#34;center&#34;" in page.text and "&#34;zoom&#34;: 15" in page.text
    )  # JSON in data-view
    bad = post(web, "/bedrift/adresse", adresse_id="ikke-et-id")
    assert bad.status_code == 422


def test_property_from_address_and_tapping_parcels(web, app_db):
    set_address(web)
    r = post(web, "/bedrift/ejendom/fra-adresse")
    assert (
        r.status_code == 303 and "jordstykker. De er valgt" in web.get(r.headers["location"]).text
    )
    with Session(app_db) as db:
        before = db.scalar(select(func.count()).select_from(Jordstykke).where(Jordstykke.valgt))
    assert before >= 1
    lon, lat = TO_WGS(*web.xy)
    off = web.post("/api/jordstykker/klik", json={"lat": lat, "lon": lon})
    assert off.status_code == 200 and off.json()["valgt"] is False
    on = web.post("/api/jordstykker/klik", json={"lat": lat, "lon": lon})
    assert on.json()["valgt"] is True
    assert web.post("/api/jordstykker/klik", json={"lat": 40, "lon": 10}).status_code == 422
    with Session(app_db) as db:
        assert db.scalars(select(AuditLog).where(AuditLog.handling == "ejendom_aendret")).all()


def test_tap_needs_the_csrf_token(web):
    lon, lat = TO_WGS(*web.xy)
    del web.headers["x-csrf-token"]
    assert web.post("/api/jordstykker/klik", json={"lat": lat, "lon": lon}).status_code == 403


def test_season_fields_page_shows_candidates_and_adds_a_let_out_field(web, app_db):
    set_address(web)
    post(web, "/bedrift/ejendom/fra-adresse")
    page = web.get("/bedrift/marker?aar=2026")
    assert (
        page.status_code == 200
        and 'id="kandidatkort"' in page.text
        and 'data-aar="2026"' in page.text
    )
    geo = web.get("/api/kandidatmarker?aar=2026").json()
    kinds = {f["properties"]["kategori"] for f in geo["features"]}
    assert "egen" in kinds and kinds <= {"egen", "paa_ejendom", "naerheden"}
    f150 = next(f for f in geo["features"] if f["properties"]["marknr"] == "15-0")
    r = web.post(f"/api/kandidatmarker/{f150['properties']['id']}/tilfoej")
    assert (
        r.status_code == 200 and r.json()["dele"] == ["15-0", "15-1"] and r.json()["mark"] == "15"
    )
    with Session(app_db) as db:
        assert db.scalar(select(func.count()).select_from(Mark)) == 1
    again = web.get("/api/kandidatmarker?aar=2026").json()
    assert next(f for f in again["features"] if f["properties"]["marknr"] == "15-1")["properties"][
        "lagt_ind"
    ]
    assert web.get("/api/kandidatmarker?aar=1999").status_code == 422
    assert web.post("/api/kandidatmarker/999999/tilfoej").status_code == 422
