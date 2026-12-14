"""Assumptions the farm adjusts (V25): standards with the farm's changes on top, used by the
models, edited on Viden → Antagelser, kept apart per farm and logged."""

from decimal import Decimal as D
from urllib.parse import unquote

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import antagelser as A
from markregister import markplan, udvaskning, vanding
from markregister.db import use_farm
from markregister.models import Antagelse, AuditLog, Bedrift
from tests.helpers import area_of, login
from tests.test_udbyttemodel import setup


def test_values_overlay_the_standards():
    v = A.Values({"LEACH_BASE.ler": D("45.500"), "IRRIGATION_MM": D("80.000"), "GONE": D(1)})
    assert v.LEACH_BASE["ler"] == 45.5 and A.LEACH_BASE["ler"] == 40  # the module is untouched
    assert v.IRRIGATION_MM == 80 and isinstance(v.IRRIGATION_MM, int)
    assert v.changed == {"LEACH_BASE.ler": 45.5, "IRRIGATION_MM": 80}
    assert A.DEFAULT.get("ROOT_DM.vaarsaed") == 6 and A.default("N_KR_PER_KG") == 12
    assert len(A.BY_KEY) == len(A.ITEMS)  # unique keys
    for i in A.ITEMS:  # every standard lies inside its own limits
        assert i.lo <= A.default(i.key) <= i.hi, i.key


def test_change_validate_and_reset(db):
    assert A.of(db).N_KR_PER_KG == 12
    assert A.change(db, "N_KR_PER_KG", "14,5", " konsulent ", None) == (12, 14.5)
    assert A.of(db).N_KR_PER_KG == 14.5  # the cache was dropped
    row = db.scalar(select(Antagelse))
    assert row.vaerdi == D("14.5") and row.begrundelse == "konsulent"
    assert A.change(db, "N_KR_PER_KG", "14.5", None, None) is None  # nothing new
    for text, msg in (("x", "tal"), ("101", "mellem 0 og 100"), ("-1", "mellem"), ("nan", "")):
        with pytest.raises(A.AssumptionError, match=msg):
            A.change(db, "N_KR_PER_KG", text, None, None)
    with pytest.raises(A.AssumptionError, match="helt tal"):
        A.change(db, "IRRIGATION_MM", "80.5", None, None)
    with pytest.raises(A.AssumptionError, match="Ukendt"):
        A.change(db, "NOPE", "1", None, None)
    # writing the standard again removes the change
    assert A.change(db, "N_KR_PER_KG", "12", None, None) == (14.5, 12)
    assert db.scalar(select(Antagelse)) is None and A.of(db).changed == {}
    A.change(db, "ROOT_DM.vaarsaed", "8", None, None)
    assert A.reset(db, "ROOT_DM.vaarsaed") == 8 and A.reset(db, "ROOT_DM.vaarsaed") is None
    assert A.of(db).ROOT_DM["vaarsaed"] == 6


def test_the_models_use_the_farms_values(db):
    v = setup(db)  # 4 ha spring barley on JB 1
    v.mark.kan_vandes = True
    choice = {area_of(db, v): markplan.Choice(1, True)}
    (f,) = markplan.evaluate(db, 2027, choice, "x").marker
    A.change(db, "IRRIGATION_KR_PER_MM_HA", "15", None, None)
    A.change(db, "LEACH_BASE.uvandet_grovsand", "100", None, None)
    (g,) = markplan.evaluate(db, 2027, choice, "x").marker
    # 100 mm at 7 kr more per mm, 4 ha (P16: the standard is 8 kr/mm/ha besides electricity)
    assert g.omkostning_kr - f.omkostning_kr == 7 * 100 * 4
    assert g.udvaskning_kg_ha == pytest.approx(f.udvaskning_kg_ha * 100 / 80, abs=0.2)
    assert vanding.balance(db, 2027).marker[0].taw_mm == 60.0
    A.change(db, "AWC_MM_PER_DM.uvandet_grovsand", "12", None, None)
    A.change(db, "IRRIGATION_THRESHOLD", "0.4", None, None)
    w = vanding.balance(db, 2027).marker[0]
    assert (w.taw_mm, w.taerskel_mm) == (72.0, 28.8)
    # without a session: the standards
    assert udvaskning.leaching("ler", "Vårbyg", "korn", False, None, None).rodzone_kg_ha == 40


def test_each_farm_has_its_own(app_db, app_engine):
    with Session(app_db) as owner:
        farms = [Bedrift(navn="A"), Bedrift(navn="B")]
        owner.add_all(farms)
        owner.commit()
        a, b = (f.id for f in farms)
    with Session(app_engine) as db:
        use_farm(db, a)
        A.change(db, "N_KR_PER_KG", "20", None, None)
        db.commit()
        assert A.of(db).N_KR_PER_KG == 20
        use_farm(db, b)
        assert A.of(db).N_KR_PER_KG == 12  # the cache follows the farm
        A.change(db, "N_KR_PER_KG", "9", None, None)
        db.commit()
        use_farm(db, a)
        assert A.of(db).N_KR_PER_KG == 20


def test_assumptions_page(client, user, app_db):
    login(client, user)
    page = client.get("/viden/antagelser").text
    assert "Antagelser i modellerne" in page and 'name="v_N_KR_PER_KG"' in page
    assert "Afgrødekoefficient, vaarsaed" in page and "Nulstil</button>" not in page
    token = page.split('name="csrf_token" value="')[1].split('"')[0]
    r = client.post(
        "/viden/antagelser",
        data={"csrf_token": token, "v_N_KR_PER_KG": "15", "v_IRRIGATION_MM": "100",
              "v_ROOT_DM.vaarsaed": "7", "begrundelse": "Konsulent 2027"},
    )  # fmt: skip
    assert r.status_code == 303 and "2 antagelser" in unquote(r.headers["location"])
    page = client.get(r.headers["location"]).text
    assert 'value="15"' in page and "Konsulent 2027" in page and 'value="N_KR_PER_KG"' in page
    with Session(app_db) as db:
        log = db.scalar(select(AuditLog).where(AuditLog.handling == "antagelse_aendret"))
        assert log.foer == {"N_KR_PER_KG": 12, "ROOT_DM.vaarsaed": 6}
        assert log.efter["ROOT_DM.vaarsaed"] == 7 and log.bruger_id == user.id
    bad = client.post("/viden/antagelser", data={"csrf_token": token, "v_N_KR_PER_KG": "abc"})
    assert bad.status_code == 422 and "skriv et tal" in bad.text and 'value="abc"' in bad.text
    r = client.post("/viden/antagelser", data={"csrf_token": token, "nulstil": "N_KR_PER_KG"})
    assert r.status_code == 303
    with Session(app_db) as db:
        assert db.scalars(select(Antagelse.noegle)).all() == ["ROOT_DM.vaarsaed"]
    r = client.post("/viden/antagelser", data={"csrf_token": token, "v_N_KR_PER_KG": "12"})
    assert "Ingen" in unquote(r.headers["location"])
