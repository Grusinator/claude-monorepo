"""Sales and prices (V17): buyers, prices per crop, the price to plan with, prices on purchases."""

from datetime import date
from decimal import Decimal

import httpx
import pytest
from sqlalchemy.orm import Session

from markregister import afgroeder, goedning, inputs, priser
from tests.helpers import login


@pytest.fixture
def crops(db):
    afgroeder.import_file(db, None)
    return db


def test_the_price_to_plan_with(crops):
    db = crops
    mill = priser.add_buyer(db, "Møllen", None)
    with pytest.raises(priser.PriceError, match="findes allerede"):
        priser.add_buyer(db, " Møllen ", None)
    today = date(2026, 12, 5)
    priser.add_price(db, 1, date(2026, 9, 1), Decimal(1400), "frit", None, None, None, None)
    priser.add_price(
        db, 1, date(2026, 11, 1), Decimal(1500), "tilbud", mill.id, "maltbyg", None, None
    )
    priser.add_price(db, 1, date(2025, 1, 1), Decimal(900), "frit", None, None, None, None)  # old
    priser.add_price(db, 11, date(2026, 8, 1), Decimal(1600), "kontrakt", mill.id, None, None, None)
    priser.add_price(db, 11, date(2026, 10, 1), Decimal(1700), "frit", None, None, None, None)
    plan = priser.plan_prices(db, today)
    assert plan[1].kr_pr_t == 1450 and "2 pris" in plan[1].grundlag
    assert plan[11].kr_pr_t == 1600 and plan[11].grundlag.startswith("kontrakt")
    with pytest.raises(priser.PriceError, match="ton"):
        priser.add_price(db, 1, today, Decimal(0), "frit", None, None, None, None)
    with pytest.raises(priser.PriceError, match="afgrøde"):
        priser.add_price(db, 999999, today, Decimal(10), "frit", None, None, None, None)
    (newest, crop, buyer), *_ = priser.history(db)
    assert (crop, buyer) == ("Vårbyg", "Møllen")


def test_a_purchase_has_a_price(db):
    ns = inputs.create(db, inputs.parse_form("goedning", "NS 27-4", "kg", "", "27", "", ""))
    goedning.register(db, ns.id, date(2026, 3, 1), "koeb", Decimal(1000), None, None, Decimal(3000))
    goedning.register(db, ns.id, date(2026, 4, 1), "koeb", Decimal(1000), None, None, Decimal(4000))
    goedning.register(db, ns.id, date(2026, 4, 2), "koeb", Decimal(500), None, None)  # no price
    assert goedning.unit_price(db, ns.id) == Decimal("3.50")
    with pytest.raises(goedning.FertiliserError, match="pris"):
        goedning.register(
            db, ns.id, date(2026, 5, 1), "optaelling", Decimal(1), None, None, Decimal(1)
        )


def test_prices_page(client, user, app_db):
    with Session(app_db) as db:
        afgroeder.import_file(db, None)
        db.commit()
    login(client, user)
    page = client.get("/priser")
    assert page.status_code == 200 and "Ingen priser endnu" in page.text
    token = page.text.split('name="csrf_token" value="')[1].split('"')[0]
    r = client.post("/priser/aftager", data={"csrf_token": token, "navn": "Møllen"})
    assert r.status_code == 303
    r = client.post(
        "/priser",
        data={
            "csrf_token": token,
            "afgroede": "1",
            "dato": "2026-11-01",
            "kr_pr_t": "1.450",
            "form": "kontrakt",
            "aftager_id": "1",
        },
    )
    assert r.status_code == 303
    page = client.get("/priser").text
    assert "1.450" in page and "Møllen" in page and "kontrakt 01.11.2026" in page
    bad = client.post("/priser", data={"csrf_token": token, "afgroede": "1", "dato": "x"})
    assert bad.status_code == 422
    assert 'href="/priser"' in client.get("/lager").text


def dst_mock():
    info = {
        "variables": [
            {"id": "PRODUKT", "values": [
                {"id": "1046", "text": "Byg, konventionel"},
                {"id": "1082", "text": "Byg, økologisk"},
                {"id": "1012", "text": "Byg, konventionel og økologisk"},
                {"id": "1186", "text": "Slagtesvin, notering, konventionel"},
            ]},
            {"id": "ENHED", "values": [{"id": "320", "text": "Løbende priser"}]},
            {"id": "Tid", "values": [{"id": "2026M09", "text": "2026M09"}]},
        ]
    }  # fmt: skip
    months = [f"2025M{m:02d}" for m in range(1, 13)] + ["2026M01"]
    lines = ["PRODUKT;ENHED;TID;INDHOLD"]
    lines += [f"Byg, konventionel;Løbende priser;{m};{140 + i}" for i, m in enumerate(months)]
    lines += [
        "Byg, økologisk;Løbende priser;2026M01;210,5",
        "Byg, økologisk;Løbende priser;2026M02;..",
    ]
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/tableinfo"):
            return httpx.Response(200, json=info)
        seen["body"] = request.content.decode()
        return httpx.Response(200, content=("\ufeff" + "\n".join(lines)).encode("utf-8"))

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def test_public_prices_stand_in(crops):
    db = crops
    http, seen = dst_mock()
    assert priser.fetch_public(db, http) == 14
    assert (
        '"1046"' in seen["body"] and '"1012"' not in seen["body"] and '"1186"' not in seen["body"]
    )
    konv = priser.public_prices(db, "konv")["Byg"]
    assert konv[0] == 1465  # the newest 12 months: (141..152) / 12 x 10, rounded
    assert priser.public_prices(db, "oeko")["Byg"][0] == 2105
    own = priser.plan_prices(db)
    vb = priser.price_for(db, 1, own)  # spring barley: no own price
    assert vb.offentlig and vb.kr_pr_t == 1465 and "LPRIS11" in vb.grundlag
    priser.add_price(db, 1, date.today(), Decimal(1500), "kontrakt", None, None, None, None)
    assert not priser.price_for(db, 1, priser.plan_prices(db)).offentlig
    assert priser.price_for(db, 151, own) is None  # potatoes: not in the table
