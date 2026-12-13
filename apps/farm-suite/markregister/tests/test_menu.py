"""U8: the pages are gathered in groups; the pages of a group are tabs. No page is left out."""

import re

import pytest
from sqlalchemy.orm import Session

from markregister import menu
from markregister.main import app
from tests.helpers import login
from tests.test_saaning_saasaed import open_page  # noqa: F401 - the fixture
from tests.test_skabeloner import S, setup
from tests.test_soegeliste import browser  # noqa: F401 - the fixture

# Pages without a menu: before login, and what the phone shows without a connection.
OUTSIDE = {"/", "/login", "/login/2fa", "/offline"}
# P12 (PO 2026-12-13, UI approved): five groups, one per kind of work
GROUPS = ["Kør", "Sæsonplan", "Data", "Ressourcer", "Rapporter"]


def nav(html, label):
    found = re.search(rf'<nav[^>]*aria-label="{label}"[^>]*>(.*?)</nav>', html, re.S)
    return found.group(1) if found else ""


def links(html):
    return re.findall(r'<a href="([^"]*)"( aria-current="page")?[^>]*>([^<]*)</a>', html)


def current(html):
    return [text for _, now, text in links(html) if now]


@pytest.fixture
def web(client, user, app_db):
    with Session(app_db) as db:
        setup(db)
        db.commit()
    login(client, user)
    return client


def pages():
    for path, methods in app.openapi()["paths"].items():
        ok = methods.get("get", {}).get("responses", {}).get("200", {})
        if "text/html" in ok.get("content", {}):
            yield path


def test_the_groups_and_their_tabs(web):
    page = web.get(f"/plan/bord?saeson={S}").text
    assert [t for *_, t in links(nav(page, "Menu"))] == GROUPS
    assert current(nav(page, "Menu")) == ["Sæsonplan"]
    assert current(nav(page, "Sider i Sæsonplan")) == ["Afgrødeplan"]
    tabs = {g.navn: [t.navn for t in g.faner] for g in menu.GROUPS}
    # left to right in the order the plan is made; no Oversigt page
    assert tabs["Sæsonplan"] == [
        "Markår", "Markgrænser", "Dyrkningsområder", "Afgrødeplan", "Driftsplan", "Skabeloner"
    ]  # fmt: skip
    assert tabs["Kør"] == ["I dag", "Kør", "Notater"]
    assert {"Markdata", "Jordprøver", "Terræn", "Satellit", "Vejr", "Vanding"} <= set(tabs["Data"])
    assert "Hydranter" in tabs["Data"]  # PO 2026-12-13: under Data for now
    assert {"Lager", "Behov", "Varekatalog", "Blandinger", "Maskiner", "Priser"} == set(
        tabs["Ressourcer"]
    )  # P13: Blandinger
    assert {"Sæsonopgørelse", "Udbytte", "Dækningsbidrag", "Tilskud", "Fællesskema"} <= set(
        tabs["Rapporter"]
    )
    assert "Scenarier" not in tabs["Rapporter"]  # P10 (PO 2026-12-11): the board replaces it
    assert {"Brugere", "Viden", "Antagelser"} <= {t.navn for t in menu.USER.faner}


def test_every_page_has_a_place_in_the_menu():
    found = [p for p in pages() if p not in OUTSIDE and not p.startswith("/invitation")]
    assert len(found) > 30
    assert [p for p in found if not menu.placed(p)] == []


def test_every_tab_opens_and_shows_where_you_are(web):
    for group in (*menu.GROUPS, menu.USER):
        for tab in group.faner:
            href = tab.href(S, [S])
            r = web.get(href)
            assert r.status_code == 200, href
            assert current(nav(r.text, f"Sider i {group.navn}")) == [tab.navn], href


def test_the_season_follows_from_tab_to_tab(web):
    tabs = nav(web.get(f"/plan/bord?saeson={S}").text, "Sider i Sæsonplan")
    assert f'href="/plan/bord?saeson={S}"' in tabs and f'href="/plan?aar={S}"' in tabs
    assert f'href="/bedrift/markaar/{S}"' in tabs  # Markår is a tab (PO 2026-12-13)
    assert f'href="/bedrift/tegn?saeson={S}"' in tabs


def test_pages_below_a_tab_belong_to_it():
    for path, group, tab in (
        # PO 2026-12-13 (UI approved): the five groups
        ("/marker/7", "Data", "Kort og liste"),
        ("/bedrift/markaar/ny", "Sæsonplan", "Markår"),
        ("/bedrift/tegn", "Sæsonplan", "Dyrkningsområder"),
        ("/bedrift/markplan", "Sæsonplan", "Afgrødeplan"),
        ("/bedrift/kvaelstof", "Sæsonplan", "Afgrødeplan"),
        ("/bedrift/aarshjul", "Sæsonplan", "Driftsplan"),
        ("/bedrift/udskrift", "Rapporter", "Udskrift"),
        ("/inputs", "Ressourcer", "Varekatalog"),
        ("/bedrift/optimering", "Sæsonplan", "Afgrødeplan"),
        ("/bedrift/scenarier", "Sæsonplan", "Afgrødeplan"),
        ("/plan/skabelon", "Sæsonplan", "Driftsplan"),
        ("/plan/skabeloner/ny", "Sæsonplan", "Skabeloner"),
        ("/bedrift/saedskifte", "Sæsonplan", "Afgrødeplan"),
        ("/bedrift/ejendom", "Bruger", "Bedrift"),
    ):
        g, t = menu.find(path)
        assert (g.navn, t.navn) == (group, tab), path


def test_only_the_owner_has_the_tab_for_users():
    def shown(owner):
        return [t["navn"] for t in menu.build("/sessioner", None, [], owner)["faner"]]

    assert "Brugere" in shown(True) and "Brugere" not in shown(False)


def test_without_a_farm_year_step_one_creates_one(client, user):
    login(client, user)
    page = client.get("/bedrift").text  # PO 2026-12-13: no Oversigt page; the hint and the tab
    assert 'href="/bedrift/markaar/ny"' in page


def test_no_tabs_before_login(client):
    assert "Sider i" not in client.get("/login").text


@pytest.mark.parametrize("width", (390, 1280))
def test_in_the_browser(open_page, width):  # noqa: F811
    size = {"width": width, "height": 800}
    page = open_page(f"/bedrift/udskrift?saeson={S}", viewport=size)
    tab = page.locator('.faner [aria-current="page"]')
    box = tab.bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= width  # the last tab is scrolled into view
    assert box["height"] >= 40  # big enough for a finger
    assert not page.evaluate("document.documentElement.scrollWidth > window.innerWidth")
    assert not page.errors
