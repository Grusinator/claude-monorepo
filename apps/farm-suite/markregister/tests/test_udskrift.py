"""The field plan for the tractor (O5): one sheet per field with a map and planned passes."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import plan, udskrift
from markregister.models import Dyrkningsomraade
from tests.helpers import login
from tests.test_udbyttemodel import setup


def _data(db):
    v = setup(db)  # field 1 "Mosen": 4 ha spring barley in 2027
    area = db.scalar(select(Dyrkningsomraade.id).where(Dyrkningsomraade.mark_version_id == v.id))
    plan.plan_work(
        db,
        2027,
        [area],
        plan.PlannedWork("jordbearbejdning", date(2027, 3, 20), redskab="Harve", dybde_cm=5),
        None,
    )
    db.flush()


def test_sheet_has_map_areas_and_passes(db):
    _data(db)
    (s,) = udskrift.sheets(db, 2027)
    assert s.marknr == "1" and len(s.viewbox.split()) == 4
    (a,) = s.omraader
    assert a.sti.startswith("M") and a.afgroede == "Vårbyg" and a.farve == "#e2b54a"
    (k,) = s.koersler
    assert k.dato == date(2027, 3, 20) and "Harve" in k.detaljer


def test_print_page(client, user, app_db):
    with Session(app_db) as db:
        _data(db)
        db.commit()
    login(client, user)
    page = client.get("/bedrift/udskrift?saeson=2027").text
    assert "Markplan til traktoren 2027" in page and '<svg class="fieldmap"' in page
    assert "Mark 1 · Mosen" in page and "20.03.2027" in page and "data-print" in page
