"""The field page's tabs (O1) and the yield per season of the field's areas (O3)."""

from datetime import date
from decimal import Decimal as D

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import markside, plan, udbytte
from markregister.models import Dyrkningsomraade
from tests.helpers import login
from tests.test_udbytte import harvested_field


def _field(db):
    mark_id = harvested_field(db)  # 6 ha spring barley Laureate in 2026, 30 t harvested
    area = db.scalar(select(Dyrkningsomraade.id).where(Dyrkningsomraade.navn.is_not(None)))
    work = plan.PlannedWork(
        "jordbearbejdning", date(2026, 4, 1), detaljer={"redskab": "Plov"}, status="udfoert"
    )
    plan.plan_work(db, 2026, [area], work, None)
    plan.plan_work(db, 2026, [area], plan.PlannedWork("valsning", date(2026, 9, 1)), None)
    udbytte.add(db, mark_id, 2024, 11, D("8.5"), None, "vejet", None, None)
    return mark_id


def test_history_per_season(db):
    h = markside.history(db, _field(db))
    s2026, s2024 = h.saesoner
    assert (s2026.saeson, s2026.sammensaetning, s2026.vendt) == (2026, "Vårbyg (Laureate)", True)
    (area,) = s2026.omraader
    assert (area.hoestet_t, area.t_ha) == (D("30.0"), D("5.0"))
    assert s2024.indtastet == [("Vinterhvede", D("8.5"))]
    assert h.vendt_tekst == "Pløjet i 1 af 2 sæsoner, senest 2026."


def test_tabs(client, user, app_db):
    with Session(app_db) as db:
        mark_id = _field(db)
        db.commit()
    login(client, user)
    base = f"/marker/{mark_id}?saeson=2026"
    page = client.get(base).text
    for label in ("Oversigt", "Kørsler", "Historik", "Grænse"):
        assert label in page
    assert "Gem afgrøde" in page
    page = client.get(base + "&fane=koersler").text
    assert "Tromling" in page and "Høst" in page and "Plov" in page
    page = client.get(base + "&fane=historik").text
    assert "Pløjet i 1 af 2 sæsoner" in page and "5,0 t/ha" in page and "8,5 t/ha" in page
    page = client.get(base + "&fane=graense").text
    assert "<svg" in page and "6,00" in page
    assert client.get(base + "&fane=noget").status_code == 200  # falls back to Oversigt
