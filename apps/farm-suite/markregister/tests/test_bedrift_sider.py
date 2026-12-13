"""B6 + B1 pages: farm name and CVR, fields from the single application, the property's parcels."""

import pytest
from pyproj import Transformer
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister import afgroeder
from markregister.adapters import datafordeler, sgav
from markregister.config import Settings
from markregister.models import AuditLog, Bedrift, FaellesskemaMark, Jordstykke, Mark
from tests.helpers import csrf_from, login
from tests.test_ejendom import CVR, KEY, matrikel_transport, sgav_transport


@pytest.fixture
def web(client, user, app_db, monkeypatch):
    monkeypatch.setattr(sgav, "client", lambda: sgav_transport())
    monkeypatch.setattr(sgav, "latest_year", lambda today=None: 2026)
    monkeypatch.setattr(datafordeler, "client", lambda: matrikel_transport())
    monkeypatch.setattr(
        "markregister.web.bedrift_routes.get_settings", lambda: Settings(datafordeler_api_key=KEY)
    )
    with Session(app_db) as db:
        afgroeder.import_file(db, None)
        db.commit()
    login(client, user)
    return client


def post(web, url, page_url, **data):
    return web.post(url, data={"csrf_token": csrf_from(web.get(page_url)), **data})


def audit(app_db, handling):
    with Session(app_db) as db:
        return db.scalars(select(AuditLog).where(AuditLog.handling == handling)).all()


def test_farm_name_and_cvr_are_saved_and_audited(web, app_db):
    page = web.get("/bedrift/oplysninger")
    assert page.status_code == 200 and 'id="cvrkort"' in page.text
    r = post(web, "/bedrift/oplysninger", "/bedrift/oplysninger", navn="Gården", cvr="1234 5678")
    assert r.status_code == 303
    with Session(app_db) as db:
        farm = db.scalar(select(Bedrift))
        assert (farm.navn, farm.cvr) == ("Gården", CVR)
    assert audit(app_db, "bedrift_aendret")[0].efter == {"navn": "Gården", "cvr": CVR}
    bad = post(web, "/bedrift/oplysninger", "/bedrift/oplysninger", navn="Gården", cvr="123")
    assert bad.status_code == 422 and "8 cifre" in bad.text


def test_cvr_lookup_by_point(web):
    f = next(f for f in sgav.fields_by_cvr(CVR, 2026, sgav_transport()) if f.marknr == "2-0")
    c = f.geometry.representative_point()
    lon, lat = Transformer.from_crs(25832, 4326, always_xy=True).transform(c.x, c.y)
    r = web.get(f"/api/cvr-opslag?lat={lat}&lon={lon}")
    assert r.status_code == 200 and r.json()["fundet"][0]["cvr"] == CVR
    assert web.get("/api/cvr-opslag?lat=40&lon=10").status_code == 422  # not Denmark


def test_reported_fields_page_needs_a_cvr(web):
    page = web.get("/bedrift/faellesskema")
    assert page.status_code == 200 and "CVR-nummer på" in page.text


def test_fetch_preview_and_import_reported_fields(web, app_db):
    post(web, "/bedrift/oplysninger", "/bedrift/oplysninger", navn="Gården", cvr=CVR)
    r = post(
        web, "/bedrift/faellesskema/hent", "/bedrift/faellesskema", aar=["2026", "2025", "2019"]
    )
    assert r.status_code == 303
    page = web.get(r.headers["location"])
    assert "2026: 12 marker" in page.text and "Ikke hentet: 2019" in page.text
    with Session(app_db) as db:
        assert db.scalar(select(func.count()).select_from(FaellesskemaMark)) == 25
    preview = web.get("/bedrift/faellesskema?vis=2026&vis=2025")
    assert "11 nye marker" in preview.text and "15-0, 15-1" in preview.text
    with Session(app_db) as db:
        assert db.scalar(select(func.count()).select_from(Mark)) == 0  # preview saves nothing
    done = post(
        web,
        "/bedrift/faellesskema/importer",
        "/bedrift/faellesskema?vis=2026",
        aar=["2026", "2025"],
    )
    assert done.status_code == 200 and "11 nye marker" in done.text
    with Session(app_db) as db:
        assert db.scalar(select(func.count()).select_from(Mark)) >= 11
    assert audit(app_db, "faellesskema_importeret")[0].efter["marker_oprettet"] >= 11
    # the fields are on the field list for 2026
    assert "15-1" in web.get("/marker?saeson=2026").text


def test_property_parcels_fetch_select_and_add(web, app_db):
    post(web, "/bedrift/oplysninger", "/bedrift/oplysninger", navn="Gården", cvr=CVR)
    post(web, "/bedrift/faellesskema/hent", "/bedrift/faellesskema", aar=["2026"])
    post(web, "/bedrift/faellesskema/importer", "/bedrift/faellesskema?vis=2026", aar=["2026"])
    empty = web.get("/bedrift/ejendom")
    assert "Hent matrikler omkring markerne" in empty.text
    r = post(web, "/bedrift/ejendom/hent", "/bedrift/ejendom")
    assert r.status_code == 303
    page = web.get(r.headers["location"])
    assert "197 jordstykker hentet" in page.text and 'id="ejendomskort"' in page.text
    assert KEY not in page.text
    geo = web.get("/api/jordstykker").json()
    assert len(geo["features"]) == 197
    with Session(app_db) as db:
        chosen = db.scalars(select(Jordstykke.id).where(Jordstykke.valgt)).all()
    keep = chosen[1:]
    post(web, "/bedrift/ejendom/valg", "/bedrift/ejendom", valgt=[str(i) for i in keep])
    with Session(app_db) as db:
        assert set(db.scalars(select(Jordstykke.id).where(Jordstykke.valgt))) == set(keep)
    assert audit(app_db, "ejendom_aendret")[0].efter["fjernet"]
    added = post(
        web,
        "/bedrift/ejendom/tilfoej",
        "/bedrift/ejendom",
        ejerlavskode="781551",
        matrikelnummer="14c",
    )
    assert added.status_code == 303 and "14c" in web.get(added.headers["location"]).text
    farm_page = web.get("/bedrift/oplysninger")
    assert "jordstykker" in farm_page.text and "Hentet: 2026" in farm_page.text


def test_property_without_fields_says_what_to_do(web):
    r = post(web, "/bedrift/ejendom/hent", "/bedrift/ejendom")
    assert r.status_code == 422 and "markerne først" in r.text


def test_farm_pages_need_login(client):
    for path in (
        "/bedrift",
        "/bedrift/oplysninger",
        "/bedrift/markaar/2026",
        "/bedrift/faellesskema",
        "/bedrift/ejendom",
        "/api/jordstykker",
    ):
        assert client.get(path).status_code in (302, 303, 401), path


def test_the_year_is_chosen_once_in_the_menu(web, app_db):
    """U5: the menu's year picker sets the year for every page; a year in the address wins."""
    from sqlalchemy.orm import Session

    from markregister import marker
    from tests.geofixtures import rect

    with Session(app_db) as db:
        marker.create_field(db, 2025, "1", "Gammel", rect(0, 0, 50, 50), confirm_overlap=True)
        marker.create_field(db, 2026, "1", "Ny", rect(0, 0, 50, 50), confirm_overlap=True)
        db.commit()
    page = web.get("/plan").text
    csrf = csrf_from(web.get("/plan"))
    assert 'action="/markaar"' in page and 'class="yearpick"' not in page
    r = web.post("/markaar", data={"csrf_token": csrf, "aar": "2025", "tilbage": "/plan"})
    assert r.status_code == 303 and r.headers["location"] == "/plan"
    assert "Driftsplan 2025" in web.get("/plan").text  # PO 2026-12-13 (UI approved): its name
    assert (
        "Drift" in web.get("/drift").text
        and '<option value="2025" selected>' in web.get("/drift").text
    )
    assert "Driftsplan 2026" in web.get("/plan?aar=2026").text  # the address wins
    r = web.post("/markaar", data={"csrf_token": csrf, "aar": "2025", "tilbage": "//evil.example"})
    assert r.headers["location"] == "/bedrift"
