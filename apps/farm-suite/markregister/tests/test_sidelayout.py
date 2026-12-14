"""P11 (PO 2026-12-12): the map as a panel beside the tables, key figures that stay in place, and
tables that are saved without loading the page again."""

import threading
import time
from urllib.parse import urlsplit

import pytest
import uvicorn
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import markplan
from markregister.models import Dyrkningsomraade, Mark
from tests.helpers import allow_code_reuse, area_of, code_for, login
from tests.test_bord import WHEAT, field, second_field
from tests.test_soegeliste import browser  # noqa: F401 - the fixture

S = 2027
WIDE, PHONE = {"width": 1400, "height": 800}, {"width": 390, "height": 800}
STAYS = "window.samme = true"  # gone if the page is loaded again


@pytest.fixture
def web(client, user, app_db):
    with Session(app_db) as db:
        fields = [field(db), second_field(db)]
        client.ids = [v.mark_id for v in fields]
        client.nr = [db.get(Mark, i).marknr for i in client.ids]
        client.areas = [area_of(db, v) for v in fields]  # Afgrødeplan is per area (PO 2026-12-13)
        db.commit()
    login(client, user)
    return client


@pytest.fixture
def open_page(browser, web, user, app_db):  # noqa: F811
    """Pages in Edge from a running server: redirects after a save need a real one."""
    from markregister.main import app

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    url = f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    ctx = browser.new_context(base_url=url, service_workers="block")
    ctx.set_default_timeout(10_000)
    ctx.route(lambda u: urlsplit(u).hostname != "127.0.0.1", lambda r: r.abort())  # map tiles
    allow_code_reuse(app_db, user)
    page = ctx.new_page()
    page.goto("/login")
    page.fill("input[name=email]", user.email)
    page.fill("input[name=kodeord]", user.password)
    page.click("main form button[type=submit]")
    page.fill("input[name=kode]", code_for(user.secret))
    page.click("main form button[type=submit]")
    page.wait_for_url("**/idag")

    def _open(path, viewport):
        page = ctx.new_page()
        page.set_viewport_size(viewport)
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.goto(path)
        return page

    yield _open
    ctx.close()
    server.should_exit = True
    thread.join(10)


def click_map(page, map_id, i=0):
    """Press a field on the map itself."""
    page.locator(f"#{map_id} path.leaflet-interactive").nth(i).click()


@pytest.mark.parametrize(
    "path",
    [
        "/plan/bord", "/bedrift/saedskifte", "/plan/saedskifte",
        "/bedrift/markplan", "/bedrift/kvaelstof",
        "/bedrift/markdata", "/bedrift/jordproever", "/bedrift/terraen", "/bedrift/daekningsbidrag",
    ],
)  # fmt: skip
def test_pages_with_a_row_per_field_have_the_map_panel(web, path):
    page = web.get(f"{path}?saeson={S}").text
    assert 'id="kortflade"' in page
    for nr in web.nr:
        assert f'data-marknr="{nr}"' in page


def test_pages_without_fields_in_rows_have_no_map_panel(web):
    assert 'id="kortflade"' not in web.get("/lager").text


def test_markplan_is_one_page_and_the_old_address_goes_there(web):
    r = web.get(f"/plan/saeson?saeson={S}&planlagt=2", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/plan?saeson={S}&planlagt=2"
    page = web.get(r.headers["location"]).text
    assert f"Driftsplan {S}" in page and "2 kørsler planlagt fra skabelonen" in page
    assert 'id="plankort"' in page and 'id="saesonplan"' in page and "Planlagt arbejde" in page


def test_the_map_and_the_table_show_the_same_choice(open_page, web):
    page = open_page(f"/plan/bord?saeson={S}", viewport=WIDE)
    page.wait_for_selector("#kortflade[data-antal='2']")
    click_map(page, "kortflade")
    page.wait_for_selector("#kortflade[data-valgt='1']")
    assert page.locator("tr[data-marknr].valgt").count() == 1
    other = page.locator("tr[data-marknr]:not(.valgt) td:first-child")
    other.click()
    assert page.locator("tr[data-marknr].valgt").count() == 2
    assert "2 marker valgt" in page.inner_text("#kortvalg")
    page.evaluate(STAYS)
    page.evaluate(  # the search list hides the select (PO 2026-12-13: crops are searchable here)
        "([name, kode]) => { const s = document.querySelector(name); s.value = kode;"
        " s.dispatchEvent(new Event('change', { bubbles: true })); }",
        ["#valgt-afgroede", str(WHEAT)],
    )  # both fields at once, not saved
    page.locator(f'tr[data-omraade][data-kode="{WHEAT}"]').nth(1).wait_for()
    assert page.evaluate("window.samme") and page.locator("tr[data-marknr].valgt").count() == 2
    page.click("#kortryd")
    assert page.locator("tr[data-marknr].valgt").count() == 0 and not page.errors


def test_map_left_table_right_and_the_map_folds(open_page):
    page = open_page(f"/plan/bord?saeson={S}", viewport=WIDE)
    side, main = page.locator("#kortflade").bounding_box(), page.locator("#indhold").bounding_box()
    assert side["x"] + side["width"] <= main["x"]
    page.click("#kortknap")
    assert not page.locator("#kortflade").is_visible() and page.locator(".noegletal").is_visible()
    page.reload()  # remembered
    assert not page.locator("#kortflade").is_visible()
    page.click("#kortknap")
    page.wait_for_selector("#kortflade[data-antal='2']")
    assert not page.errors


def test_on_a_phone_the_map_is_on_top(open_page):
    for path in (f"/plan/bord?saeson={S}", f"/plan?aar={S}"):
        page = open_page(path, viewport=PHONE)
        box = page.locator("#kortflade, #plankort").bounding_box()
        table = page.locator(".tablewrap.rul").bounding_box()
        assert box["y"] + box["height"] <= table["y"], path
        assert not page.evaluate("document.documentElement.scrollWidth > window.innerWidth"), path
        assert not page.errors


@pytest.mark.parametrize("size", (WIDE, PHONE), ids=("pc", "telefon"))
def test_key_figures_stay_in_view(open_page, size):
    page = open_page(f"/plan/bord?saeson={S}", viewport=size)
    page.evaluate("window.scrollTo(0, document.body.scrollHeight * 0.6)")
    page.wait_for_timeout(100)
    box = page.locator(".noegletal dl").bounding_box()
    assert 0 <= box["y"] and box["y"] + box["height"] <= size["height"]
    text = page.inner_text(".noegletal")
    for word in ("Dækningsbidrag", "Udgifter", "Kvælstof", "N-udledning", "Timer"):
        assert word in text


def test_the_board_works_out_and_saves_in_place(open_page, web, app_db):
    page = open_page(f"/plan/bord?saeson={S}", viewport={"width": 1400, "height": 500})
    page.evaluate(STAYS)
    page.evaluate("document.querySelector('.rul').scrollTop = 40; window.scrollTo(0, 150)")
    before = page.evaluate("[document.querySelector('.rul').scrollTop, window.scrollY]")
    assert before[1] > 0
    page.evaluate(  # a person's choice, without Playwright scrolling the page first
        "([name, kode]) => { const s = document.querySelector(`[name=${name}]`); s.value = kode;"
        " s.dispatchEvent(new Event('change', { bubbles: true })); }",
        [f"kode_{web.areas[0]}", str(WHEAT)],
    )
    page.wait_for_selector("#sidetal >> text=ikke gemt")
    assert page.evaluate("[document.querySelector('.rul').scrollTop, window.scrollY]") == before
    page.evaluate("document.querySelector('button[value=gem]').click()")
    page.wait_for_selector("#beskeder .besked:has-text('Gemt i planen')")  # the toasts (P12)
    assert page.evaluate("window.scrollY") == before[1] and page.evaluate("window.samme")
    assert not page.errors
    with Session(app_db) as db:
        assert markplan.plan_choices(db, S)[web.areas[0]].kode == WHEAT


def test_an_error_is_shown_and_the_typed_values_stay(open_page, web, app_db, monkeypatch):
    # P16: the mm field is gone from the board (the water follows the weather); the error now
    # comes from fetching DMI's past seasons for the irrigation norm while DMI is down
    from markregister.adapters import dmi

    def down(*args, **kwargs):
        raise dmi.DmiError("503")

    monkeypatch.setattr(dmi, "grid_daily_values", down)
    with Session(app_db) as db:
        db.get(Mark, web.ids[0]).kan_vandes = True
        db.commit()
    page = open_page(f"/plan/bord?saeson={S}", viewport=WIDE)
    page.evaluate(STAYS)
    page.locator(f"[name=sort_{web.areas[0]}]").fill("Sejet")
    page.locator("button[value=hent_vejr]").click()
    page.wait_for_selector("#beskeder .besked.error:has-text('DMI svarede ikke')")
    assert page.locator(f"[name=sort_{web.areas[0]}]").input_value() == "Sejet"
    assert page.evaluate("window.samme") and not page.errors


def test_without_connection_nothing_is_lost(open_page, web):
    page = open_page(f"/plan/bord?saeson={S}", viewport=WIDE)
    page.route("**/plan/bord", lambda r: r.abort())
    page.evaluate(  # the search list hides the select (PO 2026-12-13: crops are searchable here)
        "([name, kode]) => { const s = document.querySelector(name); s.value = kode;"
        " s.dispatchEvent(new Event('change', { bubbles: true })); }",
        [f"[name=kode_{web.areas[0]}]", str(WHEAT)],
    )
    page.wait_for_selector("#beskeder .besked.error:has-text('Ingen forbindelse')")
    assert page.input_value(f"[name=kode_{web.areas[0]}]") == str(WHEAT)


def test_a_pass_is_planned_from_the_table_without_loading_the_page(open_page, web):
    page = open_page(f"/plan?aar={S}", viewport=WIDE)
    page.wait_for_selector("#plankort[data-antal='2']")
    page.evaluate(STAYS)
    page.locator("#saesonplan [name=valgt]").first.check()
    assert page.get_attribute("#plankort", "data-valgt") == "1"
    click_map(page, "plankort", 1)
    page.wait_for_selector("#plankort[data-valgt='2']")
    assert page.locator("#saesonplan [name=valgt]:checked").count() == 2
    page.click("text=Kørsel ▾")
    page.click("[data-koersel=jordbearbejdning]")
    page.locator("#form-jordbearbejdning [name=dato]").fill(f"{S}-04-01")
    page.locator("#form-jordbearbejdning select").first.select_option(index=1)
    page.click("#form-jordbearbejdning [data-field=knap]")
    page.wait_for_selector("#arbejde >> text=01.04.2027")
    assert page.locator("#saesonplan a[href*='vis=']").count() == 2
    page.locator("#saesonplan a[href*='vis=']").first.click()  # opens the pass here
    page.wait_for_selector("#form-jordbearbejdning >> text=Ret plan")
    for left in (1, 0):  # one pass per field
        page.click("#arbejde [data-slet] >> nth=0")
        page.wait_for_selector("text=Den planlagte opgave er slettet")
        page.locator("#arbejde [data-slet]").nth(left).wait_for(state="detached")
    page.wait_for_selector("#arbejde >> text=Intet planlagt endnu")
    assert page.evaluate("window.samme") and not page.errors


def test_a_crop_is_saved_on_afgroedeplan_and_shown_on_driftsplan(open_page, web, app_db):
    """PO 2026-12-13 (UI approved): crops are chosen on Afgrødeplan; Driftsplan shows them."""
    page = open_page(f"/plan/bord?saeson={S}", viewport=WIDE)
    page.locator(f"[name=sort_{web.areas[0]}]").fill("Prøvesort")
    page.locator(f"[name=sort_{web.areas[0]}]").press("Tab")
    page.wait_for_selector("#sidetal >> text=ikke gemt")
    page.click("button[value=gem]")
    page.wait_for_selector("#beskeder .besked:has-text('Gemt i planen')")
    plan = open_page(f"/plan?aar={S}", viewport=WIDE)
    plan.wait_for_selector("#plankort[data-antal='2']")
    assert "Prøvesort" in plan.inner_text("#saesonplan") and not page.errors
    with Session(app_db) as db:
        assert db.scalar(select(Dyrkningsomraade.id)) is not None


def test_an_ordinary_table_form_is_saved_in_place(open_page):
    page = open_page("/maskiner", viewport={"width": 390, "height": 300})
    page.evaluate(STAYS)
    page.evaluate("window.scrollTo(0, 60)")
    y = page.evaluate("window.scrollY")
    assert y > 0
    page.evaluate("document.querySelector('form[action=\"/maskiner/standard\"]').requestSubmit()")
    page.wait_for_selector("form[action$='/fjern']", state="attached")
    assert page.evaluate("window.samme") and page.evaluate("window.scrollY") == y
    assert not page.errors


def test_the_menu_shows_clearly_where_you_are(open_page):
    page = open_page(f"/plan/bord?saeson={S}", viewport=WIDE)
    colour = "e => getComputedStyle(e).backgroundColor"
    now = page.locator(".mainnav [aria-current=page]")
    assert now.inner_text() == "Sæsonplan" and now.evaluate(colour) == "rgb(255, 255, 255)"
    tab = page.locator(".faner [aria-current=page]")
    others = page.locator(".faner a:not([aria-current])").first
    assert tab.inner_text() == "Afgrødeplan" and tab.evaluate(colour) != others.evaluate(colour)
    phone = open_page(f"/plan/bord?saeson={S}", viewport=PHONE)
    assert phone.locator(".hersted").inner_text() == "Sæsonplan"
