"""U7: a sowing starts from the seed, which brings the crop, the variety and the code along.

The rules are tested on the server; the sowing form and the crop pickers in a real browser, on the
app's own pages: the browser's requests are handed to the test client (no server is started).
"""

from datetime import date
from decimal import Decimal
from urllib.parse import urlsplit

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import afgroeder, aktiviteter, inputs, marker, plan, saasaed, saesonplan, striber
from markregister.models import Afgroedevalg, AktivitetSaaning, AuditLog, Dyrkningsomraade, Input
from tests.geofixtures import rect
from tests.helpers import csrf_from, login
from tests.test_soegeliste import browser  # noqa: F401 - the fixture

S = 2026
BARLEY, WINTER_BARLEY, WHEAT = 1, 10, 11


@pytest.fixture
def farm(db):
    return setup(db)


def setup(db):
    afgroeder.import_file(db, None)
    marker.create_field(db, S, "3", "Mosen", rect(0, 0, 80, 600), confirm_overlap=True)  # 4.8 ha
    return db


def area(db):
    return db.scalar(select(Dyrkningsomraade))


def seed(db, afgroede="1", sort="Laureate", navn="", **kw):
    return saasaed.create(db, saasaed.parse_form(db, navn, afgroede, sort, "48", "95", **kw))


def sow(db, item, **detaljer):
    work = plan.PlannedWork(
        "saaning",
        date(2026, 4, 1),
        input_id=item.id,
        maengde_type="pr_ha",
        maengde=Decimal(150),
        detaljer=detaljer,
    )
    return plan.plan_work(db, S, [area(db).id], work, None)[0]


def choice(db):
    return db.scalar(select(Afgroedevalg))


# --- the seed ---


def test_a_seed_needs_a_code(farm):
    with pytest.raises(saasaed.SeedError, match="Vælg en afgrøde"):
        saasaed.parse_form(farm, "Blanding", "", "", "", "")


def test_a_seed_can_have_more_codes_and_one_is_the_default(farm):
    item = seed(farm, andre=["10", "", "1", "10"])
    assert item.afgroede_kode == BARLEY and item.andre_koder == [WINTER_BARLEY]
    assert item.er_efterafgroede is False
    assert "10" in saasaed.content_text(item)
    with pytest.raises(saasaed.SeedError, match="fra listen"):
        seed(farm, sort="X", andre=["999999"])
    plain = seed(farm, sort="Y")
    assert plain.andre_koder == []
    assert saasaed.content_text(plain) == "Sort Y · TKV 48 g · spireevne 95 %"


# --- the sowing ---


def test_crop_variety_and_code_come_from_the_seed(farm):
    task = sow(farm, seed(farm))
    d = farm.get(AktivitetSaaning, task.id)
    assert (d.afgroede_kode, d.sort) == (BARLEY, "Laureate")
    assert (choice(farm).hovedafgroede_kode, choice(farm).sort) == (BARLEY, "Laureate")


def test_another_of_the_seeds_codes_can_be_chosen_but_no_other(farm):
    item = seed(farm, andre=["10"])
    task = sow(farm, item, afgroede_kode=WINTER_BARLEY)
    assert farm.get(AktivitetSaaning, task.id).afgroede_kode == WINTER_BARLEY
    assert choice(farm).hovedafgroede_kode == WINTER_BARLEY
    with pytest.raises((plan.PlanError, aktiviteter.ActivityError), match="kode"):
        sow(farm, item, afgroede_kode=WHEAT)


def test_catch_crop_seed_keeps_the_main_crop(farm):
    striber.set_crop(farm, area(farm), striber.CropInput(WHEAT, "Informer", None, None))
    task = sow(farm, seed(farm, navn="Olieræddike", sort="", efterafgroede=True))
    c = choice(farm)
    assert (c.hovedafgroede_kode, c.sort) == (WHEAT, "Informer")
    assert c.efterafgroede == "Olieræddike"
    # the sowing itself still says what was sown
    assert farm.get(AktivitetSaaning, task.id).afgroede_kode == BARLEY


def test_catch_crop_seed_keeps_a_catch_crop_already_written(farm):
    striber.set_crop(farm, area(farm), striber.CropInput(WHEAT, None, "Gul sennep", None))
    sow(farm, seed(farm, navn="Olieræddike", sort="", efterafgroede=True))
    assert choice(farm).efterafgroede == "Gul sennep"


def test_catch_crop_seed_on_an_area_without_a_crop(farm):
    sow(farm, seed(farm, navn="Olieræddike", sort="", efterafgroede=True))
    assert choice(farm) is None


def test_copying_a_catch_crop_sowing_does_not_warn_about_the_crop(farm):
    marker.create_field(farm, S, "4", "Bakken", rect(200, 0, 80, 600), confirm_overlap=True)
    both = list(farm.scalars(select(Dyrkningsomraade).order_by(Dyrkningsomraade.navn)))
    for a in both:
        striber.set_crop(farm, a, striber.CropInput(WHEAT, None, None, None))
    catch = seed(farm, navn="Olieræddike", sort="", efterafgroede=True)
    main = seed(farm, navn="Vårbyg", sort="")
    for item in (catch, main):
        work = plan.PlannedWork(
            "saaning",
            date(2026, 8, 20),
            input_id=item.id,
            maengde_type="pr_ha",
            maengde=Decimal(12),
        )
        plan.plan_work(farm, S, [both[0].id], work, None)
    # the main crop's seed changed area 3; put it back
    striber.set_crop(farm, both[0], striber.CropInput(WHEAT, None, None, None))
    found = saesonplan.candidates(farm, S, both[0].id, [both[1].id])
    warned = {c.row.doser[0]["input_id"]: any("Sår" in w for w in c.advarsler) for c in found}
    assert warned == {catch.id: False, main.id: True}


# --- over the web ---


@pytest.fixture
def web(client, user, app_db):
    with Session(app_db) as db:
        setup(db)
        seed(db, andre=["10"])
        seed(db, navn="Olieræddike", sort="", efterafgroede=True)
        db.commit()
    login(client, user)
    client.headers["x-csrf-token"] = csrf_from(client.get("/maskiner"))
    return client


def test_lager_form_takes_codes_and_catch_crop(web, app_db):
    def post(**data):
        token = web.headers["x-csrf-token"]
        return web.post("/saasaed/typer", data={"csrf_token": token, **data})

    r = post(afgroede="", navn="Uden kode")
    assert r.status_code == 422 and "Vælg en afgrøde" in r.text
    r = post(afgroede="11", sort="Informer", andre=["10", ""], efterafgroede="1")
    assert r.status_code == 303
    with Session(app_db) as db:
        item = db.scalar(select(Input).where(Input.sort == "Informer"))
        assert item.andre_koder == [10] and item.er_efterafgroede is True


def test_seed_created_from_the_sowing_form_needs_no_stock(web, app_db):
    body = {"afgroede": "11", "sort": "Informer", "andre": ["10"], "efterafgroede": False}
    r = web.post("/api/saasaed", json=body)
    assert r.status_code == 200, r.text
    made = r.json()
    assert made["navn"].endswith("Informer") and made["koder"] == [11, 10]
    r = web.post("/api/saasaed", json=body)
    assert r.status_code == 422 and "findes allerede" in r.json()["detail"]
    assert web.post("/api/saasaed", json={"navn": "X"}).status_code == 422
    with Session(app_db) as db:
        assert db.scalar(select(AuditLog).where(AuditLog.handling == "input_oprettet")) is not None
        a = area(db).id
    r = web.post(
        f"/api/plan/{S}/arbejde",
        json={
            "omraader": [a],
            "type": "saaning",
            "dato": "2026-04-01",
            "input_id": made["id"],
            "dosis": "150",
            "maengde_type": "pr_ha",
        },
    )
    assert r.status_code == 200, r.text


# --- in the browser ---


@pytest.fixture
def open_page(browser, web):  # noqa: F811
    contexts = []

    def handle(route):
        req = route.request
        url = urlsplit(req.url)
        if url.hostname != "testserver":
            return route.abort()
        keep = ("content-type", "x-csrf-token", "accept")
        headers = {k: v for k, v in req.headers.items() if k in keep}
        path = url.path + (f"?{url.query}" if url.query else "")
        r = web.request(req.method, path, content=req.post_data_buffer, headers=headers)
        skip = ("content-length", "content-encoding", "set-cookie")
        out = {k: v for k, v in r.headers.items() if k not in skip}
        route.fulfill(status=r.status_code, headers=out, body=r.content)

    def _open(path, **context):
        ctx = browser.new_context(service_workers="block", **context)
        contexts.append(ctx)
        page = ctx.new_page()
        page.set_default_timeout(10_000)
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.route("**/*", handle)
        page.goto(f"https://testserver{path}")
        return page

    yield _open
    for ctx in contexts:
        ctx.close()


def sowing_form(open_page):
    page = open_page(f"/plan?saeson={S}", viewport={"width": 1200, "height": 900})
    page.wait_for_selector("#plankort[data-antal='1']")
    page.evaluate(
        "() => { const p = document.getElementById('plankort').plan;"
        " p.toggle([...p.areas.keys()][0]);"
        " document.querySelector('[data-koersel=saaning]').click(); }"
    )
    form = page.locator("#form-saaning")
    form.wait_for(state="visible")
    return page, form


def codes(page):
    return page.evaluate(
        "() => [...document.querySelector('#form-saaning [name=afgroede_kode]').options]"
        ".map((o) => o.value).filter(Boolean)"
    )


def field(page, name):
    return page.evaluate(
        "(n) => document.getElementById('form-saaning').elements[n].value",
        name,
    )


def pick(form, label, text):
    form.get_by_role("combobox", name=label).fill(text)
    form.get_by_role("option").first.click()


def test_the_sowing_form_offers_only_the_seeds_codes(open_page, app_db):
    page, form = sowing_form(open_page)
    assert codes(page) == []  # not the whole list
    pick(form, "Såsæd", "laureate")
    assert codes(page) == ["1", "10"]
    assert field(page, "afgroede_kode") == "1" and field(page, "sort") == "Laureate"
    pick(form, "Afgrøde", "10")
    form.locator("[name=dato]").fill(f"{S}-04-01")
    form.locator("[name=dosis]").fill("150")
    form.locator("[name=maengde_type][value=pr_ha]").check()
    form.locator("button[type=submit]").first.click()
    form.wait_for(state="hidden")
    with Session(app_db) as db:
        assert db.scalar(select(AktivitetSaaning)).afgroede_kode == WINTER_BARLEY
    assert page.errors == []


def test_the_sowing_form_requires_seed(open_page, app_db):
    page, form = sowing_form(open_page)
    form.locator("[name=dato]").fill(f"{S}-04-01")  # so only the seed is missing
    form.locator("[name=dosis]").fill("150")
    form.locator("button[type=submit]").first.click()
    page.wait_for_timeout(300)
    assert form.is_visible()
    assert form.evaluate("(f) => !f.elements.input_id.value")
    with Session(app_db) as db:
        assert db.scalar(select(AktivitetSaaning)) is None


def test_missing_seed_is_created_from_the_search_and_chosen(open_page, app_db):
    page, form = sowing_form(open_page)
    form.get_by_role("combobox", name="Såsæd").fill("informer")
    assert form.get_by_text("Ingen fundet").is_visible()
    form.get_by_role("listbox").locator("..").get_by_role("button", name="Ny såsæd").last.click()
    dialog = page.locator("dialog#ny-saasaed")
    dialog.wait_for(state="visible")
    dialog.get_by_role("combobox", name="Afgrøde").first.fill("11")
    dialog.get_by_role("option").first.click()
    dialog.locator("[name=sort]").fill("Informer")
    dialog.locator("button[type=submit]").click()
    dialog.wait_for(state="hidden")
    with Session(app_db) as db:
        item = db.scalar(select(Input).where(Input.sort == "Informer"))
        assert item.id not in inputs.used_ids(db)  # nothing in stock
        assert field(page, "input_id") == str(item.id)
    assert codes(page) == ["11"] and field(page, "sort") == "Informer"
    assert page.errors == []


def test_own_seed_comes_first_in_the_plan_crop_picker(open_page):
    page = open_page(f"/plan/bord?saeson={S}")  # PO 2026-12-13: crops are chosen on Afgrødeplan
    groups = page.evaluate(
        "() => [...document.querySelector('select[name^=kode_]').querySelectorAll('optgroup')]"
        ".map((g) => [g.label, g.children.length])"
    )
    assert groups[0] == ["Egen såsæd", 1]  # catch crop seed is not a main crop
    assert groups[1][0] == "Afgrøder" and groups[1][1] > 2  # the whole list is below
    # P16: the catch crops are a drop-down; the farm's own catch crop seed comes first
    first = "document.querySelector('select[name^=efter_] optgroup option').value"
    assert page.evaluate(first) == "Olieræddike"


def test_own_seed_in_the_season_plan_sets_code_and_variety(open_page, web, app_db):
    # PO 2026-12-13: on Afgrødeplan, saved with "Gem i planen"
    page = open_page(f"/plan/bord?saeson={S}", viewport={"width": 1200, "height": 900})
    box = page.get_by_role("combobox", name="Afgrøde på").first
    box.click()
    first = page.get_by_role("listbox").get_by_role("option").nth(1)  # after "–"
    assert "Laureate" in first.inner_text()
    first.click()
    page.wait_for_selector("#sidetal >> text=ikke gemt")
    assert page.input_value("input[name^=sort_]") == "Laureate"
    # this harness follows no redirects (see test_sidelayout): the browser's form is sent from here
    data = page.evaluate("[...new FormData(document.getElementById('bord'))]")
    r = web.post("/plan/bord", data=dict(data) | {"handling": "gem"}, follow_redirects=False)
    assert r.status_code == 303 and "Gemt%20i%20planen" in r.headers["location"]
    with Session(app_db) as db:
        c = choice(db)
        assert (c.hovedafgroede_kode, c.sort) == (BARLEY, "Laureate")
    assert page.errors == []
