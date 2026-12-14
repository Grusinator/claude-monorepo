"""P14 (PO 2026-12-13): the catch crop's effect on leaching, and catch crops in the optimiser.

The effect is in kg N/ha off the root-zone leaching (Aarhus University, "Virkemidler til reduktion
af kvælstofbelastningen af vandmiljøet", DCA rapport 174, 2020: catch crops without legumes on
farms under 80 kg N/ha in manure take 32 kg N/ha on sand and 12 on clay). It is cut when the
harvest may end after the catch crop's last sowing day (the uptake falls to about 17–23 from
37–51 kg N/ha when the harvest is after 10 August instead of before: × 0.45), and halved when next
year's winter crop is sown before it may be destroyed (an intercrop has about half the effect).
"""

from datetime import date
from decimal import Decimal as D

import pytest
from sqlalchemy.orm import Session

from markregister import (
    efterafgroeder,
    markplan,
    optimering,
    plan,
    priser,
    saasaed,
    striber,
    udvaskning,
)
from markregister.models import MarkFakta
from tests.helpers import area_of, csrf_from, login
from tests.test_udbyttemodel import setup

BARLEY, WINTER_BARLEY, WHEAT, BEANS, MUSTARD = 1, 10, 11, 31, 180
RAPE = [{"aar": 2026, "kode": 22, "afgroede": "Vinterraps", "pct": 100}]


def test_the_effect_is_kg_n_by_soil():
    full = udvaskning.leaching("uvandet_grovsand", "Vårbyg", "korn", True, 118, 118)
    assert full.rodzone_kg_ha == 48.0  # 80 - 32
    assert "Efterafgrøde: −32 kg N/ha (sand)." in full.forklaring
    late = udvaskning.leaching("uvandet_grovsand", "Vårbyg", "korn", True, 118, 118,
                               catch_factor=0.45)  # fmt: skip
    assert late.rodzone_kg_ha == 65.6  # 80 - 32 × 0.45
    clay = udvaskning.leaching("ler", "Vinterhvede", "korn", True, 200, 180, retention_pct=80)
    assert clay.rodzone_kg_ha == 28.0  # 40 × 0.85 - 12 + 0.3 × 20
    none = udvaskning.leaching("ler", "Vinterhvede", "korn", True, 180, 180, catch_factor=0)
    assert none.rodzone_kg_ha == 34.0


def test_the_timing_of_harvest_and_next_crop(db):
    setup(db)
    assert efterafgroeder.timing(db, WINTER_BARLEY, "Olieræddike")[0] == 1.0  # harvested by 10/8
    assert efterafgroeder.timing(db, BARLEY, "Olieræddike")[0] == 0.45  # harvest until 25/8
    assert efterafgroeder.timing(db, BEANS, "Olieræddike")[0] == 0.0  # from 25/8: too late
    assert efterafgroeder.timing(db, BARLEY, "Græs (udlæg)")[0] == 1.0  # sown in the crop
    assert efterafgroeder.timing(db, BARLEY, "Noget ukendt")[0] == 1.0  # nothing known against it
    factor, why = efterafgroeder.timing(db, WINTER_BARLEY, "Olieræddike", [WHEAT])
    assert factor == 0.5 and "mellemafgrøde" in why


def test_the_plan_uses_the_catch_crops_name(db):
    v = setup(db, RAPE)  # spring barley on coarse sand, 4 ha, 40 % reaches the coast
    area = area_of(db, v)
    plan.set_crop(db, 2027, [area], striber.CropInput(BARLEY, None, "Olieræddike"))
    choices = markplan.plan_choices(db, 2027)
    (fp,) = markplan.evaluate(db, 2027, choices, "Planen").marker
    assert fp.efterafgroede and fp.udvaskning_kg_ha == 65.6  # late: × 0.45
    (fp,) = markplan.evaluate(db, 2027, choices, "Kladde", efter={area: "Græs (udlæg)"}).marker
    assert fp.udvaskning_kg_ha == 48.0


def test_own_catch_crop_seed_is_priced(db):
    v = setup(db, RAPE)
    area = area_of(db, v)
    a = saasaed.create(db, saasaed.parse_form(db, "Gul sennep", str(MUSTARD), "", "6", "",
                                              efterafgroede=True))  # fmt: skip
    b = saasaed.create(db, saasaed.parse_form(db, "Havre", "3", "", "40", "", efterafgroede=True))
    from markregister import blandinger, goedning

    goedning.register(db, a.id, date(2026, 3, 1), "koeb", D(100), None, None, D(2000))
    goedning.register(db, b.id, date(2026, 3, 1), "koeb", D(100), None, None, D(400))
    mix = blandinger.create(db, blandinger.parse_form(db, "Sennep/havre", "efterafgroede", "300",
                            "", [(str(a.id), "50"), (str(b.id), "50")]))  # fmt: skip
    # 300 seeds/m² × TKV 23 g / 100 = 69 kg/ha at the weighted price, + 300 kr/ha sowing,
    # instead of the standard 600 kr/ha
    per_ha = D(69) * goedning.unit_price(db, mix.id) + 300
    plan.set_crop(db, 2027, [area], striber.CropInput(BARLEY, None, "Sennep/havre"))
    with_mix = markplan.evaluate(db, 2027, markplan.plan_choices(db, 2027), "P").marker[0]
    plan.set_crop(db, 2027, [area], striber.CropInput(BARLEY, None, "Olieræddike"))
    standard = markplan.evaluate(db, 2027, markplan.plan_choices(db, 2027), "P").marker[0]
    assert abs(with_mix.omkostning_kr - standard.omkostning_kr - (per_ha - 600) * 4) <= 1


@pytest.fixture
def field(db, no_assumed_figures):
    v = setup(db, RAPE)
    priser.add_price(db, 1, date.today(), D(1500), "kontrakt", None, None, None, None)
    return v


def test_the_optimiser_picks_the_catch_crop(db, field):
    s = optimering.suggest(db, 2027, D(100))
    pick = s.valg[area_of(db, field)]
    assert pick.efterafgroede and pick.efter_navn.endswith("(udlæg)")  # full effect in barley


def test_the_optimiser_uses_the_farms_own_catch_crops(db, field):
    saasaed.create(db, saasaed.parse_form(db, "Gul sennep", str(MUSTARD), "", "6", "",
                                          efterafgroede=True))  # fmt: skip
    # late in barley (× 0.45): (80 - 14.4) × 40 % × 4 ha = 105 kg to the coast
    s = optimering.suggest(db, 2027, D(110))
    assert s.valg[area_of(db, field)].efter_navn == "Gul sennep"


def test_a_catch_crop_that_cannot_be_reached_is_not_suggested(db, no_assumed_figures):
    v = setup(db, RAPE)
    area = area_of(db, v)
    plan.set_crop(db, 2027, [area], striber.CropInput(BEANS, None))
    priser.add_price(db, BEANS, date.today(), D(3000), "kontrakt", None, None, None, None)
    saasaed.create(db, saasaed.parse_form(db, "Olieræddike", "655", "", "10", "",
                                          efterafgroede=True))  # fmt: skip
    opts, _, _ = optimering.options(db, 2027)
    assert not [o for o in opts[area] if o.kode == BEANS and o.efterafgroede]


def test_the_suggestion_brings_the_name_to_the_board(client, user, app_db):
    with Session(app_db) as db:
        v = setup(db, RAPE)
        area = area_of(db, v)
        priser.add_price(db, 1, date.today(), D(1500), "kontrakt", None, None, None, None)
        db.get(MarkFakta, v.id).kvote_kg = D(
            90
        )  # barley alone gives 128 kg: a catch crop is needed
        db.commit()
    login(client, user)
    page = client.get("/plan/bord?saeson=2027")
    data = {"csrf_token": csrf_from(page), "saeson": "2027", f"kode_{area}": str(BARLEY),
            f"n_{area}": "118", f"n0_{area}": "118", "handling": "foreslaa"}  # fmt: skip
    r = client.post("/plan/bord", data=data)
    assert r.status_code == 200
    tag = r.text.split('name="handling" value="tag:')[1].split('"')[0]
    r = client.post("/plan/bord", data=data | {"handling": f"tag:{tag}"})
    assert f'name="efter_{area}"' in r.text
    # P16: the catch crop is a drop-down; the suggested name is the chosen option
    field_html = r.text.split(f'name="efter_{area}"')[1].split("</select>")[0]
    chosen = field_html.split(" selected>")[1].split("<")[0]
    assert "(udlæg)" in chosen
