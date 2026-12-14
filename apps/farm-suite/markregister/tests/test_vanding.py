"""Irrigation need (V24): the daily water balance per field, DMI's grid, registered irrigation."""

from datetime import date, timedelta
from decimal import Decimal as D

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import afgroeder, marker, markplan, plan, striber, vanding, vejr
from markregister.adapters import dmi
from markregister.models import Dyrkningsomraade, MarkFakta, Vanding, VejrDoegn
from tests.geofixtures import rect
from tests.helpers import area_of, login
from tests.test_udbyttemodel import setup

CELL = "10km_612_53"  # where the test fields lie (geofixtures X0, Y0)
KEY = "g10_612_53"


def days(start: date, stop: date):
    d = start
    while d <= stop:
        yield d
        d += timedelta(days=1)


def put(db, start, stop, et, rain):
    vejr._store(db, KEY, vanding.ET, {d: et for d in days(start, stop)})
    vejr._store(db, KEY, vanding.RAIN, {d: rain for d in days(start, stop)})
    db.flush()


def test_helpers():
    assert vanding.store_key("10km_626_53") == "g10_626_53"
    assert vanding.kc("vaarsaed", date(2027, 3, 1)) == 0.2
    assert vanding.kc("vaarsaed", date(2027, 6, 10)) == 1.0
    assert vanding.kc("vaarsaed", date(2027, 5, 3)) == pytest.approx(0.2 + 0.3 * 32 / 44, abs=0.001)
    assert vanding.kc("vaarsaed", date(2027, 9, 1)) == 0.3
    assert vanding.profile("korn", "Vinterhvede") == "vintersaed"
    assert vanding.profile("korn", "Vårbyg") == "vaarsaed"
    assert vanding.profile("olie", "Vinterraps") == "raps"
    assert vanding.profile("andet", "Majs til modenhed") == "majs"
    assert vanding.profile("kartofler", "Spisekartofler") == "kartofler"
    assert vanding.profile(None, None) == "andet"


def test_the_balance_dries_out_and_rain_fills_it(db):
    v = setup(db)  # 4 ha spring barley, JB 1: 10 mm/dm x 6 dm = 60 mm, irrigate at 30
    assert vanding.cells(db, 2027) == {v.mark_id: CELL}
    put(db, date(2027, 4, 1), date(2027, 6, 30), 4.0, 0.0)
    vejr._store(db, KEY, vanding.RAIN, {date(2027, 4, 2): 10.0})
    o = vanding.balance(db, 2027, today=date(2027, 12, 1))
    (f,) = o.marker
    assert (f.taw_mm, f.taerskel_mm, f.kolonne, f.profil) == (
        60.0,
        30.0,
        "uvandet_grovsand",
        "vaarsaed",
    )
    assert f.dage[0].underskud == 0.8 and f.dage[1].underskud == 0.0  # 0.2 x 4, then 10 mm rain
    assert f.underskud_mm == 60.0 and f.vand_pct == 0
    assert f.status == "vand nu" and f.dage_til_taerskel == 0
    assert o.seneste_dato == date(2027, 6, 30) and not o.prognose
    assert o.raekkefoelge == []  # cannot be irrigated
    v.mark.kan_vandes = True
    db.add(Vanding(mark_id=v.mark_id, dato=date(2027, 6, 30), mm=D(40)))
    db.flush()
    (f,) = vanding.balance(db, 2027, today=date(2027, 12, 1)).raekkefoelge
    assert f.vandet_mm == 40 and f.underskud_mm == 24.0 and f.status == "ok"  # 60 + 4 - 40
    c = vanding.chart(f, *vanding.window(2027))
    assert c["taw"] == 60 and c["half"] == 30 and c["future"] == ""
    assert {b["kind"] for b in c["bars"]} == {"regn", "vanding"}
    assert [t["label"] for t in c["ticks"]] == ["apr", "maj", "jun", "jul", "aug", "sep"]


def test_the_forecast_finds_the_day_to_irrigate(db):
    v = setup(db)
    v.mark.kan_vandes = True
    put(db, date(2027, 4, 1), date(2027, 6, 9), 5.0, 20.0)  # always full
    rain = [dmi.ForecastDay(date(2027, 6, 10), 10, 20, 10.0)]
    o = vanding.balance(db, 2027, today=date(2027, 6, 11), forecast=rain)
    (f,) = o.raekkefoelge
    assert o.prognose and f.underskud_mm == 0.0
    # Kc 1.0 from 10 June: 5 mm a day, the first day's 10 mm rain cancels it; 30 mm on day 7
    assert f.dage_til_taerskel == 7 and f.status == "ok"
    assert vanding.chart(f, *vanding.window(2027))["future"]
    stale = vanding.balance(db, 2027, today=date(2027, 6, 20))
    assert not stale.prognose and stale.marker[0].dage_til_taerskel is None


class FakeGrid:
    def __init__(self):
        self.asked = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        p = dict(request.url.params)
        if not request.url.path.endswith("/10kmGridValue/items"):
            return httpx.Response(404)
        self.asked.append((p["cellId"], p["parameterId"], p["datetime"]))
        start, end = (date.fromisoformat(x[:10]) for x in p["datetime"].split("/"))
        value = 3.0 if p["parameterId"] == vanding.ET else 1.0
        feats = [
            {"properties": {"from": f"{d.isoformat()}T00:00:00+00:00", "value": value}}
            for d in days(start, end)
        ]
        off = int(p.get("offset", 0))
        return httpx.Response(200, json={"features": feats[off : off + int(p["limit"])]})

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self.handler))


def test_refresh_fetches_only_what_is_missing(db):
    setup(db)
    fake = FakeGrid()
    with pytest.raises(vanding.WaterError, match="ikke begyndt"):
        vanding.refresh(db, 2027, fake.client(), today=date(2027, 3, 1))
    n = vanding.refresh(db, 2027, fake.client(), today=date(2027, 5, 1))
    assert n == 60 and {a[:2] for a in fake.asked} == {(CELL, vanding.ET), (CELL, vanding.RAIN)}
    fake.asked.clear()
    assert vanding.refresh(db, 2027, fake.client(), today=date(2027, 5, 3)) == 4
    assert all(a[2].startswith("2027-05-01") for a in fake.asked)
    stored = db.scalars(select(VejrDoegn.vaerdi).where(VejrDoegn.station_id == KEY)).all()
    assert len(stored) == 64


def test_registering_irrigation(db):
    v = setup(db)
    g = vanding.add(db, v.mark_id, date.today(), "25,5", " første ")
    assert g.mm == D("25.5") and g.note == "første"
    for bad, msg in (("x", "tal"), ("0", "over 0"), ("250", "200"), ("nan", "over 0")):
        with pytest.raises(vanding.WaterError, match=msg):
            vanding.add(db, v.mark_id, date.today(), bad, None)
    with pytest.raises(vanding.WaterError, match="fremtiden"):
        vanding.add(db, v.mark_id, date.today() + timedelta(days=1), "10", None)
    with pytest.raises(vanding.WaterError, match="findes ikke"):
        vanding.add(db, 999999, date.today(), "10", None)
    vanding.delete(db, g.id)
    assert db.get(Vanding, g.id) is None


def test_registered_mm_counts_in_the_field_plan_when_more(db):
    v = setup(db)
    choice = {area_of(db, v): markplan.Choice(1, True)}
    (f,) = markplan.evaluate(db, 2027, choice, "x").marker
    db.add(Vanding(mark_id=v.mark_id, dato=date(2027, 6, 1), mm=D(150)))
    db.flush()
    (g,) = markplan.evaluate(db, 2027, choice, "x").marker
    # 150 instead of 100 mm; P16: 8 kr/mm/ha work + 10 m3 x 0.43 kWh x 1.5 kr electricity
    assert g.omkostning_kr - f.omkostning_kr == 50 * 4 * (8 + 10 * D("0.43") * D("1.5"))


def field_2026(db):
    afgroeder.import_file(db, None)
    v = marker.create_field(db, 2026, "7", "Engen", rect(0, 0, 100, 400), confirm_overlap=True)
    area = db.scalar(select(Dyrkningsomraade.id).where(Dyrkningsomraade.mark_version_id == v.id))
    plan.set_crop(db, 2026, [area], striber.CropInput(1, None))
    db.add(MarkFakta(mark_version_id=v.id, dominerende_jb=1, jb_kilde="test", historik=[]))
    v.mark.kan_vandes = True
    db.flush()
    return v


def test_vanding_page(client, user, app_db, monkeypatch):
    with Session(app_db) as db:
        mark_id = field_2026(db).mark_id
        db.commit()
    fake = FakeGrid()
    monkeypatch.setattr(dmi, "client", fake.client)
    login(client, user)
    page = client.get("/bedrift/vanding?saeson=2026").text
    assert "Vanding 2026" in page and "Ingen vejrdata" in page
    token = page.split('name="csrf_token" value="')[1].split('"')[0]
    r = client.post("/bedrift/vanding/hent", data={"csrf_token": token, "saeson": "2026"})
    assert r.status_code == 303 and "besked=" in r.headers["location"]
    page = client.get(r.headers["location"]).text
    assert "Hvor skal der vandes?" in page and "vand nu" in page and 'class="vandgraf"' in page
    form = {"csrf_token": token, "saeson": "2026", "mark_id": str(mark_id)}
    r = client.post(
        "/bedrift/vanding/registrer",
        data=form | {"dato": "2026-07-01", "mm": "30", "note": "rampe"},
    )
    assert r.status_code == 303
    page = client.get("/bedrift/vanding?saeson=2026").text
    assert "rampe" in page and "01.07.2026" in page
    bad = client.post("/bedrift/vanding/registrer", data=form | {"dato": "2026-07-01", "mm": "x"})
    assert "fejl=" in bad.headers["location"]
    with Session(app_db) as db:
        gid = db.scalar(select(Vanding.id))
    r = client.post(f"/bedrift/vanding/{gid}/slet", data={"csrf_token": token, "saeson": "2026"})
    assert r.status_code == 303 and "rampe" not in client.get("/bedrift/vanding?saeson=2026").text
    assert 'href="/bedrift/vanding?saeson=2026" aria-current="page"' in page  # PO 2026-12-13: tab
    assert "Vandbalance og vanding" in client.get("/viden/antagelser").text
