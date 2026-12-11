"""The year wheel (V22): deadlines with source, unconfirmed dates marked, passes per month."""

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import aarshjul, inputs, plan
from markregister.models import Dyrkningsomraade
from tests.helpers import login
from tests.test_udbyttemodel import setup


def test_deadlines_of_a_plan_year():
    ds = {d.titel.split(" (")[0]: d for d in aarshjul.deadlines(2027)}
    gkea = ds["Indberet efterafgrøder og gødningsplanlægning"]
    assert gkea.dato == date(2026, 9, 10) and not gkea.bekraeftet  # confirmed for 2026 only
    assert (
        ds["Nedskriv efterafgrøder"].dato == date(2027, 1, 31)
        and ds["Nedskriv efterafgrøder"].bekraeftet
    )
    fs = ds["Fællesskema og markkort"]
    assert fs.dato == date(2027, 4, 22) and not fs.bekraeftet and fs.kilde.startswith("https://")


def test_wheel_counts_passes(db):
    v = setup(db)
    area = db.scalar(select(Dyrkningsomraade.id).where(Dyrkningsomraade.mark_version_id == v.id))
    ns = inputs.create(db, inputs.parse_form("goedning", "NS 27-4", "kg", "", "27", "", ""))
    for day in (date(2027, 4, 1), date(2027, 4, 20)):
        work = plan.PlannedWork("goedskning", day, input_id=ns.id, dosis_pr_ha=Decimal(100))
        plan.plan_work(db, 2027, [area], work, None)
    months = aarshjul.wheel(db, 2027)
    assert [(m.aar, m.maaned) for m in months][:2] == [(2026, 8), (2026, 9)] and len(months) == 12
    april = next(m for m in months if m.maaned == 4)
    assert april.koersler == {"Gødskning": (2, 0)}
    assert [d.titel for d in april.frister] == ["Fællesskema og markkort"]


def test_wheel_page(client, user, app_db):
    with Session(app_db) as db:
        setup(db)
        db.commit()
    login(client, user)
    page = client.get("/bedrift/aarshjul?saeson=2027").text
    assert "Årshjul 2026/2027" in page and "ikke bekræftet" in page and "lbst.dk" in page
    page = client.get(
        "/plan/saeson?saeson=2027"
    ).text  # P10 (PO 2026-12-11): linked from Sæsonplan, not a tab
    assert "/bedrift/aarshjul?saeson=2027" in page
