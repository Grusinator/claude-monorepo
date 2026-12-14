"""U6: long lists of crops, seed, fertiliser and products can be searched by typing.

The script (static/soegeliste.js) is tested in a real browser on a small page of its own; the
templates are checked for marking every long list.
"""

import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from markregister import goedning, inputs, marker
from tests.geofixtures import rect
from tests.helpers import login

WEB = Path(__file__).resolve().parents[1] / "src" / "markregister" / "web"
SCRIPT = WEB / "static" / "soegeliste.js"
CSS = WEB / "static" / "app.css"

PAGE = """
<!doctype html><html lang="da"><head><meta name="viewport" content="width=device-width"></head>
<body><form id="f" class="form">
<label>Afgrøde <select name="kode" required data-soeg="kode">
  <option value="">– ingen –</option>
  <optgroup label="Brugt før"><option value="11">Vinterhvede</option></optgroup>
  <optgroup label="Korn"><option value="1">Vårbyg</option><option value="10">Vinterbyg</option>
    <option value="11">Vinterhvede</option><option value="101">Majs</option></optgroup>
</select></label>
<label>Såsæd <select name="input_id" data-soeg>
  <option value="7" data-ord="Vårbyg Laureate" data-kode="1">Maltbyg · 200 kg på lager</option>
  <option value="8" data-ord="Majs" data-kode="101">Foder 10 · 0 kg på lager</option>
</select></label>
<button id="gem">Gem</button></form>
<script>
  window.log = [];
  const f = document.getElementById("f");
  for (const t of ["input", "change"])
    f.addEventListener(t, (e) => window.log.push(t + ":" + e.target.name + "=" + e.target.value));
  f.addEventListener("submit", (e) => { e.preventDefault(); window.log.push("submit"); });
</script></body></html>
"""


@pytest.fixture(scope="module")
def browser():
    api = pytest.importorskip("playwright.sync_api")
    with api.sync_playwright() as p:
        try:
            b = p.chromium.launch(channel="msedge")
        except api.Error as e:
            pytest.skip(f"no browser: {e}")
        yield b
        b.close()


def load(browser, with_script=True, **context):
    ctx = browser.new_context(**context)
    page = ctx.new_page()
    page.set_content(PAGE)
    page.add_style_tag(path=str(CSS))
    if with_script:
        page.add_script_tag(path=str(SCRIPT))
    return page


@pytest.fixture
def page(browser):
    p = load(browser, viewport={"width": 1200, "height": 800})
    yield p
    p.context.close()


def crop(page):
    return page.get_by_role("combobox", name="Afgrøde")


def shown(page):
    return page.get_by_role("option").all_inner_texts()


def value(page, name="kode"):
    return page.evaluate("(n) => document.getElementById('f').elements[n].value", name)


def test_part_of_the_name_in_any_order_and_case(page):
    crop(page).click()
    assert shown(page)[:2] == ["– ingen –", "Vinterhvede"]  # used crops first, and only once
    assert len(shown(page)) == 5
    crop(page).fill("BYG")
    assert shown(page) == ["Vårbyg", "Vinterbyg"]
    crop(page).fill("byg vinter")
    assert shown(page) == ["Vinterbyg"]


def test_a_code_finds_the_one_crop(page):
    crop(page).fill("1")
    assert shown(page) == ["Vårbyg"]  # not 10, 11 and 101
    crop(page).fill("101")
    assert shown(page) == ["Majs"]
    seed = page.get_by_role("combobox", name="Såsæd")
    seed.fill("laureate")
    assert shown(page) == ["Maltbyg · 200 kg på lager"]
    seed.fill("101")
    assert shown(page) == ["Foder 10 · 0 kg på lager"]


def test_choose_with_the_mouse(page):
    crop(page).fill("byg")
    page.get_by_role("option", name="Vinterbyg").click()
    assert value(page) == "10" and crop(page).input_value() == "Vinterbyg"
    assert page.get_by_role("listbox").count() == 0
    # the form hears the select only, not each key press
    assert page.evaluate("window.log") == ["input:kode=10", "change:kode=10"]


def test_choose_with_the_keyboard(page):
    crop(page).fill("byg")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    assert value(page) == "10"
    assert "submit" not in page.evaluate("window.log")


def test_other_text_keeps_the_old_choice(page):
    crop(page).fill("hvede")
    page.keyboard.press("Enter")
    crop(page).fill("noget andet")
    assert page.get_by_text("Ingen fundet").is_visible() and shown(page) == []
    page.keyboard.press("Enter")
    page.keyboard.press("Tab")
    assert value(page) == "11" and crop(page).input_value() == "Vinterhvede"
    crop(page).fill("byg")
    page.keyboard.press("Escape")
    assert value(page) == "11" and crop(page).input_value() == "Vinterhvede"


def test_a_required_list_must_be_chosen_and_can_be_emptied(page):
    page.locator("#gem").click()
    assert "submit" not in page.evaluate("window.log")
    crop(page).fill("majs")
    page.keyboard.press("Enter")
    page.locator("#gem").click()
    assert "submit" in page.evaluate("window.log")
    crop(page).click()
    page.get_by_role("option", name="– ingen –").click()
    assert value(page) == "" and crop(page).input_value() == ""


def test_the_field_follows_when_a_script_changes_the_select(page):
    page.evaluate("document.querySelector('[name=kode]').value = '10'")
    assert crop(page).input_value() == "Vinterbyg"
    page.evaluate("document.getElementById('f').reset()")
    page.wait_for_function("document.querySelector('[role=combobox]').value === ''")
    page.evaluate(
        "() => { const s = document.querySelector('[name=kode]');"
        " s.innerHTML = '<option value=\"5\">Havre</option>'; s.disabled = true; }"
    )
    page.wait_for_function("document.querySelector('[role=combobox]').value === 'Havre'")
    assert crop(page).is_disabled()


def test_choose_with_a_finger_on_a_phone(browser):
    p = load(browser, viewport={"width": 375, "height": 667}, has_touch=True, is_mobile=True)
    crop(p).tap()
    box = p.get_by_role("listbox").bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= 375
    assert box["y"] >= 0 and box["y"] + box["height"] <= 667
    assert p.get_by_role("option").first.bounding_box()["height"] >= 44  # big enough for a finger
    p.get_by_role("option", name="Vårbyg").tap()
    assert value(p) == "1" and p.get_by_role("listbox").count() == 0
    p.context.close()


def test_without_the_script_it_is_an_ordinary_list(browser):
    p = load(browser, with_script=False)
    p.locator("[name=kode]").select_option("10")
    assert p.locator("[name=kode]").is_visible() and value(p) == "10"
    p.context.close()


# --- the pages ---


@pytest.mark.parametrize(
    ("template", "names"),
    [
        ("plan.html", {"afgroede_kode", "input_id"}),  # PO 2026-12-13: crops on Afgrødeplan
        ("bord.html", {"kode_{{ r.id }}", "valgt-afgroede"}),
        ("lager.html", {"afgroede", "input_id", "standard"}),
        ("priser.html", {"afgroede"}),
        ("udbytte.html", {"afgroede"}),
        ("scenarie.html", {"omr_{{ f.id }}"}),
        ("marker_side.html", {"kode"}),
    ],
)
def test_every_long_list_can_be_searched(template, names):
    html = (WEB / "templates" / template).read_text(encoding="utf-8")
    crops = {
        "afgroede_kode",
        "kode",
        "afgroede",
        "omr_{{ f.id }}",
        "kode_{{ r.id }}",
        "valgt-afgroede",
    }
    found = set()
    for tag in re.findall(r"<select\b[^>]*>", html):
        name = re.search(r'(?:name|data-field|id)="([^"]+)"', tag).group(1)
        if name in names:
            found.add(name)
            assert "data-soeg" in tag, tag
            assert ('data-soeg="kode"' in tag) == (name in crops), tag
    assert found == names


def test_inputs_in_use_come_first(client, user, app_db):
    with Session(app_db) as db:
        marker.create_field(db, 2027, "1", None, rect(0, 0, 100, 100))  # /plan needs a field
        n = goedning.form_values("goedning", "27", "", "", "4")
        for name in ("A-gødning", "B-gødning"):
            inputs.create(db, inputs.parse_form("goedning", name, "kg", "", *n, ""))
        b = next(i for i in inputs.active(db) if i.navn == "B-gødning")
        assert inputs.used_ids(db) == set()
        goedning.register(db, b.id, date(2026, 3, 1), "koeb", Decimal(100), None, None)
        assert inputs.used_ids(db) == {b.id}
        db.commit()
    login(client, user)
    for path in ("/lager", "/plan"):
        html = client.get(path).text
        assert "/static/soegeliste.js" in html
    html = client.get("/lager").text
    dialog = html.split('id="lager-goedning"')[1].split("</dialog>")[0]
    used, rest = dialog.split('<optgroup label="Øvrige">')
    assert '<optgroup label="I brug">' in used
    assert "B-gødning" in used and "A-gødning" in rest and "B-gødning" not in rest
