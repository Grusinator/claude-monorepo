"""P13 (PO 2026-12-13): mixtures of the farm's own seed, for intercropping and catch crops.

The parts are given as a share of the seeds and a number of seeds per m²; the app works out kg
per ha of each part (TKV and germination), the weight shares, the price per ha from the stock's
purchases, and suggests the crop code of an intercrop. A mixture is a seed (type "froe") with
parts, so it can be sown, kept in stock and planned like any other seed."""

from datetime import date
from decimal import Decimal as D

import pytest
from sqlalchemy import select

from markregister import afgroeder, blandinger, goedning, saasaed
from markregister.models import BlandingDel, Input
from tests.helpers import csrf_from, login

BARLEY, OATS, BEANS, LUPIN, RAPE, MUSTARD = 1, 3, 31, 32, 21, 180


def seed(db, kode, navn, tkv="48", spire="100", efter=False):
    return saasaed.create(
        db, saasaed.parse_form(db, navn, str(kode), "", tkv, spire, efterafgroede=efter)
    )


@pytest.fixture
def parts(db):
    afgroeder.import_file(db, None)
    barley = seed(db, BARLEY, "Vårbyg Laureate", tkv="50", spire="100")
    beans = seed(db, BEANS, "Hestebønner Fuego", tkv="500", spire="80")
    mustard = seed(db, MUSTARD, "Gul sennep", tkv="6", efter=True)
    oats = seed(db, OATS, "Havre Dominik", tkv="40", efter=True)
    goedning.register(db, barley.id, date(2026, 12, 1), "koeb", D(1000), None, None, D(4000))
    goedning.register(db, beans.id, date(2026, 12, 1), "koeb", D(500), None, None, D(3000))
    return {"byg": barley, "boenner": beans, "sennep": mustard, "havre": oats}


def form(db, parts, navn="Byg/bønner", type_="samdyrkning", m2="300", kode="", dele=None):
    dele = dele or [(str(parts["byg"].id), "80"), (str(parts["boenner"].id), "20")]
    return blandinger.parse_form(db, navn, type_, m2, kode, dele)


def catch_form(db, parts):
    dele = [(str(parts["sennep"].id), "60"), (str(parts["havre"].id), "40")]
    return form(db, parts, navn="Sennep/havre", type_="efterafgroede", dele=dele)


def test_kg_per_ha_weight_and_price_of_each_part(db, parts):
    mix = blandinger.work_out(db, form(db, parts))
    byg, boenner = mix.dele
    # 300 seeds/m² × 80 % × 50 g / 100 = 120 kg/ha; beans 300 × 20 % × 500 g / 100 / 80 % = 375
    assert byg.kg_ha == D(120) and boenner.kg_ha == D("375")
    assert mix.kg_ha == D(495)
    assert byg.vaegt_pct == D("24.2") and boenner.vaegt_pct == D("75.8")
    assert byg.kr_ha == D(480) and boenner.kr_ha == D(2250) and mix.kr_ha == D(2730)
    assert not mix.mangler


def test_the_intercrop_code_follows_the_weight_of_legumes(db, parts):
    assert blandinger.work_out(db, form(db, parts)).forslag_kode == 18  # 76 % beans by weight
    few = form(db, parts, dele=[(str(parts["byg"].id), "97"), (str(parts["boenner"].id), "3")])
    assert blandinger.work_out(db, few).forslag_kode == 7  # under 50 % legumes
    lupin = seed(db, LUPIN, "Lupin", tkv="150")
    legumes = form(db, parts, dele=[(str(parts["boenner"].id), "50"), (str(lupin.id), "50")])
    assert blandinger.work_out(db, legumes).forslag_kode == 54
    cereals = form(db, parts, dele=[(str(parts["byg"].id), "50"), (str(parts["havre"].id), "50")])
    assert blandinger.work_out(db, cereals).forslag_kode == 4
    rape = seed(db, RAPE, "Vårraps", tkv="4")
    oil = form(db, parts, dele=[(str(rape.id), "50"), (str(parts["sennep"].id), "50")])
    assert blandinger.work_out(db, oil).forslag_kode == 182
    catch = form(db, parts, type_="efterafgroede", dele=[(str(parts["sennep"].id), "60"),
                 (str(parts["havre"].id), "40")])  # fmt: skip
    assert blandinger.work_out(db, catch).forslag_kode is None  # catch crops have no code


def test_a_part_without_tkv_is_told_and_no_weight_is_given(db, parts):
    bare = saasaed.create(db, saasaed.parse_form(db, "Vikke", str(BEANS), "", "", ""))
    mix = blandinger.work_out(db, form(db, parts, dele=[(str(parts["byg"].id), "50"),
                                                         (str(bare.id), "50")]))  # fmt: skip
    assert mix.kg_ha is None and mix.dele[1].kg_ha is None and mix.dele[0].vaegt_pct is None
    assert mix.mangler == ["Vikke mangler tusindkornsvægt."]


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"navn": " "}, "Giv blandingen et navn."),
        ({"type_": "x"}, "Vælg om det er en efterafgrøde eller samdyrkning."),
        ({"m2": "0"}, "Frø pr. m² skal være mellem 1 og 5000."),
        ({"m2": "mange"}, "Frø pr. m² skal være et tal."),
        ({"dele": "en"}, "En blanding skal have mindst to komponenter."),
        ({"dele": "sum"}, "Andelene skal give 100 % (nu 90 %)."),
        ({"dele": "dobbelt"}, "Vårbyg Laureate er med to gange."),
        ({"dele": "ukendt"}, "Vælg såsæd fra lageret som komponent."),
        ({"dele": "andel"}, "Andelen skal være et tal mellem 0 og 100."),
    ],
)
def test_a_wrong_mixture_is_refused(db, parts, change, error):
    b, o = str(parts["byg"].id), str(parts["boenner"].id)
    dele = {
        "en": [(b, "100")],
        "sum": [(b, "70"), (o, "20")],
        "dobbelt": [(b, "50"), (b, "50")],
        "ukendt": [(b, "50"), ("999999", "50")],
        "andel": [(b, "x"), (o, "50")],
    }
    if "dele" in change:
        change = {"dele": dele[change["dele"]]}
    with pytest.raises(blandinger.BlendError, match=error.replace("(", r"\(").replace(")", r"\)")):
        form(db, parts, **change)


def test_a_mixture_is_a_seed_with_parts(db, parts):
    item = blandinger.create(db, form(db, parts))
    assert item.type == "froe" and item.enhed == "kg" and item.afgroede_kode == 18
    assert item.froe_pr_m2 == D(300) and not item.er_efterafgroede
    # its TKV gives the kg per ha of the whole mixture from seeds per m²: 300 × 165 / 100 = 495
    assert item.tkv_g == D("165.0")
    rows = db.scalars(select(BlandingDel).where(BlandingDel.blanding_id == item.id)).all()
    assert {(r.del_id, r.andel_pct) for r in rows} == {
        (parts["byg"].id, D(80)), (parts["boenner"].id, D(20))
    }  # fmt: skip
    chosen = blandinger.create(db, form(db, parts, navn="Byg/bønner 2", kode=str(BARLEY)))
    assert chosen.afgroede_kode == BARLEY  # the code can be changed
    with pytest.raises(blandinger.BlendError, match="findes allerede"):
        blandinger.create(db, form(db, parts))
    catch = blandinger.create(db, catch_form(db, parts))
    assert catch.er_efterafgroede and catch.afgroede_kode is None


def test_a_mixture_is_changed_and_removed(db, parts):
    item = blandinger.create(db, form(db, parts))
    half = [(str(parts["byg"].id), "50"), (str(parts["boenner"].id), "50")]
    blandinger.update(db, item.id, form(db, parts, m2="200", dele=half))
    assert item.froe_pr_m2 == D(200)
    assert {r.andel_pct for r in db.scalars(select(BlandingDel))} == {D(50)}
    blandinger.remove(db, item.id)
    assert item.arkiveret and item not in [b for b, _ in blandinger.all_(db)]
    with pytest.raises(blandinger.BlendError, match="findes ikke"):
        blandinger.update(db, 999999, form(db, parts))


def test_mixtures_in_the_crop_lists(db, parts):
    blandinger.create(db, form(db, parts))
    blandinger.create(db, catch_form(db, parts))
    own, catch = saasaed.for_crop_picker(db)
    assert [i.navn for i in own] == ["Hestebønner Fuego", "Vårbyg Laureate"]  # not the mixtures
    assert catch[0] == "Sennep/havre" and "Gul sennep" in catch
    assert [b.navn for b in blandinger.intercrops(db)] == ["Byg/bønner"]


def test_the_page_under_ressourcer(client, user, app_db):
    from sqlalchemy.orm import Session

    with Session(app_db) as db:
        afgroeder.import_file(db, None)
        b, o = seed(db, BARLEY, "Vårbyg", tkv="50"), seed(db, BEANS, "Hestebønner", tkv="500")
        ids = b.id, o.id
        db.commit()
    login(client, user)
    page = client.get("/blandinger")
    assert page.status_code == 200 and 'href="/blandinger" aria-current="page"' in page.text
    data = {"csrf_token": csrf_from(page), "navn": "Byg/bønner", "type": "samdyrkning",
            "froe_pr_m2": "300", "afgroede_kode": "", "del_id": [str(ids[0]), str(ids[1]), ""],
            "andel": ["80", "20", ""]}  # fmt: skip
    r = client.post("/blandinger", data=data, follow_redirects=False)
    assert r.status_code == 303 and "besked=" in r.headers["location"]
    page = client.get("/blandinger").text
    assert "Byg/bønner" in page and "120 kg/ha" in page and "Korn og bælgsæd over 50%" in page
    bad = client.post("/blandinger", data=data | {"andel": ["70", "20", ""], "navn": "Ny"})
    assert bad.status_code == 422 and "Andelene skal give 100 %" in bad.text
    assert 'value="Ny"' in bad.text  # what was typed stays
    with Session(app_db) as db:
        mix = db.scalar(select(Input).where(Input.navn == "Byg/bønner"))
        mid = mix.id
    token = csrf_from(client.get("/blandinger"))
    r = client.post(f"/blandinger/{mid}/fjern", data={"csrf_token": token}, follow_redirects=False)
    assert r.status_code == 303 and "Byg/bønner" not in client.get("/blandinger").text


def test_mixtures_on_afgroedeplan(client, user, app_db):
    from sqlalchemy.orm import Session

    from tests.test_udbyttemodel import setup

    with Session(app_db) as db:
        setup(db)
        b, o = seed(db, BARLEY, "Vårbyg", tkv="50"), seed(db, BEANS, "Hestebønner", tkv="500")
        s, h = (
            seed(db, MUSTARD, "Gul sennep", tkv="6", efter=True),
            seed(db, OATS, "Havre", efter=True),
        )
        blandinger.create(db, blandinger.parse_form(db, "Byg/bønner", "samdyrkning", "300", "",
                          [(str(b.id), "80"), (str(o.id), "20")]))  # fmt: skip
        blandinger.create(db, blandinger.parse_form(db, "Sennep/havre", "efterafgroede", "300",
                          "", [(str(s.id), "60"), (str(h.id), "40")]))  # fmt: skip
        db.commit()
    login(client, user)
    page = client.get("/plan/bord?saeson=2027").text
    assert '<optgroup label="Blandinger">' in page
    assert 'data-kode="18" data-sort="Byg/bønner"' in page  # fills crop and variety
    # P16 (PO 2026-12-14): the catch crop is a drop-down, the mixtures first
    catch = page[page.index('<select name="efter_') :]
    catch = catch[: catch.index("</select>")]
    assert '<optgroup label="Blandinger"><option value="Sennep/havre">' in catch
    assert catch.index("Sennep/havre") < catch.index("Gul sennep")
