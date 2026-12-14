"""Soil samples (feedback 2026-12-09): the page's forms open as pop-ups from two buttons, the page
has no map of its own, and the samples are a layer on the overview map that is switched on and off.
Every map sends its origin to OpenStreetMap, whose tile policy requires it."""

import re
import threading
import time
from pathlib import Path

import pytest

from tests.helpers import allow_code_reuse, code_for, csrf_from
from tests.test_jordproever import S, utm_csv, web  # noqa: F401 - the fixture
from tests.test_soegeliste import browser  # noqa: F401 - the fixture

STATIC = Path(__file__).parents[1] / "src" / "markregister" / "web" / "static"


def test_the_forms_open_from_buttons_and_the_page_has_no_map(web):  # noqa: F811
    page = web.get(f"/bedrift/jordproever?saeson={S}").text
    assert 'data-dialog="jord-fil"' in page and 'data-dialog="jord-tast"' in page
    assert '<dialog id="jord-fil"' in page and '<dialog id="jord-tast"' in page
    assert 'id="jordkort"' not in page and "jordproever.js" not in page
    assert "popup.js" in page


def test_a_bad_file_or_sample_opens_its_dialog_again_with_the_error(web):  # noqa: F811
    csrf = csrf_from(web.get(f"/bedrift/jordproever?saeson={S}"))
    bad = web.post(
        "/bedrift/jordproever/import",
        data={"csrf_token": csrf},
        files={"fil": ("x.csv", b"Rt\n99\n", "text/csv")},
    )
    assert bad.status_code == 422 and 'id="aaben-dialog" data-id="jord-fil"' in bad.text
    dialog = bad.text.split('<dialog id="jord-fil"', 1)[1].split("</dialog>", 1)[0]
    assert "Linje 2" in dialog
    bad = web.post("/bedrift/jordproever", data={"csrf_token": csrf, "mark_id": "", "rt": "6"})
    assert bad.status_code == 422 and 'id="aaben-dialog" data-id="jord-tast"' in bad.text


def test_the_overview_map_has_the_soil_samples(web):  # noqa: F811
    csrf = csrf_from(web.get(f"/bedrift/jordproever?saeson={S}"))
    web.post(
        "/bedrift/jordproever/import",
        data={"csrf_token": csrf},
        files={"fil": ("lab.csv", utm_csv(), "text/csv")},
    )
    page = web.get(f"/bedrift?aar={S}").text
    assert "data-jordproever=" in page and "&#34;rt&#34;: 6.2" in page


def test_every_map_sends_its_origin_to_openstreetmap():
    """OSM's tile policy requires a Referer; the app's own policy (same-origin) sends none unless
    the tile layer asks for it."""
    missing = []
    for js in STATIC.glob("*.js"):
        for call in re.findall(r"L\.tileLayer\([^;]*?\}\)", js.read_text(encoding="utf-8"), re.S):
            if "referrerPolicy" not in call:
                missing.append(js.name)
    assert missing == []


@pytest.fixture
def overview(browser, client, user, app_db, web):  # noqa: F811
    import uvicorn

    from markregister.main import app

    csrf = csrf_from(web.get(f"/bedrift/jordproever?saeson={S}"))
    web.post(
        "/bedrift/jordproever/import",
        data={"csrf_token": csrf},
        files={"fil": ("lab.csv", utm_csv(), "text/csv")},
    )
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


def test_soil_samples_are_switched_on_and_off_on_the_overview_map(overview):
    page = overview
    page.goto(f"/bedrift?aar={S}")
    page.wait_for_selector("#oversigtskort .leaflet-control-layers", state="attached")
    assert page.locator("#oversigtskort path.jordproeve").count() == 0  # off to begin with
    page.hover("#oversigtskort .leaflet-control-layers")
    page.get_by_label("Jordprøver").check()
    page.wait_for_selector("#oversigtskort path.jordproeve", state="attached")
    assert (
        page.locator("#oversigtskort path.jordproeve").count() == 3
    )  # also the one outside a field
    page.get_by_label("Jordprøver").uncheck()
    assert page.locator("#oversigtskort path.jordproeve").count() == 0
    page.goto(f"/bedrift/jordproever?saeson={S}")
    page.click('button[data-dialog="jord-fil"]')
    assert page.locator("dialog#jord-fil").is_visible()
    page.click("dialog#jord-fil [data-close]")
    page.click('button[data-dialog="jord-tast"]')
    assert page.locator("dialog#jord-tast").is_visible()
    assert page.errors == []
