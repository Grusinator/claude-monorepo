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
GROUPS = ["I dag", "Marker", "Plan", "Drift", "Økonomi"]  # P11: Lager is in Drift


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
    assert current(nav(page, "Menu")) == ["Plan"] and current(nav(page, "Sider i Plan")) == [
        "Sæsonplan"
    ]
    tabs = {g.navn: [t.navn for t in g.faner] for g in menu.GROUPS}
    # P11 (PO 2026-12-12): the map is a panel, not a page; Behov and Lager are in Drift
    assert tabs["Plan"] == ["Oversigt", "Sæsonplan", "Markplan"]
    assert {"Markdata", "Jordprøver", "Terræn", "Satellit"} <= set(tabs["Marker"])
    assert not {"Tegn og ret", "Markår"} & set(tabs["Marker"])  # under Plan (PO 2026-12-09)
    assert tabs["Drift"] == ["Kør", "Behov", "Lager", "Maskiner", "Notater", "Vejr", "Vanding"]
    assert not tabs["I dag"]
    assert {"Sæsonopgørelse", "Udbytte", "Dækningsbidrag"} <= set(tabs["Økonomi"])
    assert "Scenarier" not in tabs["Økonomi"]  # P10 (PO 2026-12-11): the board replaces it
    assert {"Priser", "Tilskud", "Fællesskema"} <= set(tabs["Økonomi"])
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
    tabs = nav(web.get(f"/plan/bord?saeson={S}").text, "Sider i Plan")
    assert f'href="/plan/bord?saeson={S}"' in tabs and f'href="/plan?aar={S}"' in tabs
    assert f'href="/plan/trin?saeson={S}"' in tabs
    steps = web.get(f"/plan/trin?saeson={S}").text
    assert f'href="/bedrift/markaar/{S}"' in steps  # Markår is reached from step 1 (P10)


def test_pages_below_a_tab_belong_to_it():
    for path, group, tab in (
        ("/marker/7", "Marker", "Kort og markliste"),
        ("/bedrift/markaar/ny", "Plan", "Oversigt"),  # P10: from step 1
        ("/bedrift/tegn", "Plan", "Oversigt"),
        ("/bedrift/markplan", "Plan", "Sæsonplan"),  # P10: from step 3
        ("/bedrift/kvaelstof", "Plan", "Sæsonplan"),
        ("/bedrift/aarshjul", "Plan", "Markplan"),
        ("/bedrift/udskrift", "Drift", "Behov"),
        ("/inputs", "Drift", "Lager"),
        ("/bedrift/optimering", "Plan", "Sæsonplan"),  # P10: the board replaces it
        ("/bedrift/scenarier", "Plan", "Sæsonplan"),
        ("/plan/skabelon", "Plan", "Markplan"),
        ("/plan/skabeloner/ny", "Plan", "Markplan"),  # P10 (PO 2026-12-11): not a tab
        ("/bedrift/saedskifte", "Plan", "Sæsonplan"),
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
    page = client.get("/plan/trin").text  # P10: Markår is reached from step 1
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
