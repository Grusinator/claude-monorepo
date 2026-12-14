"""U9a: colour the overview map's fields by a chosen field (PO 2026-12-09).

Numbers on a fixed scale from white to blue (the same blue means the same everywhere); categories
with fixed colours; a field without a value has no colour and says "ingen data"."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from markregister import display, kortfarver, marker, vanding
from markregister.models import Aktivitet, MarkFakta
from tests.geofixtures import rect
from tests.helpers import csrf_from
from tests.test_kvaelstof import field_with_plan
from tests.test_vanding import put

Y = 2027


def test_white_to_blue_on_a_fixed_scale():
    assert kortfarver.blue(0) == "#ffffff"
    assert kortfarver.blue(1) == "#084594"
    assert kortfarver.blue(-3) == "#ffffff" and kortfarver.blue(7) == "#084594"
    assert kortfarver.blue(0.5) == "#84a2ca"


@pytest.fixture
def fields(db):
    """Field 1 (4 ha, JB 1, after winter rape, 124 kg N/ha planned) and field 2 without facts."""
    v = field_with_plan(db)
    db.get(MarkFakta, v.id).retention_pct = Decimal("60")
    other = marker.create_field(db, Y, "2", "Engen", rect(300, 0, 100, 100), confirm_overlap=True)
    db.flush()
    return v.mark_id, other.mark_id


def test_numbers_are_coloured_white_to_blue_with_their_value(db, fields):
    one, two = fields
    n = kortfarver.colour_by(db, Y, "kvaelstof", today=date(Y, 3, 1))
    assert (n["type"], n["enhed"], n["lo"], n["hi"]) == ("tal", "kg N/ha", 0, 250)
    assert n["marker"][str(one)] == {"farve": kortfarver.blue(124 / 250), "tekst": "124 kg N/ha"}
    assert n["marker"][str(two)] == {"farve": kortfarver.blue(0), "tekst": "0 kg N/ha"}
    assert [s["farve"] for s in n["skala"]][0] == "#ffffff"
    assert [s["farve"] for s in n["skala"]][-1] == "#084594"

    r = kortfarver.colour_by(db, Y, "retention")
    assert r["marker"][str(one)] == {"farve": kortfarver.blue(0.6), "tekst": "60 %"}
    assert r["marker"][str(two)] == {"farve": None, "tekst": "ingen data"}

    jb = kortfarver.colour_by(db, Y, "jb")
    assert jb["marker"][str(one)] == {"farve": kortfarver.blue(0), "tekst": "JB 1"}
    assert jb["marker"][str(two)]["farve"] is None


def test_the_water_deficit_is_the_irrigation_pages_figure(db, fields):
    one, _ = fields
    put(db, date(Y, 4, 1), date(Y, 6, 30), 4.0, 0.0)
    today = date(Y, 7, 1)
    deficit = next(f for f in vanding.balance(db, Y, today=today).marker if f.mark_id == one)
    w = kortfarver.colour_by(db, Y, "vanding", today=today)
    assert (w["enhed"], w["lo"], w["hi"]) == ("mm", 0, 100)
    assert w["marker"][str(one)] == {
        "farve": kortfarver.blue(deficit.underskud_mm / 100),
        "tekst": f"{deficit.underskud_mm:.0f} mm underskud",
    }


def test_the_preceding_crop_is_a_category_in_its_groups_colour(db, fields):
    one, two = fields
    f = kortfarver.colour_by(db, Y, "forfrugt")
    assert f["type"] == "kategori"
    raps = f["marker"][str(one)]
    assert raps["tekst"] == "Vinterraps" and raps["farve"] == display.group_colour("olie")
    assert {"farve": raps["farve"], "tekst": display.group_label("olie")} in f["skala"]
    assert f["marker"][str(two)] == {"farve": None, "tekst": "ingen data"}


def test_the_status_of_the_season(db, fields):
    one, two = fields  # field 1 has two fertiliser passes planned for 1 April
    s = kortfarver.colour_by(db, Y, "status", today=date(Y, 3, 1))
    assert s["type"] == "kategori"
    assert s["marker"][str(one)]["tekst"] == "planlagt"
    assert s["marker"][str(two)] == {"farve": None, "tekst": "ingen data"}
    late = kortfarver.colour_by(db, Y, "status", today=date(Y, 4, 5))
    assert late["marker"][str(one)]["tekst"] == "forsinket"
    for a in db.scalars(select(Aktivitet).where(Aktivitet.mark_id == one)):
        a.status = "udfoert"  # the season lies ahead, so carry_out would refuse the date
    db.flush()
    done = kortfarver.colour_by(db, Y, "status", today=date(Y, 4, 5))
    assert done["marker"][str(one)]["tekst"] == "gødet"
    colours = {e["tekst"]: e["farve"] for e in done["skala"]}
    assert {"planlagt", "sået", "gødet", "høstet", "forsinket"} <= set(colours)
    assert len(set(colours.values())) == len(colours)  # each its own colour


def test_an_unknown_choice_is_refused(db):
    with pytest.raises(kortfarver.ColourError):
        kortfarver.colour_by(db, Y, "hemmelig")


def test_the_overview_map_offers_the_choices_and_serves_them(client, user, app_db):
    from sqlalchemy.orm import Session

    from tests.helpers import login

    with Session(app_db) as s:
        field_with_plan(s)
        s.commit()
    login(client, user)
    page = client.get(f"/bedrift?aar={Y}").text
    assert 'id="farvefter"' in page
    for key, label in kortfarver.CHOICES.items():
        assert f'value="{key}"' in page and label in page
    r = client.get(f"/api/kort/farver?saeson={Y}&efter=kvaelstof")
    assert r.status_code == 200 and r.json()["enhed"] == "kg N/ha"
    assert client.get(f"/api/kort/farver?saeson={Y}&efter=x").status_code == 422
    assert csrf_from(client.get("/sessioner"))  # still logged in


# --- in a browser ------------------------------------------------------------------------------

from tests.test_soegeliste import browser  # noqa: E402, F401 - the fixture


@pytest.fixture
def live(browser, client, user, app_db):  # noqa: F811
    import threading
    import time

    import uvicorn
    from sqlalchemy.orm import Session

    from markregister.main import app
    from tests.helpers import allow_code_reuse, code_for

    with Session(app_db) as s:
        field_with_plan(s)
        s.commit()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    url = f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, base_url=url)
    page = ctx.new_page()
    page.set_default_timeout(10_000)
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    allow_code_reuse(app_db, user)
    page.goto("/login")
    page.fill("input[name=email]", user.email)
    page.fill("input[name=kodeord]", user.password)
    page.click("main form button[type=submit]")
    page.fill("input[name=kode]", code_for(user.secret))
    page.click("main form button[type=submit]")
    page.wait_for_url("**/idag")
    yield page
    ctx.close()
    server.should_exit = True
    thread.join(10)


def test_colour_the_map_by_nitrogen_and_back_to_crops(live):
    page = live
    page.goto(f"/bedrift?aar={Y}")
    field = "#oversigtskort path.leaflet-interactive"
    page.wait_for_selector(field, state="attached")
    crop = page.get_attribute(field, "fill")
    page.select_option("#farvefter", "kvaelstof")
    want = kortfarver.blue(124 / 250)
    page.wait_for_function(
        f"() => document.querySelector('{field}').getAttribute('fill') === '{want}'"
    )
    assert "kg N/ha" in page.inner_text("#farveforklaring")
    assert "ingen data" in page.inner_text("#farveforklaring")
    page.reload()  # the choice is remembered
    page.wait_for_function(
        f"() => document.querySelector('{field}').getAttribute('fill') === '{want}'"
    )
    page.select_option("#farvefter", "afgroede")
    page.wait_for_function(
        f"() => document.querySelector('{field}').getAttribute('fill') === '{crop}'"
    )
    assert page.inner_text("#farveforklaring") == ""
    assert page.errors == []
