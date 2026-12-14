"""The field plan: each field worked out with the models (yield, costs, N, leaching, emission),
irrigation and catch crops in the plan, a scenario carried over to the plan."""

from datetime import date
from decimal import Decimal as D

import pytest
from sqlalchemy.orm import Session

from markregister import bord, markplan, priser, scenarier, udvaskning
from markregister.models import MarkFakta
from tests.helpers import area_of, csrf_from, login
from tests.test_udbyttemodel import setup

RAPE = [{"aar": 2026, "kode": 22, "afgroede": "Vinterraps", "pct": 100}]


def test_leaching_model():
    barley = udvaskning.leaching("uvandet_grovsand", "Vårbyg", "korn", False, 118, 118)
    assert (barley.rodzone_kg_ha, barley.udledning_kg_ha, barley.retention_kilde) == (
        80.0, 32.0, "antaget",
    )  # fmt: skip
    wheat = udvaskning.leaching("ler", "Vinterhvede", "korn", True, 200, 180, retention_pct=80)
    # 40 x 0.85 - 12 (P14: a catch crop on clay) + 0.3 x 20 = 28.0; 20 % reaches the coast
    assert (wheat.rodzone_kg_ha, wheat.udledning_kg_ha) == (28.0, 5.6)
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
    irrigated = markplan.evaluate(db, 2027, {area_of(db, v): markplan.Choice(1, True)}, "Vandet")
    (g,) = irrigated.marker
    assert g.vanding_faktor == pytest.approx(59 / 47, abs=0.001)
    assert g.n_kg_ha == 136  # the irrigated column (154) less the rape
    # P16: 100 mm (no DMI history) x 4 ha: electricity 0.43 kWh/m3 at 1.5 kr + 8 kr/mm/ha work
    irrigation = 100 * 4 * 10 * D("0.43") * D("1.5") + 100 * 4 * 8
    assert g.omkostning_kr == (2200 + 136 * 12) * 4 + irrigation
    facts = db.get(MarkFakta, v.id)
    facts.kvote_kg, facts.retention_pct = D(100), D(80)
    (h,) = markplan.evaluate(db, 2027, {area_of(db, v): 1}, "x").marker
    assert h.udledning_kg == 64 and h.udledning_graense_kg == 100 and not h.over_graensen


def test_irrigation_and_catch_crop_in_the_plan_and_a_scenario_carried_over(db):
    """PO 2026-12-13: per dyrkningsområde, set on Afgrødeplan (bord); markplan.set_field is gone."""
    v = setup(db, RAPE)
    a = area_of(db, v)
    bord.save(db, 2027, {a: markplan.Choice(1, True, True)})
    assert markplan.plan_choices(db, 2027) == {a: (1, True, True)}
    assert v.mark.kan_vandes and v.vandes  # irrigated means it can be; the field sums up
    s = scenarier.create(db, 2027, "Hestebønner")
    assert scenarier.choices_of(db, s.id) == {a: (1, True, True)}
    scenarier.set_choices(db, s.id, {a: markplan.Choice(31, False, False)})
    changed, kept = scenarier.apply_to_plan(db, s.id)
    assert changed == ["Område 1"] and kept == []
    assert markplan.plan_choices(db, 2027) == {a: (31, False, False)}


def test_markplan_page(client, user, app_db):
    with Session(app_db) as db:
        v = setup(db, RAPE)
        db.commit()
        mark_id, area = v.mark_id, area_of(db, v)
    login(client, user)
    page = client.get("/bedrift/markplan?saeson=2027").text
    # P11 (PO 2026-12-12): "Markplan" is now the page with the passes.
    # PO 2026-12-13: the calculation is per dyrkningsområde and only shown here; the choices
    # (irrigation, catch crop) are made on Afgrødeplan (/plan/bord). P16: can it be irrigated is
    # set on Markgrænser, and the mm follow the weather (no mm on the board).
    assert (
        "Beregning pr. område 2027" in page
        and "N-udledning til kysten" in page
        and "Markdata" in page
    )
    board = client.get("/plan/bord?saeson=2027")
    r = client.put(f"/api/marker/{mark_id}/vanding", json={"saeson": 2027, "kan_vandes": True},
                   headers={"X-CSRF-Token": csrf_from(board)})  # fmt: skip
    assert r.status_code == 200
    board = client.get("/plan/bord?saeson=2027")
    form = {"csrf_token": csrf_from(board), "saeson": "2027", f"kode_{area}": "1"}
    form |= {f"vandes_{area}": "1", f"efter_{area}": "Olieræddike", "handling": "gem"}
    r = client.post("/plan/bord", data=form, follow_redirects=False)
    assert r.status_code == 303
    assert "100 mm*" in client.get("/plan/bord?saeson=2027").text  # the norm, assumed
    page = client.get("/bedrift/markplan?saeson=2027").text
    assert "Efterafgrøde: −" in page and "kg N/ha" in page  # P14: kg N/ha off, by soil
    old = client.post("/bedrift/markplan", data={"csrf_token": form["csrf_token"]},
                      follow_redirects=False)  # fmt: skip
    assert old.status_code == 303 and old.headers["location"].startswith("/plan/bord")
    board = client.get(
        "/plan/bord?saeson=2027"
    ).text  # P10 (PO 2026-12-11): linked from the board, not a tab
    assert "/bedrift/markplan?saeson=2027" in board
    assert "Kvælstofpris" in client.get("/viden/antagelser").text
