"""P4-P6: the season plan as a table, choosing areas for a pass, and copying passes."""

from datetime import date
from decimal import Decimal

import pytest
from shapely.geometry import mapping
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister import aktiviteter, goedning, inputs, plan, saesonplan, striber
from markregister.models import (
    Afgroedevalg,
    Aktivitet,
    AktivitetInput,
    AktivitetOmraade,
    AuditLog,
    Dyrkningsomraade,
    MarkVersion,
)
from tests.geofixtures import to_wgs84
from tests.helpers import csrf_from
from tests.test_markside import FIELD, crops, field, parts  # noqa: F401  (fixtures)

WHEAT, BARLEY = 11, 1


def _ns(db):
    n, p, k, s = goedning.form_values("goedning", "27", "", "", "4")
    return inputs.create(db, inputs.parse_form("goedning", "NS 27-4", "kg", "", n, p, k, s, ""))


def _work(db, area, type_, day, saeson=2027, **kw):
    (a,) = plan.plan_work(db, saeson, [area], plan.PlannedWork(type_, day, **kw), None)
    db.flush()
    return a


def _on(db, area):
    """The live passes on an area, by date."""
    return db.scalars(
        select(Aktivitet)
        .join(AktivitetOmraade, AktivitetOmraade.aktivitet_id == Aktivitet.id)
        .where(AktivitetOmraade.omraade_id == area)
        .order_by(Aktivitet.dato)
    ).all()


@pytest.fixture
def last_year(client, field, parts):  # noqa: F811
    """A field in 2026 with one area; returns the area's id."""
    token = csrf_from(client.get("/sessioner"))
    r = client.post(
        "/api/marker",
        headers={"x-csrf-token": token},
        json={"saeson": 2026, "marknr": "9", "navn": "Øst", "geometry": mapping(to_wgs84(FIELD))},
    )
    assert r.status_code < 300, r.text
    return r.json()["mark_id"]


def _area_of(db, mark_id):
    return db.scalar(
        select(Dyrkningsomraade.id)
        .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
        .where(MarkVersion.mark_id == mark_id)
    )


def test_season_plan_shows_areas_crops_passes_and_totals(client, app_db, parts):  # noqa: F811
    with Session(app_db) as db:
        plan.set_crop(db, 2027, [parts["3a"]], striber.CropInput(BARLEY, "Laurikka", None, None))
        tillage = _work(db, parts["3a"], "jordbearbejdning", date(2027, 3, 20), redskab="Harve")
        gone = _work(db, parts["3b"], "valsning", date(2027, 4, 20))
        plan.delete_planned(db, gone.id)
        db.commit()
        rows = saesonplan.areas(db, 2027)
        tillage_id = tillage.id
    assert [(r.titel, r.kode, len(r.planlagt)) for r in rows] == [
        ("3a", BARLEY, 1),
        ("3b", None, 0),
    ]
    with_crop, without = saesonplan.totals(rows)
    assert (with_crop.sort, with_crop.areal_ha) == ("Laurikka", 4)
    assert (without.afgroede, without.areal_ha) == ("Ingen afgrøde", 6)
    page = client.get("/plan?aar=2027")  # P11 (PO 2026-12-12): the table is part of Markplan
    assert page.status_code == 200
    assert "Laurikka" in page.text and "20.03.2027 Jordbearbejdning" in page.text
    assert f"vis={tillage_id}" in page.text
    # PO 2026-12-13 (UI approved): the crop areas are on Afgrødeplan
    assert "Areal pr. afgrøde" in client.get("/plan/bord?saeson=2027").text
    assert 'href="/plan?aar=2027"' in client.get("/plan/bord?saeson=2027").text


def test_planning_a_crop_keeps_the_row_spacing_of_the_same_crop(app_db, parts):  # noqa: F811
    with Session(app_db) as db:
        area = [parts["3a"]]
        spacing = select(Afgroedevalg.raekkeafstand_cm).where(Afgroedevalg.omraade_id == area[0])
        plan.set_crop(db, 2027, area, striber.CropInput(BARLEY, None, None, 25))
        plan.set_crop(db, 2027, area, striber.CropInput(BARLEY, "Laurikka", None, None))
        assert db.scalar(spacing) == 25
        plan.set_crop(db, 2027, area, striber.CropInput(WHEAT, None, None, None))
        assert db.scalar(spacing) is None


@pytest.mark.parametrize(
    ("day", "new"),
    [
        (date(2026, 4, 1), date(2027, 4, 7)),  # Wednesday in week 14
        (date(2026, 12, 31), date(2027, 12, 30)),  # week 53 becomes 52
        (date(2027, 1, 1), date(2027, 12, 31)),  # belongs to ISO year 2026, week 53
    ],
)
def test_a_year_on_keeps_week_and_weekday(day, new):
    assert saesonplan.a_year_on(day) == new
    assert new.weekday() == day.weekday()


def test_copy_within_the_season_keeps_dose_and_scales_amounts(client, app_db, parts):  # noqa: F811
    a, b = parts["3a"], parts["3b"]
    with Session(app_db) as db:
        ns = _ns(db)
        dose = {"input_id": ns.id, "dosis_pr_ha": Decimal(200)}
        fert = _work(db, a, "goedskning", date(2027, 4, 1), note="Tidligt", **dose)
        harvest = _work(db, a, "hoest", date(2027, 8, 10), detaljer={"maengde_t": Decimal(20)})
        _work(db, a, "goedskning", date(2026, 10, 1), status="udfoert", **dose)  # done: not offered
        db.commit()
        ids = [fert.id, harvest.id]
    url = f"/plan/kopier?aar=2027&omraade={b}"
    page = client.get(f"{url}&fra={a}")
    assert page.status_code == 200 and page.text.count('name="koersel"') == 2
    form = {"csrf_token": csrf_from(page), "aar": 2027, "fra": a, "omraade": [b], "koersel": ids}
    r = client.post("/plan/kopier", data=form, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("kopieret=2")
    with Session(app_db) as db:
        f, h = _on(db, b)
        assert (f.status, f.dato, f.note) == ("planlagt", date(2027, 4, 1), "Tidligt")
        line = db.scalar(select(AktivitetInput).where(AktivitetInput.aktivitet_id == f.id))
        assert line.dosis_pr_ha == 200 and line.maengde == 1200  # 6 ha
        assert aktiviteter.detail_dict(db, h)["maengde_t"] == 30  # 20 t on 4 ha
        assert len(_on(db, a)) == 3
        assert db.scalar(select(func.count()).where(AuditLog.handling == "plan_kopieret")) == 1
    again = client.get(f"{url}&fra={a}").text  # the same again: warned, not ticked
    assert "har allerede den slags arbejde" in again and " checked" not in again


def test_copy_from_last_season_moves_the_date_a_year(client, app_db, parts, last_year):  # noqa: F811
    b = parts["3b"]
    with Session(app_db) as db:
        src = _area_of(db, last_year)
        seed = inputs.create(db, inputs.parse_form("froe", "Laureate", "kg"))
        sow = _work(
            db,
            src,
            "saaning",
            date(2026, 4, 1),
            2026,
            status="udfoert",
            note="Våd jord",
            input_id=seed.id,
            dosis_pr_ha=Decimal(150),
            detaljer={"afgroede_kode": BARLEY, "parti": "L123"},
        )
        rolled = _work(db, src, "valsning", date(2026, 4, 3), 2026)
        rest = _work(db, src, "valsning", date(2026, 4, 4), 2026)
        rest.rest_af_id = rolled.id
        plan.set_crop(db, 2027, [b], striber.CropInput(WHEAT, None, None, None))
        db.commit()
        found = saesonplan.candidates(db, 2027, src, [b])
        assert [c.row.id for c in found] == [sow.id, rolled.id]  # not the rest of a pass
        assert "ændrer afgrøden" in found[0].advarsler[0] and not found[1].advarsler
        saesonplan.copy(db, 2027, src, [b], [sow.id, rolled.id], None)
        db.commit()
        s, v = _on(db, b)
        assert (s.status, s.dato, s.saeson, s.note) == ("planlagt", date(2027, 4, 7), 2027, None)
        details = aktiviteter.detail_dict(db, s)
        assert details["afgroede_kode"] == BARLEY and details["parti"] is None
        assert (v.status, v.dato) == ("planlagt", date(2027, 4, 9))
    page = client.get(f"/plan/kopier?aar=2027&omraade={b}").text
    assert 'label="2026 (udført og planlagt)"' in page


def test_copy_refuses_what_cannot_be_copied(client, app_db, parts):  # noqa: F811
    a, b = parts["3a"], parts["3b"]
    with Session(app_db) as db:
        ns = _ns(db)
        fert = _work(
            db, a, "goedskning", date(2027, 4, 1), input_id=ns.id, dosis_pr_ha=Decimal(200)
        )
        ns.arkiveret = True
        db.commit()
        for targets, passes, text in [
            ([a], [fert.id], "sig selv"),
            ([b], [], "mindst én"),
            ([b], [fert.id + 999], "Opdatér"),
            ([b], [fert.id], "arkiveret"),
        ]:
            with pytest.raises(plan.PlanError, match=text):
                saesonplan.copy(db, 2027, a, targets, passes, None)
        fert_id = fert.id
    page = client.get(f"/plan/kopier?aar=2027&omraade={b}&fra={a}")
    form = {"csrf_token": csrf_from(page), "aar": 2027, "fra": a, "omraade": [b]}
    r = client.post("/plan/kopier", data={**form, "koersel": [fert_id]})
    assert r.status_code == 422 and "NS 27-4 er arkiveret" in r.text
    with Session(app_db) as db:
        assert _on(db, b) == []
