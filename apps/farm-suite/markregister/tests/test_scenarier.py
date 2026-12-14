"""Scenarios (V19): a copy of the plan's crops, changed and compared; the plan is never touched."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from markregister import priser, scenarier
from tests.helpers import area_of, login
from tests.test_udbyttemodel import setup

RAPE = [{"aar": 2026, "kode": 22, "afgroede": "Vinterraps", "pct": 100}]


def test_a_scenario_against_the_plan(db, no_assumed_figures):
    v = setup(db, RAPE)  # 4 ha spring barley after rape, JB 1
    priser.add_price(db, 1, date.today(), Decimal(1500), "kontrakt", None, None, None, None)
    s = scenarier.create(db, 2027, "Raps igen")
    assert scenarier.crops_of(db, s.id) == {v.mark_id: 1}
    plan = scenarier.evaluate(db, 2027, scenarier.plan_crops(db, 2027), "Planen")
    assert (
        plan.indtaegt_kr > 0 and plan.n_kvote_kg == (136 - 18) * 4 and plan.saedskifte_point == 100
    )
    assert plan.tilskud_kr == 6310 and plan.db_med_tilskud_kr == plan.db_kr + 6310  # basic payment
    scenarier.set_crops(db, s.id, {v.mark_id: 22})  # winter rape right after rape
    alt = scenarier.evaluate(db, 2027, scenarier.crops_of(db, s.id), s.navn)
    assert alt.alvorlige == 1 and alt.saedskifte_point == 70
    assert alt.indtaegt_kr == 0 and alt.mangler == 1  # no statistics or price for rape here
    assert alt.n_kvote_kg == (159 - 18) * 4  # rape after rape: its value is deducted too
    assert scenarier.plan_crops(db, 2027) == {v.mark_id: 1}  # the plan is untouched
    with pytest.raises(scenarier.ScenarioError, match="navn"):
        scenarier.create(db, 2027, " ")
    with pytest.raises(scenarier.ScenarioError, match="ingen marker"):
        scenarier.create(db, 2031, "Senere")
    scenarier.delete(db, s.id)


def test_scenario_pages(client, user, app_db):
    with Session(app_db) as db:
        v = setup(db, RAPE)
        db.commit()
        mark_id = area_of(db, v)  # PO 2026-12-13: a scenario holds a choice per area
    login(client, user)
    page = client.get("/bedrift/scenarier?saeson=2027").text
    assert "Scenarier 2027" in page and "Planen" in page and "Dækningsbidrag med tilskud" in page
    token = page.split('name="csrf_token" value="')[1].split('"')[0]
    r = client.post(
        "/bedrift/scenarier", data={"csrf_token": token, "saeson": "2027", "navn": "Ærter"}
    )
    assert r.status_code == 303
    url = r.headers["location"]
    r = client.post(url, data={"csrf_token": token, f"omr_{mark_id}": "30"})
    assert r.status_code == 303
    page = client.get(url).text
    assert "Ærter (2027)" in page and "ændret" in page
    overview = client.get("/bedrift/scenarier?saeson=2027").text
    assert "<strong>Ærter</strong>" in overview
    bad = client.post(url, data={"csrf_token": token, f"omr_{mark_id}": "x"})
    assert bad.status_code == 422
    r = client.post(f"{url}/slet", data={"csrf_token": token})
    assert r.status_code == 303 and "Ærter" not in client.get("/bedrift/scenarier?saeson=2027").text
