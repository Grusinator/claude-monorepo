"""The pages for the input catalogue (T3.1) and registering field work (T4.1, T4.6)."""

import re

import pytest
from shapely.geometry import LineString
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import afgroeder, marker, omraader
from markregister.models import Dyrkningsomraade, Input
from tests.geofixtures import X0, Y0, rect
from tests.helpers import csrf_from, login


@pytest.fixture
def farm(app_db):
    with Session(app_db) as db:
        afgroeder.import_file(db, None)
        v = marker.create_field(db, 2027, "A", "Bakken", rect(0, 0, 100, 1000))
        omraader.split_field(db, v, "A", [LineString([(X0 + 40, Y0), (X0 + 40, Y0 + 1000)])])
        db.commit()
        parts = {p.navn: p.id for p in db.scalars(select(Dyrkningsomraade))}
        return v.mark_id, parts


@pytest.fixture
def web(client, user, farm):
    login(client, user)
    return client


def add_input(web, **data):
    page = web.get("/inputs")
    return web.post("/inputs", data={"csrf_token": csrf_from(page), **data})


def submit(web, mark_id, type_, **data):
    page = web.get(f"/log/ny?saeson=2027&type={type_}&mark={mark_id}")
    assert page.status_code == 200
    fields = {
        "csrf_token": csrf_from(page),
        "type": type_,
        "mark_id": str(mark_id),
        "saeson": "2027",
        "dato": "2027-04-15",
        "klient_uuid": re.search(r'name="klient_uuid" value="([^"]+)"', page.text).group(1),
    }
    return web.post("/log/ny", data={**fields, **data})


# --- input catalogue ---


def test_add_and_remove_inputs(web, app_db):
    r = add_input(web, type="goedning", navn="NPK 21-3-10", n="21", p="3", k="10")
    assert r.status_code == 303
    page = web.get(r.headers["location"]).text
    assert "NPK 21-3-10 er tilføjet" in page and "N 21 · P 3 · K 10 %" in page
    with Session(app_db) as db:
        item = db.scalar(select(Input))
    page = web.get("/inputs")
    r = web.post(f"/inputs/{item.id}/fjern", data={"csrf_token": csrf_from(page)})
    assert "er fjernet" in web.get(r.headers["location"]).text


def test_plant_protection_without_reg_nr_is_refused_on_the_page(web):
    r = add_input(web, type="middel", navn="Middel X")
    assert r.status_code == 422 and "registreringsnummer" in r.text


# --- registering work ---


def test_the_old_log_goes_to_drift_and_plan(web):
    """U4: the Log tab is gone; its addresses lead to Drift's log and to Plan."""
    r = web.get("/log?saeson=2027")
    assert r.status_code == 303 and r.headers["location"] == "/drift?aar=2027#driftslog"
    assert web.get("/log/ny?saeson=2027").headers["location"] == "/plan?aar=2027"
