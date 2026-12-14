"""P15 (PO 2026-12-14): manure has a kind, each kind its utilisation in Antagelser, and the farm's
manure is measured from the plan instead of assumed.

The utilisation per kind is the legal requirement in the guidance "Vejledning om gødsknings- og
harmoniregler, planperioden 2026/2027" (Styrelsen for Grøn Arealomlægning og Vandmiljø),
Oversigt 5.6. The catch crop's effect is higher on farms with more than 80 kg N/ha in manure
(DCA rapport 174, 2020: sand 45 instead of 32, clay 24 instead of 12 kg N/ha).
"""

from decimal import Decimal as D

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import (
    antagelser,
    goedning,
    inputs,
    kvaelstof,
    markplan,
    plan,
    striber,
    udvaskning,
)
from markregister.models import Dyrkningsomraade, Input
from tests.helpers import login
from tests.test_goedning import post, web  # noqa: F401
from tests.test_kvaelstof import field_with_plan


def manure(db, navn, art="", udnyttelse=""):
    n, p, k, s = goedning.form_values("husdyrgoedning", "5", "", "", "")
    return inputs.create(db, inputs.parse_form("husdyrgoedning", navn, "t", "", n, p, k, s,
                                               udnyttelse, husdyr_art=art))  # fmt: skip


def test_the_utilisation_per_kind_is_the_legal_requirement():
    u = antagelser.MANURE_UTILISATION
    assert (u["svinegylle"], u["kvaeggylle"], u["fjerkraegylle"], u["pelsdyrgylle"]) == (
        80,
        75,
        80,
        75,
    )
    assert (u["dybstroelse"], u["fjerkrae"], u["heste"], u["ajle"], u["fiber"]) == (
        50,
        70,
        55,
        85,
        55,
    )
    assert (u["kvaeg_direkte"], u["svin_direkte"], u["fjerkrae_direkte"]) == (50, 50, 70)
    assert (u["anden_direkte"], u["anden"], u["biokul"]) == (55, 55, 0)
    items = [i for i in antagelser.ITEMS if i.key.startswith("MANURE_UTILISATION.")]
    assert len(items) == len(u) and {i.gruppe for i in items} == {antagelser.MANURE}
    assert antagelser.CATCH_CROP_EFFECT_HIGH == {"sand": 45, "ler": 24}
    assert antagelser.MANURE_HIGH_KG_N_HA == 80


def test_manure_has_a_kind(db):
    pig = manure(db, "Gylle fra søer", "svinegylle")
    assert pig.husdyr_art == "svinegylle" and pig.udnyttelse_pct is None
    assert goedning.utilisation(pig) == 80
    assert goedning.content_text(pig) == "5 kg N pr. t · svinegylle · udnyttelse 80 % (krav)"
    own = manure(db, "Kvæggylle", udnyttelse="70")  # the kind from the name
    assert own.husdyr_art == "kvaeggylle" and goedning.utilisation(own) == 70
    assert manure(db, "Fast møg").husdyr_art == "anden"
    with pytest.raises(inputs.InputError, match="art"):
        manure(db, "Hvalgylle", "hvalgylle")
    ns = inputs.create(db, inputs.parse_form("goedning", "NS 27-4", "kg", "", "27"))
    assert ns.husdyr_art is None


def test_the_kinds_requirement_counts_when_there_is_no_own_value(db):
    field_with_plan(db)  # 200 kg NS 27 and 20 t cattle slurry (5 kg N/t) per ha on 4 ha
    slurry = db.scalar(select(Input).where(Input.navn == "Kvæggylle"))
    slurry.udnyttelse_pct = None
    db.flush()
    (row,) = kvaelstof.per_field(db, 2027)
    assert row.tilfoert_kg == D("516.0")  # (54 + 100 × 75 %) × 4
    antagelser.change(db, "MANURE_UTILISATION.kvaeggylle", "60", "Test", None)
    (row,) = kvaelstof.per_field(db, 2027)
    assert row.tilfoert_kg == D("456.0")  # (54 + 60) × 4


def test_the_farms_manure_is_measured_from_the_plan(db):
    field_with_plan(db)
    assert goedning.manure_n_per_ha(db, 2027) == D("100.0")  # total N, not the utilised
    assert goedning.manure_n_per_ha(db, 2030) == D(0)


def test_the_catch_crop_effect_follows_the_farms_manure():
    low = udvaskning.leaching("uvandet_grovsand", "Vårbyg", "korn", True, 118, 118, manure_kg_ha=60)
    assert low.rodzone_kg_ha == 48.0  # 80 - 32
    assert "Efterafgrøde: −32 kg N/ha (sand; husdyrgødning 60 kg N/ha)." in low.forklaring
    high = udvaskning.leaching("uvandet_grovsand", "Vårbyg", "korn", True, 118, 118,
                               manure_kg_ha=100)  # fmt: skip
    assert high.rodzone_kg_ha == 35.0  # 80 - 45
    assert "Efterafgrøde: −45 kg N/ha (sand; husdyrgødning 100 kg N/ha)." in high.forklaring
    clay = udvaskning.leaching("ler", "Vinterhvede", "korn", True, 180, 180, manure_kg_ha=81)
    assert clay.rodzone_kg_ha == 10.0  # 40 × 0.85 - 24


def test_the_plan_uses_the_measured_manure(db):
    v = field_with_plan(db)  # 100 kg N/ha in manure
    area = db.scalar(select(Dyrkningsomraade.id).where(Dyrkningsomraade.mark_version_id == v.id))
    plan.set_crop(db, 2027, [area], striber.CropInput(1, None, "Græs (udlæg)"))
    assert markplan.Context(db, 2027).manure_kg_ha == D("100.0")
    (fp,) = markplan.evaluate(db, 2027, markplan.plan_choices(db, 2027), "Planen").marker
    assert (
        "Efterafgrøde: −45 kg N/ha (sand; husdyrgødning 100 kg N/ha)." in fp.udvaskning_forklaring
    )


def test_the_pages(web, app_db):  # noqa: F811
    page = web.get("/lager")
    assert 'name="husdyr_art"' in page.text and "Svinegylle" in page.text
    r = post(web, "/goedning/typer", type="husdyrgoedning", navn="Søgylle", enhed="t", n="5",
             husdyr_art="svinegylle")  # fmt: skip
    assert r.status_code == 303
    with Session(app_db) as db:
        item = db.scalar(select(Input).where(Input.navn == "Søgylle"))
        assert item.husdyr_art == "svinegylle" and item.udnyttelse_pct is None
    page = web.get("/viden/antagelser")
    assert "Husdyrgødning" in page.text and "Oversigt 5.6" in page.text
    assert "Svinegylle" in page.text


def test_the_assumptions_page_shows_the_measured_manure(client, user, app_db):
    with Session(app_db) as db:
        field_with_plan(db)
        db.commit()
    login(client, user)
    text = client.get("/viden/antagelser").text
    assert "Husdyrgødning i planen 2027: 100 kg N/ha" in text
    assert "over 80 kg N/ha" in text
