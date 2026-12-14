"""Gross margin per field (V18): yield x price - inputs at purchase price, and what is missing."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import (
    antagelser,
    daekningsbidrag,
    goedning,
    inputs,
    marker,
    maskiner,
    plan,
    priser,
    udbyttemodel,
)
from markregister.models import Dyrkningsomraade
from tests.helpers import login
from tests.test_udbyttemodel import setup

RAPE = [{"aar": 2026, "kode": 22, "afgroede": "Vinterraps", "pct": 100}]


def field_with_costs(db):
    v = setup(db, RAPE)
    area = db.scalar(select(Dyrkningsomraade.id).where(Dyrkningsomraade.mark_version_id == v.id))
    ns = inputs.create(db, inputs.parse_form("goedning", "NS 27-4", "kg", "", "27", "", ""))
    goedning.register(
        db, ns.id, date(2026, 11, 1), "koeb", Decimal(1000), None, None, Decimal(3000)
    )
    pk = inputs.create(db, inputs.parse_form("goedning", "PK 0-4-21", "kg", "", "", "4", "21"))
    for item, dose in ((ns, Decimal(200)), (pk, Decimal(100))):
        plan.plan_work(
            db,
            2027,
            [area],
            plan.PlannedWork("goedskning", date(2027, 4, 1), input_id=item.id, dosis_pr_ha=dose),
            None,
        )
    return v


def test_margin_of_a_field(db, no_assumed_figures):
    v = field_with_costs(db)
    (row,) = daekningsbidrag.per_field(db, 2027)
    assert row.mangler == ["pris for afgrøden (Salg og priser)", "købspris for PK 0-4-21 (Lager)"]
    assert row.db_kr is None and row.omkostning_kr == Decimal(2400)  # 200 kg x 4 ha x 3 kr
    priser.add_price(db, 1, date(2026, 11, 1), Decimal(1500), "kontrakt", None, None, None, None)
    (row,) = daekningsbidrag.per_field(db, 2027)
    t_ha = udbyttemodel.estimate(db, marker.default_farm(db), v, 2027, 1).forventet_t_ha
    assert row.indtaegt_kr == round(Decimal(str(t_ha)) * 1500 * 4)
    assert row.db_kr == row.indtaegt_kr - 2400 and row.db_lav_kr < row.db_kr < row.db_hoej_kr
    assert row.db_kr_ha == round(row.db_kr / 4)
    assert row.mangler == ["købspris for PK 0-4-21 (Lager)"]


def test_margin_page(client, user, app_db, no_assumed_figures):
    with Session(app_db) as db:
        field_with_costs(db)
        db.commit()
    login(client, user)
    page = client.get("/bedrift/daekningsbidrag?saeson=2027").text
    assert "Dækningsbidrag 2027" in page and "NS 27-4" in page and "pris for afgrøden" in page
    assert "/bedrift/daekningsbidrag?saeson=2027" in client.get("/overblik?saeson=2027").text
    with Session(app_db) as db:
        priser.add_price(
            db, 1, date(2026, 11, 1), Decimal(1500), "kontrakt", None, None, None, None
        )
        db.commit()
    page = client.get("/bedrift/daekningsbidrag?saeson=2027").text
    assert "Arealtilskud" in page and "6.310 kr. (satser fra 2026)" in page


def test_machine_capacity_and_cost_per_ha():
    m = maskiner.Maskine(arbejdsbredde_m=Decimal(3), hastighed_kmt=Decimal(8), pris_kr_time=None)
    assert maskiner.capacity_ha_t(m, 0.75) == Decimal("1.80")  # 3 m x 8 km/t / 10 x 0,75
    assert maskiner.cost_kr_ha(m, 0.75) is None
    m.pris_kr_time = Decimal(900)
    assert maskiner.cost_kr_ha(m, 0.75) == 500
    assert maskiner.parse_form("Harve", "harve", pris="1.200").pris_kr_time == 1200
    with pytest.raises(maskiner.MachineError):
        maskiner.parse_form("Harve", "harve", pris="-5")


def test_machine_hours_are_a_cost_in_the_margin(db):
    v = setup(db)  # 4 ha spring barley in 2027
    area = db.scalar(select(Dyrkningsomraade.id).where(Dyrkningsomraade.mark_version_id == v.id))
    harrow = maskiner.create(db, maskiner.parse_form("Harve", "harve", bredde="4", hastighed="10"))
    plan.plan_work(
        db,
        2027,
        [area],
        plan.PlannedWork("jordbearbejdning", date(2027, 4, 1), redskab_id=harrow.id),
        None,
    )
    (row,) = daekningsbidrag.per_field(db, 2027)
    assert "timepris for Harve (Maskiner)" in row.mangler and row.omkostning_kr == 0
    harrow.pris_kr_time = Decimal(600)
    eff = antagelser.of(db).FIELD_EFFICIENCY
    (row,) = daekningsbidrag.per_field(db, 2027)
    (cost,) = row.omkostninger  # 4 ha / (4 x 10 / 10 x 0,75 = 3 ha/t) = 1,33 t x 600 kr.
    assert eff == 0.75 and cost.maengde == Decimal("1.33") and cost.kr == 798
    assert row.omkostning_kr == 798 and not any("Harve" in m for m in row.mangler)


def test_shopping_list_from_the_plan(client, user, app_db):
    with Session(app_db) as db:
        field_with_costs(db)  # NS: 1000 kg on stock, 800 planned; PK: none on stock, 400 planned
        rows = goedning.stock(db)
        (pk,) = goedning.shopping_list(db, rows)
        assert pk.input.navn == "PK 0-4-21" and pk.maengde == 400 and pk.kr is None
        db.commit()
    login(client, user)
    page = client.get("/lager").text
    assert "Indkøbsliste" in page and "PK 0-4-21" in page and "varer uden pris" in page
