"""The field plan: each field worked out with the models (yield, costs, N, leaching, emission),
irrigation and catch crops in the plan, a scenario carried over to the plan."""

from datetime import date
from decimal import Decimal as D

import pytest
from sqlalchemy.orm import Session

from markregister import markplan, priser, scenarier, udvaskning
from markregister.models import MarkFakta
from tests.helpers import login
from tests.test_udbyttemodel import setup

RAPE = [{"aar": 2026, "kode": 22, "afgroede": "Vinterraps", "pct": 100}]


def test_leaching_model():
    barley = udvaskning.leaching("uvandet_grovsand", "Vårbyg", "korn", False, 118, 118)
    assert (barley.rodzone_kg_ha, barley.udledning_kg_ha, barley.retention_kilde) == (
        80.0, 32.0, "antaget",
    )  # fmt: skip
    wheat = udvaskning.leaching("ler", "Vinterhvede", "korn", True, 200, 180, retention_pct=80)
    # 40 x 0.85 x 0.65 + 0.3 x 20 = 28.1; 20 % reaches the coast
    assert (wheat.rodzone_kg_ha, wheat.udledning_kg_ha) == (28.1, 5.6)
    wet = udvaskning.leaching(None, "Vårbyg", "korn", False, None, None, 600, 400)
    assert wet.rodzone_kg_ha == pytest.approx(65 * 1.5**0.8, abs=0.1)


def test_a_field_worked_out(db):
    v = setup(db, RAPE)
    priser.add_price(db, 1, date.today(), D(1500), "kontrakt", None, None, None, None)
    plan = markplan.evaluate(db, 2027, markplan.plan_choices(db, 2027), "Planen")
    (f,) = plan.marker
    assert f.n_kg_ha == 118 and f.n_kvote_kg == 472  # (136 - 18) x 4 ha
    assert f.omkostning_kr == (2200 + 118 * 12) * 4
    assert f.db_kr == f.indtaegt_kr - f.omkostning_kr
    assert (f.udvaskning_kg_ha, f.udledning_kg) == (80.0, 128)
    assert plan.udledning_kvote_kg is None  # no UMR limit fetched
    irrigated = markplan.evaluate(db, 2027, {v.mark_id: markplan.Choice(1, True)}, "Vandet")
    (g,) = irrigated.marker
    assert g.vanding_faktor == pytest.approx(59 / 47, abs=0.001)
    assert g.n_kg_ha == 136  # the irrigated column (154) less the rape
    assert g.omkostning_kr == (2200 + 136 * 12 + 100 * 10) * 4
    facts = db.get(MarkFakta, v.id)
    facts.kvote_kg, facts.retention_pct = D(100), D(80)
    (h,) = markplan.evaluate(db, 2027, {v.mark_id: 1}, "x").marker
    assert h.udledning_kg == 64 and h.udledning_graense_kg == 100 and not h.over_graensen


def test_irrigation_and_catch_crop_in_the_plan_and_a_scenario_carried_over(db):
    v = setup(db, RAPE)
    markplan.set_field(db, 2027, v.mark_id, True, 80, True, False)
    assert markplan.plan_choices(db, 2027) == {v.mark_id: (1, True, True)}
    assert v.mark.kan_vandes  # irrigated means it can be
    with pytest.raises(markplan.PlanError, match="500"):
        markplan.set_field(db, 2027, v.mark_id, True, 900, True, True)
    s = scenarier.create(db, 2027, "Hestebønner")
    assert scenarier.choices_of(db, s.id) == {v.mark_id: (1, True, True)}
    scenarier.set_choices(db, s.id, {v.mark_id: markplan.Choice(31, False, False)})
    changed, kept = scenarier.apply_to_plan(db, s.id)
    assert changed == ["Mark 1"] and kept == []
    assert markplan.plan_choices(db, 2027) == {v.mark_id: (31, False, False)}


def test_markplan_page(client, user, app_db):
    with Session(app_db) as db:
        v = setup(db, RAPE)
        db.commit()
        mark_id = v.mark_id
    login(client, user)
    page = client.get("/bedrift/markplan?saeson=2027").text
    # P11 (PO 2026-12-12): "Markplan" is now the page with the passes
    assert (
        "Beregning pr. mark 2027" in page
        and "N-udledning til kysten" in page
        and "Markdata" in page
    )
    token = page.split('name="csrf_token" value="')[1].split('"')[0]
    form = {"csrf_token": token, "saeson": "2027", f"vandes_{mark_id}": "1"}
    form |= {f"mm_{mark_id}": "60", f"efter_{mark_id}": "1"}
    r = client.post("/bedrift/markplan", data=form)
    assert r.status_code == 303
    page = client.get("/bedrift/markplan?saeson=2027").text
    assert 'value="60"' in page and "Efterafgrøde: × 0.65" in page
    bad = client.post(
        "/bedrift/markplan", data={"csrf_token": token, "saeson": "2027", f"mm_{mark_id}": "x"}
    )
    assert bad.status_code == 422
    board = client.get(
        "/plan/bord?saeson=2027"
    ).text  # P10 (PO 2026-12-11): linked from the board, not a tab
    assert "/bedrift/markplan?saeson=2027" in board
    assert "Kvælstofpris" in client.get("/viden/antagelser").text
