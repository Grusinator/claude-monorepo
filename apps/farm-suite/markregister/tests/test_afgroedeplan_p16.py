"""P16 (PO 2026-12-14): Afgrødeplan made simpler and clearer.

- The buttons are on top, once; can a markgrænse be irrigated is set on Markgrænser.
- The water is not typed: an irrigation norm per crop, soil and place from DMI's past seasons.
- What irrigating costs: electricity (the irrigator's kW and m3 an hour) and its hours.
- Catch crops, mixtures first, in a drop-down.
- The nitrogen account (given, caught by the catch crop, leached, to the coast, and both quotas)
  per area and in the key figures, with the formula.
"""

from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from sqlalchemy.orm import Session

from markregister import antagelser as A
from markregister import blandinger, markgraenser, markplan, saasaed, vanding, vandingsbehov
from markregister.adapters import dmi
from markregister.models import Mark, Maskine, VejrDoegn
from tests.helpers import area_of, csrf_from, login
from tests.test_udbyttemodel import setup

TODAY = date(2026, 12, 14)
PAST = range(2017, 2027)  # the ten seasons before 2027 that have ended


def weather(db, cell, years=PAST, et=3.0, rain=0.0):
    """Every day of the irrigation season of `years` in the cell: the same evaporation and rain."""
    key = vanding.store_key(cell)
    for y in years:
        start, stop = vanding.window(y)
        d = start
        while d <= stop:
            for parameter, value in ((vanding.ET, et), (vanding.RAIN, rain)):
                db.add(VejrDoegn(station_id=key, dato=d, parameter=parameter, vaerdi=D(str(value))))
            d += timedelta(days=1)
    db.flush()


def cell_of(db, v):
    return vanding.cells(db, 2027)[v.mark_id]


def test_one_season_irrigated_each_time_the_threshold_is_reached():
    start, stop = vanding.window(2020)  # 183 days
    days = [start + timedelta(days=i) for i in range((stop - start).days + 1)]
    et = dict.fromkeys(days, 4.0)  # x Kc 0.8 ("andet") = 3.2 mm a day, 585.6 mm in the season
    mm, times = vandingsbehov.simulate(et, {}, "andet", 60, 30, 30, start, stop)
    assert (mm, times) == (570.0, 19)  # 30 mm each time 3.2 x day passes 30 x n
    mm, times = vandingsbehov.simulate(et, dict.fromkeys(days, 1.6), "andet", 60, 30, 30,
                                       start, stop)  # fmt: skip
    assert (mm, times) == (270.0, 9)  # rain takes half


def test_the_norm_is_the_mean_of_past_seasons_by_crop_and_soil(db):
    v = setup(db)
    cell = cell_of(db, v)
    a = A.of(db)
    none = vandingsbehov.norm(db, cell, "vaarsaed", 60, 2027, a, today=TODAY)
    assert none.antaget and none.mm == 100 and "antaget" in none.kilde  # IRRIGATION_MM
    assert vandingsbehov.missing_history(db, 2027, TODAY) == list(PAST)
    weather(db, cell)
    assert vandingsbehov.missing_history(db, 2027, TODAY) == []
    barley = vandingsbehov.norm(db, cell, "vaarsaed", 60, 2027, a, today=TODAY)
    grass = vandingsbehov.norm(db, cell, "graes", 50, 2027, a, today=TODAY)
    clay = vandingsbehov.norm(db, cell, "graes", 90, 2027, a, today=TODAY)
    assert barley.aar == 10 and barley.kilde == "DMI 2017–2026, gennemsnit af 10 sæsoner"
    assert not barley.antaget and barley.spaend == (barley.mm, barley.mm)  # the same every year
    assert grass.mm > barley.mm  # grass takes water all season, barley from June to July
    assert grass.gange > clay.gange  # more water in the root zone: fewer, the same doses
    assert barley.mm == pytest.approx(barley.gange * 30, abs=0.1)


def test_dmis_past_seasons_are_fetched_once(db, monkeypatch):
    setup(db)
    calls = []

    def fake(cell, parameter, start, end, http=None):
        calls.append((cell, parameter, start.year))
        days = (end - start).days + 1
        return {start + timedelta(days=i): 2.0 for i in range(days)}

    monkeypatch.setattr(dmi, "grid_daily_values", fake)
    stored = vandingsbehov.fetch_history(db, 2027, today=TODAY)
    assert stored == 10 * 2 * 183 and len(calls) == 20
    assert vandingsbehov.fetch_history(db, 2027, today=TODAY) == 0 and len(calls) == 20


def test_irrigation_costs_electricity_and_the_irrigators_hours():
    a = A.DEFAULT
    c = vandingsbehov.cost(100, D(4), 3.3, None, a)  # no irrigator: the assumptions
    assert c.kwh == 1720 and c.el_kr == 2580  # 100 mm x 10 m3 x 4 ha x 0.43 kWh x 1.5 kr
    assert c.arbejde_kr == 3200 and c.kr == 5780  # 100 mm x 4 ha x 8 kr
    assert "antaget" in c.forklaring[0] and "ingen timepris" in c.forklaring[1]
    pump = Maskine(navn="Bauer", kategori="vandingsmaskine", effekt_kw=D(30), vand_m3_t=D(60),
                   pris_kr_time=D(200), kapacitet_ha_t=D(2))  # fmt: skip
    c = vandingsbehov.cost(100, D(4), 3, pump, a)
    assert c.kwh == 2000 and c.el_kr == 3000  # 30 kW / 60 m3 an hour = 0.5 kWh/m3
    assert c.timer == 6 and c.arbejde_kr == 1200  # 3 irrigations x 4 ha / 2 ha an hour x 200 kr
    assert c.kr == 4200 and "Bauer: 30 kW / 60 m³/t" in c.forklaring[0]
    bought = Maskine(navn="Station", kategori="vandingsmaskine", maskinstation_kr_ha=D(150))
    assert vandingsbehov.cost(100, D(4), 3, bought, a).arbejde_kr == 3 * 4 * 150


def test_the_plan_uses_the_norm_and_sums_irrigation(db):
    v = setup(db)  # 4 ha spring barley on coarse sand
    v.mark.kan_vandes = True
    weather(db, cell_of(db, v))
    area = area_of(db, v)
    dry = markplan.evaluate(db, 2027, {area: markplan.Choice(1)}, "x")
    (f,) = dry.marker
    assert f.vanding_norm.aar == 10 and f.vanding_kr == 0 and dry.vandet_ha == 0  # shown, unused
    wet = markplan.evaluate(db, 2027, {area: markplan.Choice(1, True)}, "x")
    (g,) = wet.marker
    norm = g.vanding_norm
    assert g.vanding_mm == norm.mm and g.vanding_gange == norm.gange
    expected = vandingsbehov.cost(norm.mm, D(4), norm.gange, None, A.of(db))
    assert g.vanding_kr == expected.kr and g.omkostning_kr - f.omkostning_kr == pytest.approx(
        expected.kr + (g.n_kg_ha - f.n_kg_ha) * 4 * 12, abs=1)  # fmt: skip
    assert wet.vandet_ha == 4 and wet.vanding_m3 == round(D(str(norm.mm)) * 40)
    assert wet.vanding_kr == g.vanding_kr and wet.vanding_kwh == g.vanding_kwh


def test_the_nitrogen_account_per_area_and_in_all(db):
    v = setup(db)
    area = area_of(db, v)
    (bare,) = markplan.evaluate(db, 2027, {area: markplan.Choice(1)}, "x").marker
    result = markplan.evaluate(db, 2027, {area: markplan.Choice(1, False, True)}, "x",
                               efter={area: "Olieræddike"})  # fmt: skip
    (f,) = result.marker
    assert bare.efterafgroede_kg_ha == 0 and f.efterafgroede_kg_ha > 0
    assert f.udvaskning_kg_ha == pytest.approx(bare.udvaskning_kg_ha - f.efterafgroede_kg_ha)
    assert f.n_norm_kg_ha == f.n_kg_ha  # no kg N chosen: the norm is given
    assert result.n_tildelt_kg == round(f.n_kg_ha * 4) == result.n_kvote_kg
    assert result.efterafgroede_kg == round(D(str(f.efterafgroede_kg_ha)) * 4)
    assert result.udvasket_kg == round(D(str(f.udvaskning_kg_ha)) * 4)
    assert f.udledning_kg_ha == pytest.approx(f.udvaskning_kg_ha * (1 - f.retention_pct / 100),
                                              abs=0.1)  # fmt: skip


def test_can_be_irrigated_is_set_on_markgraenser(client, user, app_db):
    with Session(app_db) as db:
        v = setup(db)
        mark_id, area = v.mark_id, area_of(db, v)
        db.commit()
    login(client, user)
    token = {"X-CSRF-Token": csrf_from(client.get("/plan/bord?saeson=2027"))}
    r = client.put(f"/api/marker/{mark_id}/vanding", json={"saeson": 2027, "kan_vandes": True},
                   headers=token)  # fmt: skip
    assert r.status_code == 200 and r.json() == {"kan_vandes": True}
    (feature,) = client.get("/api/markgraenser?saeson=2027").json()["features"]
    assert feature["properties"]["kan_vandes"] is True
    with Session(app_db) as db:
        from markregister.models import Dyrkningsomraade

        db.get(Dyrkningsomraade, area).vandes = True
        db.commit()
    r = client.put(f"/api/marker/{mark_id}/vanding", json={"saeson": 2027, "kan_vandes": False},
                   headers=token)  # fmt: skip
    assert r.status_code == 409 and "vandes i planen" in r.json()["detail"]
    with Session(app_db) as db:
        assert db.get(Mark, mark_id).kan_vandes is True
        with pytest.raises(markgraenser.IrrigationError, match="findes ikke"):
            markgraenser.set_irrigable(db, 999999, True, 2027)
    page = client.get("/bedrift/markgraenser?saeson=2027")
    assert page.status_code == 200


def test_the_page_buttons_on_top_catch_crops_and_nitrogen(client, user, app_db, monkeypatch):
    with Session(app_db) as db:
        v = setup(db)
        v.mark.kan_vandes = True
        area = area_of(db, v)
        mustard = saasaed.create(db, saasaed.parse_form(db, "Gul sennep", "180", "", "6", "100",
                                                        efterafgroede=True))  # fmt: skip
        oats = saasaed.create(db, saasaed.parse_form(db, "Havre", "3", "", "40", "100",
                                                     efterafgroede=True))  # fmt: skip
        blandinger.create(db, blandinger.parse_form(db, "Sennep/havre", "efterafgroede", "300",
                          "", [(str(mustard.id), "60"), (str(oats.id), "40")]))  # fmt: skip
        db.commit()
    login(client, user)
    page = client.get("/plan/bord?saeson=2027").text
    # the buttons once, on top of the table; nothing about irrigation to type
    assert page.count('value="gem"') == 1 and page.count('value="foreslaa"') == 1
    table = page.index('role="region" aria-label="Dyrkningsområder"')
    assert page.index('value="gem"') < page.index('value="foreslaa"') < table
    assert 'name="kan_' not in page and 'name="mm_' not in page
    assert f'name="vandes_{area}"' in page and "100 mm*" in page  # the assumed norm for now
    # the catch crop is a drop-down with the mixtures first
    catch = page[page.index(f'<select name="efter_{area}"') :]
    catch = catch[: catch.index("</select>")]
    assert catch.index('<optgroup label="Blandinger">') < catch.index("Sennep/havre")
    assert catch.index("Sennep/havre") < catch.index('<optgroup label="Egen frø">')
    # the nitrogen account: key figures, the formula, per area
    texts = (
        "Kvælstof tildelt i gødning", "Kvælstof udvasket fra rodzonen", "N-udledning til kysten",
        "Σ N-norm × ha", "Σ udvasket × (1 − retention)", "N tildelt, kg/ha", "N udvasket, kg/ha",
        "<strong>Udvasket:</strong>", "<strong>Til kysten:</strong>", "kan vandes",
    )  # fmt: skip
    for text in texts:
        assert text in page, text
    # DMI's past seasons are fetched from the page; the norm is then DMI's
    assert 'value="hent_vejr"' in page

    def fake(cell, parameter, start, end, http=None):
        days = (end - start).days + 1
        value = 3.0 if parameter == vanding.ET else 0.0
        return {start + timedelta(days=i): value for i in range(days)}

    monkeypatch.setattr(dmi, "grid_daily_values", fake)
    form = {"csrf_token": csrf_from(client.get("/plan/bord?saeson=2027")), "saeson": "2027",
            f"kode_{area}": "1", f"vandes_{area}": "1", f"efter_{area}": "Sennep/havre",
            "handling": "hent_vejr"}  # fmt: skip
    r = client.post("/plan/bord", data=form)
    assert r.status_code == 200 and "dagsværdier fra DMI" in r.text
    assert 'value="hent_vejr"' not in r.text and "100 mm*" not in r.text
    assert "gennemsnit af" in r.text and "<strong>Vanding:</strong>" in r.text
    assert "fanger" in r.text  # the catch crop's kg N/ha in its cell
    with Session(app_db) as db:  # the board itself is not saved by fetching
        assert markplan.plan_choices(db, 2027)[area] == (1, False, False)


def test_the_irrigator_has_power_and_water(client, user, app_db):
    login(client, user)
    page = client.get("/maskiner?ny=1")
    assert 'name="effekt"' in page.text and 'name="vand"' in page.text
    data = {"csrf_token": csrf_from(page), "navn": "Bauer Rainstar", "kategori": "vandingsmaskine",
            "effekt": "30", "vand": "60", "pris": "200"}  # fmt: skip
    r = client.post("/maskiner", data=data, follow_redirects=False)
    assert r.status_code == 303
    with Session(app_db) as db:
        m = vandingsbehov.irrigator(db)
        assert (m.effekt_kw, m.vand_m3_t, m.pris_kr_time) == (30, 60, 200)
    bad = client.post("/maskiner", data=data | {"navn": "Anden", "vand": "0"})
    assert bad.status_code == 422 and "Vand (m³/time)" in bad.text
