"""Harvest and straw as estimates (D5)."""

from datetime import date
from decimal import Decimal as D

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import aktiviteter, antagelser, hoest, plan
from markregister.models import AktivitetHoest, Dyrkningsomraade
from tests.helpers import csrf_from, login
from tests.test_udbyttemodel import setup


def test_the_sums():
    assert hoest.total_from_per_ha(D("5.0"), D("4.8")) == D("24.00")
    assert hoest.summary({"maengde_t": 24}, D("4.8"), 15)[0].startswith("24,0 t (5,0 t/ha)")
    assert hoest.straw_total(40, D("0.25")) == D("10.00")
    # 24 t at 18 % water is 24 x 82 / 85 = 23.15 t at 15 %
    assert hoest.at_standard(24, 18, 15) == D("23.15")
    text = hoest.summary(
        {"maengde_t": 24, "vand_pct": 18, "metode": "laes", "halm_t": 10, "halm_baller": 40,
         "halm_t_balle": 0.25, "halm_metode": "skoen"},
        D("4.8"),
        15,
    )  # fmt: skip
    assert text == [
        "24,0 t (5,0 t/ha), 18,0 % vand = 23,2 t ved 15 % (læs)",
        "halm 10,0 t (40 baller à 0,25 t) (skøn)",
    ]
    assert hoest.at_standard(24, 18, None) is None  # grass has no standard water


def _area(db):
    return db.scalar(select(Dyrkningsomraade.id).where(Dyrkningsomraade.navn.is_not(None)))


def test_per_ha_and_bales_are_stored_as_totals(db):
    setup(db)  # 4 ha spring barley in 2027
    work = plan.PlannedWork(
        "hoest",
        date(2027, 8, 10),
        detaljer={"maengde_t_ha": D(5), "vand_pct": D(18), "halm_baller": 40,
                  "halm_t_balle": D("0.25")},
    )  # fmt: skip
    (a,) = plan.plan_work(db, 2027, [_area(db)], work, None)
    row = db.get(AktivitetHoest, a.id)
    assert row.maengde_t == 20 and row.halm_t == 10 and row.halm_metode == "skoen"
    (shown,) = plan.planned(db, 2027)
    assert "20,0 t (5,0 t/ha), 18,0 % vand = 19,3 t ved 15 % (skøn)" in shown.detaljer
    assert "halm 10,0 t (40 baller à 0,25 t)" in shown.detaljer

    # a new per-ha figure replaces the old total; a bale count alone gives a new straw total
    rev = aktiviteter.Revision(
        dato=date(2027, 8, 10), detaljer={"maengde_t_ha": D(6), "halm_baller": 50}
    )
    aktiviteter.edit_planned(db, a.id, rev)
    db.expire_all()
    row = db.get(AktivitetHoest, a.id)
    assert row.maengde_t == 24 and row.halm_t == D("12.5")

    # straw in tonnes only: the weight per bale follows from a bale count
    rev = aktiviteter.Revision(dato=date(2027, 8, 10), detaljer={"halm_t": D(15)})
    aktiviteter.edit_planned(db, a.id, rev)
    db.expire_all()
    row = db.get(AktivitetHoest, a.id)
    assert row.halm_t == 15 and row.halm_t_balle == D("0.300")


def test_standard_water_is_an_assumption(db):
    setup(db)
    assert hoest.standard_water(db, "korn") == 15
    antagelser.change(db, "STANDARD_WATER.korn", "14", "egen handel", None)
    assert hoest.standard_water(db, "korn") == 14
    assert hoest.standard_water(db, "graes") is None


def test_wrong_straw_method_is_refused(db):
    setup(db)
    work = plan.PlannedWork(
        "hoest", date(2027, 8, 10), detaljer={"halm_t": D(3), "halm_metode": "gaet"}
    )
    with pytest.raises(plan.PlanError, match="halmen"):
        plan.plan_work(db, 2027, [_area(db)], work, None)


def test_harvest_form_per_ha_on_the_plan_page(client, user, app_db):
    with Session(app_db) as db:
        setup(db)
        area = _area(db)
        db.commit()
    login(client, user)
    client.headers.update({"x-csrf-token": csrf_from(client.get("/inputs"))})
    r = client.post(
        "/api/plan/2027/arbejde",
        json={
            "omraader": [area],
            "type": "hoest",
            "dato": "2027-08-15",
            "detaljer": {"maengde_t_ha": "5,5", "halm_t": "8"},
        },
    )
    assert r.status_code == 200, r.text
    page = client.get("/plan?aar=2027").text
    assert "22,0 t (5,5 t/ha)" in page and "halm 8,0 t" in page
    assert 'name="halm_baller"' in page
