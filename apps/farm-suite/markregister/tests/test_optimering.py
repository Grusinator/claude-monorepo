"""Optimisation (V21): most income under an N ceiling, rotation respected, saved as a scenario."""

from datetime import date
from decimal import Decimal as D

from sqlalchemy.orm import Session

from markregister import optimering, priser, scenarier
from markregister.optimering import Option
from tests.helpers import login
from tests.test_udbyttemodel import setup

RAPE = [{"aar": 2026, "kode": 22, "afgroede": "Vinterraps", "pct": 100}]


def test_knapsack():
    fallow = Option(310, "Brak", D(0), D(0))
    opts = {
        1: [Option(11, "Hvede", D(10000), D(400)), Option(1, "Byg", D(7000), D(250)), fallow],
        2: [Option(11, "Hvede", D(9000), D(380)), Option(1, "Byg", D(6500), D(240)), fallow],
    }
    pick = optimering.solve(opts, D(1000))
    assert [pick[1].kode, pick[2].kode] == [11, 11]
    pick = optimering.solve(opts, D(650))  # wheat + barley beats two barleys (16.500 > 13.500)
    assert (pick[1].kode, pick[2].kode) == (11, 1)
    pick = optimering.solve(opts, D(300))
    assert sorted(o.kode for o in pick.values()) == [1, 310]
    assert optimering.solve({1: [Option(11, "Hvede", D(1), D(50))]}, D(10)) is None


def test_suggestion_on_a_field(db):
    v = setup(db, RAPE)
    priser.add_price(db, 1, date.today(), D(1500), "kontrakt", None, None, None, None)
    s = optimering.suggest(db, 2027)  # ceiling: the plan's own quota
    assert s.valg[v.mark_id].kode == 1 and s.indtaegt_kr > 0
    assert any(t.startswith("Vinterraps") for t in s.udeladt[v.mark_id])  # rape after rape
    assert optimering.suggest(db, 2027, D(0)).valg[v.mark_id].kode == optimering.FALLOW
    sc = optimering.save_as_scenario(db, 2027, optimering.suggest(db, 2027, D(0)), "Uden N")
    assert scenarier.crops_of(db, sc.id) == {v.mark_id: optimering.FALLOW}
    assert scenarier.plan_crops(db, 2027) == {v.mark_id: 1}  # never written into the plan


def test_suggestion_page(client, user, app_db):
    with Session(app_db) as db:
        setup(db, RAPE)
        priser.add_price(db, 1, date.today(), D(1500), "kontrakt", None, None, None, None)
        db.commit()
    login(client, user)
    page = client.get("/bedrift/optimering?saeson=2027&loft=0").text
    assert "Forslag til afgrøder 2027" in page and "Brak" in page and "Afvejning" in page
    token = page.split('name="csrf_token" value="')[1].split('"')[0]
    r = client.post(
        "/bedrift/optimering",
        data={"csrf_token": token, "saeson": "2027", "loft": "0", "navn": "Uden N"},
    )
    assert r.status_code == 303 and "/bedrift/scenarier/" in r.headers["location"]
    assert "/bedrift/optimering?saeson=2027" in client.get("/bedrift/scenarier?saeson=2027").text
