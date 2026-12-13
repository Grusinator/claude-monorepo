"""P10 part 1: the crops we plan with (organic, common and a few odd ones), each with an assumed
nitrogen response (not linear), an assumed price, and whether it is perennial; a field's lock for
the optimiser; the machines' effective hectares per hour, diesel and contractor prices."""

import csv
from decimal import Decimal as D

import pytest
from sqlalchemy import select

from markregister import afgroedeprofiler as P
from markregister import marker, maskiner, optimering, priser
from markregister.markplan import Choice
from markregister.models import Bedrift, MarkVersion, Maskine
from tests.test_optimering import RAPE
from tests.test_udbyttemodel import setup

NAMES = [
    "Vinterhvede", "Vårhvede", "Vinterrug", "Vårrug", "Vinterbyg", "Vårbyg", "Havre", "Triticale",
    "Vinterspelt", "Vårspelt", "Hestebønner", "Ærter", "Lupin", "Linser", "Vinterraps", "Oliehør",
    "Solsikke", "Hamp", "Boghvede", "Quinoa", "Kommen", "Majshelsæd", "Kløvergræs", "Brak", "Pil",
]  # fmt: skip


def test_every_planned_crop_has_a_profile_with_real_crop_codes():
    from markregister.data import __path__ as data

    with open(f"{data[0]}/afgroedekoder-2026.csv", encoding="utf-8") as f:
        codes = {int(r[0]) for r in csv.reader(f, delimiter=";") if r and r[0].isdigit()}
    assert [p.navn for p in P.PROFILES.values()] == NAMES
    for p in P.PROFILES.values():
        assert p.koder and set(p.koder) <= codes, p.navn
        assert P.for_code(p.koder[0]) is p
    assert P.for_code(999999) is None


def test_the_response_is_not_linear_and_levels_off():
    wheat = P.PROFILES["vinterhvede"].kurve("oeko")
    ys = [wheat.udbytte(n) for n in range(0, 301, 30)]
    steps = [b - a for a, b in zip(ys, ys[1:], strict=False)]
    assert ys[0] == pytest.approx(wheat.y0)
    assert all(s2 <= s1 + 1e-9 for s1, s2 in zip(steps, steps[1:], strict=False))  # less per kg
    assert steps[0] > 0 and steps[-1] == pytest.approx(0)  # flat after the plateau
    assert wheat.udbytte(wheat.n_plateau + 50) == pytest.approx(wheat.ymax)
    beans = P.PROFILES["hestebonner"].kurve("oeko")
    assert beans.udbytte(0) == beans.udbytte(150)  # legumes do not answer to N
    assert P.PROFILES["vinterhvede"].kurve("konv").ymax > wheat.ymax  # organic yields less


def test_the_economic_optimum_lies_below_the_plateau_and_falls_with_the_n_price():
    c = P.PROFILES["vinterhvede"].kurve("konv")
    cheap, dear = c.optimum(D(1650), D(8)), c.optimum(D(1650), D(20))
    assert 0 < dear < cheap < c.n_plateau
    assert 150 <= c.optimum(D(1650), D(12)) <= 230  # near the wheat norm at today's prices
    assert P.PROFILES["hestebonner"].kurve("oeko").optimum(D(4200), D(12)) == 0


def test_perennials():
    for key in ("pil", "kloevergraes", "kommen"):
        assert P.PROFILES[key].flerarig, key
    assert not P.PROFILES["vaarbyg"].flerarig
    assert P.is_perennial(592) and not P.is_perennial(1) and not P.is_perennial(None)


def test_a_crop_without_a_price_gets_the_assumed_one_for_the_farms_form(db):
    farm = marker.default_farm(db)
    assert farm.dyrkningsformer == ["konventionel"]
    p = priser.price_for(db, 53, {}, public={})  # buckwheat: no own or public price
    assert p.antaget and p.kr_pr_t == P.PROFILES["boghvede"].pris["konv"]
    farm.dyrkningsformer = ["oekologisk"]
    db.flush()
    assert priser.farm_form(db) == "oeko"
    p = priser.price_for(db, 53, {}, form="oeko", public={})
    assert p.kr_pr_t == P.PROFILES["boghvede"].pris["oeko"] and "antaget" in p.grundlag


def test_a_locked_field_keeps_its_crop_in_the_suggestion(db):
    v = setup(db, RAPE)  # spring barley
    priser.add_price(db, 1, __import__("datetime").date.today(), D(1500), "kontrakt",
                     None, None, None, None)  # fmt: skip
    # PO 2026-12-13: the plan and its lock are per dyrkningsområde
    from markregister.models import Dyrkningsomraade
    from tests.helpers import area_of

    area = db.get(Dyrkningsomraade, area_of(db, v))
    assert area.laast is None and not optimering.locked(area, 1)
    opts, _, _ = optimering.options(db, 2027)
    assert len({o.kode for o in opts[area.id]}) > 1
    area.laast = True
    db.flush()
    opts, _, _ = optimering.options(db, 2027)
    assert {o.kode for o in opts[area.id]} == {1}  # only the plan's own crop
    assert optimering.locked(v, 592) is True  # willow: locked by default ...
    v.laast = False
    assert optimering.locked(v, 592) is False  # ... and can be unlocked
    assert Choice(1).kode == 1


def test_a_machines_effective_capacity_diesel_and_contractor(db):
    plough = Maskine(navn="Plov", kategori="plov", arbejdsbredde_m=1.4, hastighed_kmt=6,
                     pris_kr_time=300)  # fmt: skip
    db.add(plough)
    db.flush()
    assert maskiner.capacity_ha_t(plough, 0.75) == D("0.63")  # width x speed x efficiency
    plough.kapacitet_ha_t = D("0.5")
    assert maskiner.capacity_ha_t(plough, 0.75) == D("0.5")  # the farm's own figure wins
    bare = Maskine(navn="Harve", kategori="harve")
    assert maskiner.capacity_ha_t(bare, 0.75) is None
    proposed = maskiner.proposed(bare)
    assert proposed.kapacitet_ha_t > 0 and proposed.diesel_l_t > 0
    cost = maskiner.hours_and_costs(plough, D(2), D(11))
    assert cost.timer == D(4) and cost.diesel_l == D(4) * maskiner.proposed(plough).diesel_l_t
    assert cost.diesel_kr == cost.diesel_l * 11 and cost.egne_kr == D(1200)
    assert cost.maskinstation_kr == 0 and cost.foreslaaet  # the diesel figure is proposed
    plough.diesel_l_t = D(15)
    plough.maskinstation_kr_ha = D(600)
    hired = maskiner.hours_and_costs(plough, D(2), D(11))
    assert hired.maskinstation_kr == D(1200) and hired.diesel_kr == 0 and hired.egne_kr == 0
    assert not hired.foreslaaet
    guessed = maskiner.hours_and_costs(bare, D(3), D(11))
    assert guessed.foreslaaet and guessed.timer == (D(3) / proposed.kapacitet_ha_t).quantize(
        D("0.01")
    )


def test_the_new_settings_are_stored(db):
    farm = marker.default_farm(db)
    farm.dyrkningsformer = ["oekologisk", "regenerativ"]
    m = Maskine(navn="Strigle", kategori="strigle", kapacitet_ha_t=D("5.5"), diesel_l_t=D(6),
                maskinstation_kr_ha=None)  # fmt: skip
    db.add(m)
    db.flush()
    db.expire_all()
    assert db.scalar(select(Bedrift)).dyrkningsformer == ["oekologisk", "regenerativ"]
    assert db.get(Maskine, m.id).kapacitet_ha_t == D("5.5")
    assert MarkVersion.laast.nullable


def test_a_crop_without_statistics_gets_its_yield_from_the_curve(db):
    from markregister import markplan
    from tests.helpers import area_of

    v = setup(db, RAPE)
    area = area_of(db, v)
    r = markplan.evaluate(db, 2027, {area: Choice(53)}, "boghvede")  # buckwheat
    fp = r.marker[0]
    assert fp.udbytte_antaget and fp.udbytte_t_ha > 0 and fp.pris_kr_t is not None
    assert fp.db_kr is not None and not fp.mangler
    assert not markplan.evaluate(db, 2027, {area: Choice(1)}, "byg").marker[0].udbytte_antaget


def test_the_pages_for_farming_form_and_machines(client, user, app_db):
    from sqlalchemy.orm import Session

    from markregister import antagelser
    from tests.helpers import csrf_from, login

    login(client, user)
    page = client.get("/bedrift/oplysninger")
    assert "Dyrkningsform" in page.text
    r = client.post("/bedrift/dyrkningsform", data={"csrf_token": csrf_from(page),
                    "form": ["oekologisk", "konventionel"]})  # fmt: skip
    assert r.status_code == 422
    r = client.post("/bedrift/dyrkningsform", data={"csrf_token": csrf_from(page),
                    "form": ["oekologisk", "regenerativ"]}, follow_redirects=False)  # fmt: skip
    assert r.status_code == 303
    with Session(app_db) as db:
        assert marker.default_farm(db).dyrkningsformer == ["oekologisk", "regenerativ"]
    page = client.get("/maskiner?ny=1")
    for name in ("kapacitet", "diesel", "maskinstation"):
        assert f'name="{name}"' in page.text
    r = client.post("/maskiner", data={"csrf_token": csrf_from(page), "navn": "Plov",
                    "kategori": "plov", "kapacitet": "0,7", "diesel": "15",
                    "maskinstation": ""}, follow_redirects=False)  # fmt: skip
    assert r.status_code == 303
    with Session(app_db) as db:
        m = db.scalar(select(Maskine).where(Maskine.navn == "Plov"))
        assert m.kapacitet_ha_t == D("0.7") and m.diesel_l_t == D(15)
    listing = client.get("/maskiner").text
    assert "0,7" in listing and "foreslået" in listing
    assert antagelser.DIESEL_KR_PER_L > 0


def test_the_lock_on_the_field_plan_page(client, user, app_db):
    from sqlalchemy.orm import Session

    from markregister.models import Dyrkningsomraade
    from tests.helpers import area_of, csrf_from, login

    with Session(app_db) as db:
        v = setup(db, RAPE)
        mid = area_of(db, v)  # PO 2026-12-13: the lock is per dyrkningsområde, set on Afgrødeplan
        db.commit()
    login(client, user)
    page = client.get("/plan/bord?saeson=2027")
    assert f'name="laas_{mid}"' in page.text and "Efter afgrøden (ikke låst)" in page.text
    r = client.post("/plan/bord", data={"csrf_token": csrf_from(page), "saeson": "2027",
                    f"laas_{mid}": "ja", "handling": "gem"}, follow_redirects=False)  # fmt: skip
    assert r.status_code == 303
    with Session(app_db) as db:
        assert db.get(Dyrkningsomraade, mid).laast is True
