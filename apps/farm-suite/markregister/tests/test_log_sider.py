"""The pages for the input catalogue (T3.1) and registering field work (T4.1, T4.6)."""

import re

import pytest
from shapely.geometry import LineString
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import afgroeder, aktiviteter, marker, omraader
from markregister.models import Afgroedevalg, Aktivitet, AuditLog, Dyrkningsomraade, Input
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


def test_step_one_offers_types_and_fields(web, farm):
    page = web.get("/log/ny?saeson=2027").text
    assert "Hvad er der lavet?" in page and "Jordbearbejdning" in page and ">A · Bakken<" in page


def test_step_two_shows_strips_and_tillage_fields(web, farm):
    mark_id, _ = farm
    page = web.get(f"/log/ny?saeson=2027&type=jordbearbejdning&mark={mark_id}").text
    assert "A a" not in page and "Aa · 4,00 ha" in page and "Ab · 6,00 ha" in page
    assert 'name="redskab"' in page and "Plov" in page and 'name="dybde"' in page


def test_registering_tillage_on_one_strip(web, farm, app_db, user):
    mark_id, parts = farm
    r = submit(
        web,
        mark_id,
        "jordbearbejdning",
        omraade=[str(parts["Ab"])],
        redskab="Plov",
        dybde="22",
        note="Tung jord i bunden",
    )
    assert r.status_code == 200 and "Gemt" in r.text and "6,00 ha" in r.text
    with Session(app_db) as db:
        a = db.scalar(select(Aktivitet))
        d = aktiviteter.detail_dict(db, a)
        assert (d["redskab"], d["dybde_cm"], d["vender_jord"], a.udfoert_af) == (
            "Plov",
            22,
            True,
            user.id,
        )
        audit = db.scalar(select(AuditLog).where(AuditLog.handling == "aktivitet_oprettet"))
        assert audit.efter["areal_ha"] == 6.0
    log = web.get("/log?saeson=2027").text
    assert "Jordbearbejdning" in log and "Mark A: Ab" in log and "Plov, 22 cm, vender jorden" in log
    assert "Tung jord i bunden" in log and user.navn in log


def test_sowing_with_seed_from_the_catalogue_sets_the_crop(web, farm, app_db):
    mark_id, parts = farm
    add_input(web, type="froe", navn="Hestebønner Fuego")
    with Session(app_db) as db:
        seed = db.scalar(select(Input))
    r = submit(
        web,
        mark_id,
        "saaning",
        omraade=[str(parts["Aa"]), str(parts["Ab"])],
        afgroede_kode="31",
        sort="Fuego",
        udsaed_maengde="220",
        udsaed_enhed="kg/ha",
        raekkeafstand="50",
        input_id=[str(seed.id), "", ""],
        dosis=["220", "", ""],
        maengde=["", "", ""],
    )
    assert r.status_code == 200
    with Session(app_db) as db:
        assert {c.hovedafgroede_kode for c in db.scalars(select(Afgroedevalg))} == {31}
    log = web.get("/log?saeson=2027").text
    assert "Hestebønner Fuego: 220 kg/ha · i alt 2.200 kg" in log


def test_a_mistake_keeps_what_was_typed_and_saves_nothing(web, farm, app_db):
    mark_id, parts = farm
    r = submit(
        web, mark_id, "jordbearbejdning", omraade=[str(parts["Aa"])], dybde="10", note="husk dette"
    )
    assert r.status_code == 422 and "Vælg hvilket redskab" in r.text and "husk dette" in r.text
    with Session(app_db) as db:
        assert db.scalar(select(Aktivitet)) is None


def test_sending_the_same_form_twice_saves_once(web, farm, app_db):
    mark_id, parts = farm
    page = web.get(f"/log/ny?saeson=2027&type=radrensning&mark={mark_id}")
    data = {
        "csrf_token": csrf_from(page),
        "type": "radrensning",
        "mark_id": str(mark_id),
        "saeson": "2027",
        "dato": "2027-05-10",
        "omraade": [str(parts["Aa"])],
        "klient_uuid": re.search(r'name="klient_uuid" value="([^"]+)"', page.text).group(1),
    }
    first = web.post("/log/ny", data=data)
    second = web.post("/log/ny", data=data)
    assert first.status_code == second.status_code == 200
    assert "allerede gemt" in second.text
    with Session(app_db) as db:
        assert len(db.scalars(select(Aktivitet)).all()) == 1


def test_empty_log_invites_to_register(web):
    assert "+ Registrér arbejde" in web.get("/log?saeson=2027").text
