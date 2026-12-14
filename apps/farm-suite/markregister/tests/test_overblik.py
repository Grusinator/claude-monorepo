"""Season summary (O3)."""

from datetime import date
from decimal import Decimal as D

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import overblik, plan
from markregister.models import Dyrkningsomraade
from tests.helpers import csrf_from, login
from tests.test_udbytte import harvested_field


def _plan_more(db):
    area = db.scalar(select(Dyrkningsomraade.id).where(Dyrkningsomraade.navn.is_not(None)))
    for status, when in (("udfoert", date(2026, 4, 1)), ("planlagt", date(2026, 9, 1))):
        work = plan.PlannedWork(
            "jordbearbejdning", when, detaljer={"redskab": "Grubber"}, status=status
        )
        plan.plan_work(db, 2026, [area], work, None)


def test_season_per_crop_and_variety(db):
    harvested_field(db)  # 6 ha spring barley Laureate, 30 t at 18 % water
    _plan_more(db)
    (r,) = overblik.season(db, 2026)
    assert (r.navn, r.areal_ha, r.hoestet_t, r.t_ha) == (
        "Vårbyg, Laureate",
        D("6.00"),
        D("30.0"),
        D("5.0"),
    )
    assert r.standard_t_ha == D("4.8")  # 30 x 82 / 85 / 6
    assert r.koersler == [("Jordbearbejdning", 1, 1), ("Høst", 1, 0)]
    assert overblik.season(db, 2025) == []


def test_season_page(client, user, app_db):
    with Session(app_db) as db:
        harvested_field(db)
        db.commit()
    login(client, user)
    client.headers.update({"x-csrf-token": csrf_from(client.get("/inputs"))})
    page = client.get("/overblik?saeson=2026").text
    assert "Sæsonopgørelse 2026" in page and "Vårbyg, Laureate" in page
    assert "30,0" in page and "5,0" in page and "Høst 1" in page
