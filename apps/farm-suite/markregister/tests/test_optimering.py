"""Optimisation (V21): most gross margin under the N emission ceiling, saved as a scenario."""

from datetime import date
from decimal import Decimal as D

from sqlalchemy.orm import Session

from markregister import optimering, priser, scenarier
from markregister.models import MarkFakta
from markregister.optimering import Option
from tests.helpers import area_of, login
from tests.test_udbyttemodel import setup

RAPE = [{"aar": 2026, "kode": 22, "afgroede": "Vinterraps", "pct": 100}]


def test_knapsack():
    fallow = Option(310, "Brak", D(-300), D(10))
    opts = {
        1: [Option(11, "Hvede", D(10000), D(140)), Option(1, "Byg", D(7000), D(100)), fallow],
        2: [Option(11, "Hvede", D(9000), D(130)), Option(1, "Byg", D(6500), D(95)), fallow],
    }
    pick = optimering.solve(opts, D(1000))
    assert [pick[1].kode, pick[2].kode] == [11, 11]
    pick = optimering.solve(opts, D(240))  # wheat + barley beats two barleys (16.500 > 13.500)
    assert (pick[1].kode, pick[2].kode) == (11, 1)
    pick = optimering.solve(opts, D(120))
    assert sorted(o.kode for o in pick.values()) == [1, 310]
    assert optimering.solve(opts, D(5)) is None


def field(db):
    v = setup(db, RAPE)  # 4 ha spring barley after rape, JB 1 (coarse sand)
    priser.add_price(db, 1, date.today(), D(1500), "kontrakt", None, None, None, None)
    return v


def test_the_ceiling_decides_catch_crops_and_fallow(db, no_assumed_figures):
    v = field(db)
    s = optimering.suggest(db, 2027)  # no UMR limit fetched: the plan's own emission
    assert "planens egen" in s.loft_kilde and s.valg[area_of(db, v)].choice == (1, False, False)
    assert any(t.startswith("Vinterraps") for t in s.udeladt[area_of(db, v)])  # rape after rape
    # barley 128 kg N to the coast, with a catch crop 77 (P14: 80 - 32 kg N/ha on sand, undersown
    # in the barley), fallow 45 (see test_markplan)
    s = optimering.suggest(db, 2027, D(100))
    assert s.valg[area_of(db, v)].choice == (1, False, True) and s.udledning_kg == D(77)
    assert optimering.suggest(db, 2027, D(60)).valg[area_of(db, v)].kode == optimering.FALLOW
    assert not optimering.suggest(db, 2027, D(10)).muligt
    db.get(MarkFakta, v.id).kvote_kg = D(90)
    s = optimering.suggest(db, 2027)
    assert "udledningskvote" in s.loft_kilde and s.valg[area_of(db, v)].efterafgroede
    sc = optimering.save_as_scenario(db, 2027, s, "Under kvoten")
    assert scenarier.choices_of(db, sc.id) == {area_of(db, v): (1, False, True)}
    assert scenarier.plan_crops(db, 2027) == {v.mark_id: 1}  # not in the plan until carried over


def test_irrigation_is_a_candidate_where_the_field_can_be_irrigated(db, no_assumed_figures):
    v = field(db)
    v.mark.kan_vandes = True
    s = optimering.suggest(db, 2027, D(1000))
    assert s.valg[area_of(db, v)].vandes  # irrigated barley on coarse sand pays at 1.500 kr/t


def test_suggestion_page(client, user, app_db):
    with Session(app_db) as db:
        field(db)
        db.commit()
    login(client, user)
    page = client.get("/bedrift/optimering?saeson=2027&loft=100").text
    assert "Forslag til markplan 2027" in page and "efterafgrøde" in page and "Afvejning" in page
    token = page.split('name="csrf_token" value="')[1].split('"')[0]
    r = client.post(
        "/bedrift/optimering",
        data={"csrf_token": token, "saeson": "2027", "loft": "100", "navn": "Under 100"},
    )
    assert r.status_code == 303 and "/bedrift/scenarier/" in r.headers["location"]
    assert "Ingen plan holder" in client.get("/bedrift/optimering?saeson=2027&loft=5").text
