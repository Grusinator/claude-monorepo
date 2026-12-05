"""Gross margin per field (V18): yield x price - inputs at purchase price, and what is missing."""

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import daekningsbidrag, goedning, inputs, marker, plan, priser, udbyttemodel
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


def test_margin_of_a_field(db):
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


def test_margin_page(client, user, app_db):
    with Session(app_db) as db:
        field_with_costs(db)
        db.commit()
    login(client, user)
    page = client.get("/bedrift/daekningsbidrag?saeson=2027").text
    assert "Dækningsbidrag 2027" in page and "NS 27-4" in page and "pris for afgrøden" in page
    assert "/bedrift/daekningsbidrag?saeson=2027" in client.get("/bedrift?aar=2027").text
    with Session(app_db) as db:
        priser.add_price(
            db, 1, date(2026, 11, 1), Decimal(1500), "kontrakt", None, None, None, None
        )
        db.commit()
    page = client.get("/bedrift/daekningsbidrag?saeson=2027").text
    assert "Arealtilskud" in page and "6.310 kr. (satser fra 2026)" in page
