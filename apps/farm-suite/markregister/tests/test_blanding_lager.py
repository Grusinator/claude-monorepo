"""P14 (PO 2026-12-13): a mixture is a proxy on the stock. Nothing is mixed before it is used, so
the mixture has no stock of its own: using it draws its parts by weight, its price is the weighted
price of its parts, and the stock tells how much can be mixed from what is held."""

from datetime import date
from decimal import Decimal as D

import pytest

from markregister import behov, blandinger, goedning, saasaed
from tests.test_saaning_saasaed import S, area, setup, sow

BARLEY, BEANS = 1, 31


@pytest.fixture
def mix(db):
    setup(db)  # one field of 4.8 ha in 2026
    barley = saasaed.create(db, saasaed.parse_form(db, "Vårbyg", str(BARLEY), "", "50", "100"))
    beans = saasaed.create(db, saasaed.parse_form(db, "Hestebønner", str(BEANS), "", "500", "80"))
    goedning.register(db, barley.id, date(2026, 3, 1), "koeb", D(1000), None, None, D(4000))
    goedning.register(db, beans.id, date(2026, 3, 1), "koeb", D(500), None, None, D(3000))
    form = blandinger.parse_form(db, "Byg/bønner", "samdyrkning", "300", "",
                                 [(str(barley.id), "80"), (str(beans.id), "20")])  # fmt: skip
    item = blandinger.create(db, form)  # by weight: barley 24.2 %, beans 75.8 %
    db.flush()
    return item, barley, beans


def rows(db):
    return {r.input.navn: r for r in goedning.stock(db, S, ("froe",))}


def test_the_mixture_has_no_stock_of_its_own(db, mix):
    item, barley, beans = mix
    assert "Byg/bønner" not in rows(db)
    with pytest.raises(goedning.FertiliserError, match="Byg/bønner har intet lager"):
        goedning.register(db, item.id, date(2026, 3, 2), "koeb", D(100), None, None, D(500))
    with pytest.raises(goedning.FertiliserError, match="har intet lager"):
        goedning.register(db, item.id, date(2026, 3, 2), "optaelling", D(100), None, None)


def test_what_can_be_mixed_from_the_stock(db, mix):
    item, *_ = mix
    # beans limit it: 500 kg / 0.758 = 659 kg of mixture (barley alone would allow 4.132 kg)
    assert goedning.on_stock(db, item.id) == D(659)


def test_the_price_is_the_weighted_price_of_the_parts(db, mix):
    item, *_ = mix
    assert goedning.unit_price(db, item.id) == D("5.52")  # 0.242 × 4 + 0.758 × 6


def test_using_the_mixture_draws_its_parts(db, mix):
    item, barley, beans = mix
    sow(db, item)  # 150 kg/ha on 4.8 ha = 720 kg of mixture
    r = rows(db)
    # exact weight shares 120/495 and 375/495 (stored as 24.242 % and 75.758 %)
    assert r["Vårbyg"].planlagt == D("174.542") and r["Hestebønner"].planlagt == D("545.458")
    assert r["Hestebønner"].rest == D("-45.458")  # beans must be bought
    need = {n.navn: n for g in behov.per_input(db, S) for n in g.rows}
    assert "Byg/bønner" not in need
    assert need["Hestebønner"].maengde == D("545.458")
    assert need["Hestebønner"].mangler == D("45.458")
    assert area(db) is not None


def test_a_part_without_tkv_is_refused(db):
    setup(db)
    a = saasaed.create(db, saasaed.parse_form(db, "Vårbyg", str(BARLEY), "", "50", ""))
    b = saasaed.create(db, saasaed.parse_form(db, "Vikke", str(BEANS), "", "", ""))
    form = blandinger.parse_form(db, "Byg/vikke", "samdyrkning", "300", "",
                                 [(str(a.id), "50"), (str(b.id), "50")])  # fmt: skip
    with pytest.raises(blandinger.BlendError, match="Vikke mangler tusindkornsvægt"):
        blandinger.create(db, form)


def test_the_page_tells_what_can_be_mixed(client, user, app_db):
    from sqlalchemy.orm import Session

    from tests.helpers import login

    with Session(app_db) as db:
        setup(db)
        b = saasaed.create(db, saasaed.parse_form(db, "Vårbyg", str(BARLEY), "", "50", "100"))
        o = saasaed.create(db, saasaed.parse_form(db, "Hestebønner", str(BEANS), "", "500", "80"))
        goedning.register(db, b.id, date(2026, 3, 1), "koeb", D(1000), None, None, D(4000))
        goedning.register(db, o.id, date(2026, 3, 1), "koeb", D(500), None, None, D(3000))
        blandinger.create(db, blandinger.parse_form(db, "Byg/bønner", "samdyrkning", "300", "",
                          [(str(b.id), "80"), (str(o.id), "20")]))  # fmt: skip
        db.commit()
    login(client, user)
    page = client.get("/blandinger").text
    assert "Kan blandes af lageret: 659 kg" in page and "5,52 kr./kg" in page
    assert (
        "Byg/bønner" not in client.get("/lager").text.split('id="saasaed"')[1].split("</table>")[0]
    )
