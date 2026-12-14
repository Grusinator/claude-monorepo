"""Area subsidies (V8): rates per year, the rules per scheme, the page."""

from decimal import Decimal as D

from sqlalchemy.orm import Session

from markregister import markplan, tilskud
from markregister.tilskud import MET, NEAR, NO, UNKNOWN, Field
from tests.helpers import login
from tests.test_udbyttemodel import setup
from tests.test_vanding import field_2026

R = tilskud.RATES[2026]


def f(i, ha, kode, gruppe, kategori, omdrift=True, grundbetaling=True):
    return Field(
        i, str(i), D(ha), kode, f"afgrøde {kode}", gruppe, kategori, omdrift, grundbetaling
    )


def barley(i, ha):
    return f(i, ha, 1, "korn", "vårbyg")


def test_rates_are_versioned_per_year():
    assert tilskud.rates_for(2026).aar == 2026
    assert tilskud.rates_for(2027).aar == 2026  # newest earlier year
    assert tilskud.rates_for(2020).aar == 2026
    assert R.kr_ha["grundbetaling"] == D("1577.41") and R.kilde.startswith("https://www.sgav.dk")


def test_basic_payment_needs_2_ha_and_fields_of_030():
    s, paid = tilskud.basic_payment([barley(1, "1.5"), barley(2, "0.2")], R)
    assert s.status == NEAR and s.ha == D("1.5") and [p.mark_id for p in paid] == [1]
    assert "mindst 2,00 ha" in s.mangler[0] and "Mark 2: 0,20 ha" in s.mangler[1]
    s, _ = tilskud.basic_payment([barley(1, "4"), f(2, "1", 252, "graes", None, False, False)], R)
    assert s.status == MET and s.ha == 4 and s.kr == D(6310)  # 4 x 1577.41
    assert any("giver ikke grundbetaling" in n for n in s.noter)


def test_varied_crops_counts_categories_and_eligible_crops():
    fs = [barley(1, "25"), f(2, "5", 31, "baelgsaed", "hestebønne")]
    s = tilskud.varied_crops(fs, fs, R)
    assert s.status == NO and len(s.mangler) == 2  # 2 of 3 categories, barley 83 %
    fs = [
        barley(1, "20"),
        f(2, "5", 31, "baelgsaed", "hestebønne"),
        f(3, "5", 151, "kartofler", "kartoffel"),
    ]
    s = tilskud.varied_crops(fs, fs, R)
    assert s.status == MET and s.ha == 10 and s.kr == D(7714)
    fs = [barley(1, "10"), f(2, "5", 2, "korn", "vinterbyg")]  # under 20 ha: 2 categories
    s = tilskud.varied_crops(fs, fs, R)
    assert s.status == NEAR and "mindst 5 %" in s.mangler[0] and s.ha == D("0.75")


def test_fallow_extensification_and_organic():
    fs = [barley(1, "38"), f(2, "2", 310, "brak", "brak")]
    s = tilskud.extensification(fs, fs, False, R)
    assert s.status == MET and s.ha == 2  # 5 % of 40 ha, GLM 10 met
    fs = [barley(1, "39"), f(2, "1", 310, "brak", "brak")]
    s = tilskud.extensification(fs, fs, False, R)
    assert s.status == NEAR and "GLM 10" in s.mangler[0]
    s = tilskud.extensification([barley(1, "5")], [barley(1, "5")], False, R)
    assert s.status == NO and s.ha == 1
    fs = [barley(1, "38"), f(2, "2", 310, "brak", "brak")]
    assert tilskud.organic(fs, False, R).status == NO
    o = tilskud.organic(fs, True, R)
    assert o.status == MET and o.ha == 38  # not on the fallow


def test_overview_of_the_plan(db):
    setup(db)  # 4 ha spring barley in 2027
    result = markplan.evaluate(db, 2027, markplan.plan_choices(db, 2027), "Planen")
    o = tilskud.overview(db, 2027, result.marker)
    assert o.foraeldet and o.grundbetaling_ha == 4 and o.omdrift_ha == 4
    by = {s.key: s for s in o.ordninger}
    assert by["grundbetaling"].status == MET and o.kr_opfyldt == D(6310)
    assert by["varieret"].status == NO and by["oeko"].status == NO
    assert "stivelseskartofler" not in by
    starch = [f(1, "3", 151, "kartofler", "kartoffel")]
    assert tilskud.starch_potatoes(starch, R).status == UNKNOWN


def test_tilskud_page(client, user, app_db):
    with Session(app_db) as db:
        field_2026(db)  # 4 ha spring barley in 2026
        db.commit()
    login(client, user)
    page = client.get("/bedrift/tilskud?saeson=2026").text
    assert "Tilskud 2026" in page and "Grundbetaling" in page and "6.310 kr." in page
    assert "ikke offentliggjort" not in page and "sgav.dk" in page
    oeko = client.get("/bedrift/tilskud?saeson=2026&drift=oeko").text
    assert "Planen er konventionel" not in oeko and "Planen er konventionel" in page
    assert "/bedrift/tilskud" in client.get("/bedrift/markplan?saeson=2026").text
