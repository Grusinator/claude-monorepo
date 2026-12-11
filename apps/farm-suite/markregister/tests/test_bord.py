"""P10 part 4: the planning board. Changes per field (crop, catch crop, irrigation, kg N) are worked
out at once as + and - against the saved plan; crops are swapped between fields; the optimiser's
suggestions come as single changes; a field's nitrogen curve with a slider; hours and costs apart.
Nothing changes the plan until the board is saved."""

from decimal import Decimal as D

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import bord, marker, markplan, maskiner, plan, striber
from markregister.markplan import Choice
from markregister.models import Dyrkningsomraade, MarkFakta, MarkVersion
from tests.geofixtures import rect
from tests.helpers import csrf_from, login
from tests.test_optimering import RAPE, field
from tests.test_saaning_saasaed import open_page  # noqa: F401 - the fixture
from tests.test_soegeliste import browser  # noqa: F401 - the fixture

WHEAT, FALLOW = 11, 310


def second_field(db, kode=WHEAT):
    v = marker.create_field(db, 2027, "2", "Bakken", rect(300, 0, 100, 400), confirm_overlap=True)
    area = db.scalar(select(Dyrkningsomraade.id).where(Dyrkningsomraade.mark_version_id == v.id))
    plan.set_crop(db, 2027, [area], striber.CropInput(kode, None))
    db.add(MarkFakta(mark_version_id=v.id, dominerende_jb=4, jb_kilde="test", historik=RAPE))
    db.flush()
    return v


@pytest.fixture
def two(db):
    return field(db), second_field(db)


def test_a_change_is_shown_against_the_saved_plan(db, two):
    a, b = two
    before = markplan.plan_choices(db, 2027)
    board = bord.compute(db, 2027, {b.mark_id: Choice(FALLOW)})
    row = board.row(b.mark_id)
    assert row.kladde.afgroede_kode == FALLOW and row.plan.afgroede_kode == WHEAT
    assert row.aendret and row.delta_db_kr < 0  # fallow earns less than wheat
    assert not board.row(a.mark_id).aendret and board.row(a.mark_id).delta_db_kr == 0
    assert board.delta_db_kr == row.delta_db_kr
    assert board.delta_udledning_kg == row.kladde.udledning_kg - row.plan.udledning_kg
    assert markplan.plan_choices(db, 2027) == before  # nothing saved by looking


def test_kg_n_moves_the_yield_along_the_curve(db, two):
    _, b = two
    norm = bord.compute(db, 2027, {}).row(b.mark_id).kladde
    none = bord.compute(db, 2027, {}, {b.mark_id: D(0)}).row(b.mark_id).kladde
    much = bord.compute(db, 2027, {}, {b.mark_id: D(400)}).row(b.mark_id).kladde
    assert none.n_kg_ha == 0 and none.udbytte_t_ha < norm.udbytte_t_ha
    assert much.n_kg_ha == 400 and much.omkostning_kr > norm.omkostning_kr
    plateau = bord.compute(db, 2027, {}, {b.mark_id: D(500)}).row(b.mark_id).kladde
    assert plateau.udbytte_t_ha == much.udbytte_t_ha  # flat after the plateau
    panel = bord.curve_panel(db, 2027, b.mark_id, D(120))
    assert "<svg" in panel.svg and panel.norm_kg_ha > 0 and panel.optimum_kg_ha > 0
    assert panel.valgt_kg_ha == 120


def test_crops_are_swapped_between_two_fields(db, two):
    a, b = two
    draft = bord.draft(db, 2027, {a.mark_id: Choice(1, True, False)})
    swapped = bord.swap(draft, a.mark_id, b.mark_id)
    assert swapped[a.mark_id].kode == WHEAT and swapped[b.mark_id].kode == 1
    assert swapped[a.mark_id].vandes  # irrigation and catch crop stay with the field


def test_the_optimiser_comes_as_single_changes(db, no_assumed_figures):
    v = field(db)
    changes = bord.suggestions(db, 2027, bord.draft(db, 2027, {}), D(100))
    assert [(c.mark_id, c.til) for c in changes] == [(v.mark_id, Choice(1, False, True))]
    assert "efterafgrøde" in changes[0].tekst and changes[0].delta_udledning_kg < 0
    taken = bord.draft(db, 2027, {v.mark_id: changes[0].til})
    assert bord.suggestions(db, 2027, taken, D(100)) == []  # nothing left to suggest
    with pytest.raises(bord.NoSolution, match="Intet er ændret"):
        bord.suggestions(db, 2027, taken, D(10))  # no plan under 10 kg


def test_hours_and_costs_are_kept_apart(db, two):
    _, b = two
    work = bord.work(db, 2027, bord.draft(db, 2027, {}))
    assert work.timer > 0 and work.diesel_l > 0 and work.diesel_kr > 0
    assert work.maskinstation_kr == 0 and work.foreslaaet  # no machines: proposed figures
    assert sum(work.timer_pr_maaned.values()) == work.timer
    assert 8 in work.timer_pr_maaned  # the harvest
    maskiner.create(db, maskiner.parse_form("Mejetærsker", "mejetaersker", *[""] * 8, "1100"))
    hired = bord.work(db, 2027, bord.draft(db, 2027, {}))
    assert hired.maskinstation_kr == D(1100) * (D(4) + D(4))  # both fields, 4 ha each
    assert hired.timer < work.timer and hired.diesel_l < work.diesel_l


def test_saving_the_board_changes_the_plan(db, two):
    a, b = two
    made = bord.save(db, 2027, {b.mark_id: Choice(FALLOW), a.mark_id: Choice(1, False, True)},
                     {a.mark_id: D(90)})  # fmt: skip
    assert made and markplan.plan_choices(db, 2027)[b.mark_id].kode == FALLOW
    va = db.scalar(select(MarkVersion).where(MarkVersion.mark_id == a.mark_id))
    assert va.efterafgroede and va.planlagt_n_kg_ha == 90
    again = bord.compute(db, 2027, {})
    assert again.delta_db_kr == 0 and again.row(a.mark_id).kladde.n_kg_ha == 90


def test_the_board_page(client, user, app_db):
    with Session(app_db) as db:
        a, b = field(db), second_field(db)
        ids = a.mark_id, b.mark_id
        db.commit()
    login(client, user)
    page = client.get("/plan/bord?saeson=2027")
    assert page.status_code == 200 and "Planlægningsbord" in page.text
    assert f'name="kode_{ids[1]}"' in page.text and f'name="n_{ids[1]}"' in page.text
    assert 'type="range"' in page.text and "<svg" in page.text
    assert "Timer i alt" in page.text and "Maskinstation" in page.text
    data = {"csrf_token": csrf_from(page), "saeson": "2027", f"kode_{ids[0]}": "1",
            f"kode_{ids[1]}": str(WHEAT), "byt_a": str(ids[0]), "byt_b": str(ids[1]),
            "handling": "byt"}  # fmt: skip
    r = client.post("/plan/bord", data=data)
    assert r.status_code == 200 and "ikke gemt" in r.text
    assert f'data-mark="{ids[0]}" data-kode="{WHEAT}"' in r.text  # swapped, not saved
    data.update({f"kode_{ids[0]}": str(WHEAT), f"kode_{ids[1]}": "1", "handling": "gem"})
    r = client.post("/plan/bord", data=data, follow_redirects=False)
    assert r.status_code == 303
    with Session(app_db) as db:
        assert markplan.plan_choices(db, 2027)[ids[0]].kode == WHEAT


@pytest.fixture
def web(client, user, app_db):
    """Two fields, logged in (open_page uses it)."""
    with Session(app_db) as db:
        a, b = field(db), second_field(db)
        client.ids = a.mark_id, b.mark_id
        db.commit()
    login(client, user)
    client.headers["x-csrf-token"] = csrf_from(client.get("/plan/bord?saeson=2027"))
    return client


def test_the_board_in_the_browser(open_page, web, app_db):  # noqa: F811
    ids = web.ids
    page = open_page("/plan/bord?saeson=2027", viewport={"width": 390, "height": 800})
    assert not page.evaluate("document.documentElement.scrollWidth > window.innerWidth")
    page.locator(f'tr[data-mark="{ids[1]}"] + tr.panelrow summary').click()
    slider = page.locator(f'input[name="n_{ids[1]}"]')
    slider.evaluate("e => { e.value = 0; e.dispatchEvent(new Event('input')); "
                    "e.dispatchEvent(new Event('change')); }")  # fmt: skip
    page.wait_for_selector("text=ikke gemt")
    assert page.locator(f'tr[data-mark="{ids[1]}"]').get_attribute("class") == "aendret"
    page.select_option("select[name=byt_a]", str(ids[0]))
    page.select_option("select[name=byt_b]", str(ids[1]))
    page.click("button[value=byt]")
    page.wait_for_selector(f'tr[data-mark="{ids[0]}"][data-kode="{WHEAT}"]')
    assert not page.errors
    with Session(app_db) as db:
        assert markplan.plan_choices(db, 2027)[ids[0]].kode == 1  # still not saved


def test_irrigation_and_the_lock_are_set_on_the_board(client, user, app_db):
    """P10 (PO 2026-12-10): Markplan leaves the menu; can be irrigated, mm and the lock move here.
    They count for the board's suggestions at once and are kept only when the board is saved."""
    with Session(app_db) as db:
        a, b = field(db), second_field(db)
        ids = a.mark_id, b.mark_id
        db.commit()
    login(client, user)
    page = client.get("/plan/bord?saeson=2027")
    for name in (f"kan_{ids[0]}", f"mm_{ids[0]}", f"laas_{ids[0]}"):
        assert f'name="{name}"' in page.text
    base = {"csrf_token": csrf_from(page), "saeson": "2027", f"kode_{ids[0]}": "1",
            f"kode_{ids[1]}": str(WHEAT)}  # fmt: skip
    facts = {f"kan_{ids[0]}": "1", f"mm_{ids[0]}": "80", f"laas_{ids[1]}": "ja"}
    r = client.post("/plan/bord", data={**base, **facts, "handling": "regn"})
    assert r.status_code == 200 and f'name="vandes_{ids[0]}"' in r.text  # can be irrigated now
    with Session(app_db) as db:  # not saved by looking
        v = db.scalar(select(MarkVersion).where(MarkVersion.mark_id == ids[0]))
        assert not v.mark.kan_vandes and v.vanding_mm is None
    bad = client.post("/plan/bord", data={**base, f"mm_{ids[0]}": "900", "handling": "gem"})
    assert bad.status_code == 422 and "mellem 0 og 500 mm" in bad.text
    r = client.post("/plan/bord", data={**base, **facts, "handling": "gem"}, follow_redirects=False)
    assert r.status_code == 303
    with Session(app_db) as db:
        va = db.scalar(select(MarkVersion).where(MarkVersion.mark_id == ids[0]))
        vb = db.scalar(select(MarkVersion).where(MarkVersion.mark_id == ids[1]))
        assert va.mark.kan_vandes and va.vanding_mm == 80 and vb.laast is True


def test_a_lock_set_on_the_board_holds_for_its_suggestions(db, no_assumed_figures):
    v = field(db)
    bord.apply_facts(db, 2027, {v.mark_id: bord.Fact(False, None, True)})
    assert bord.suggestions(db, 2027, bord.draft(db, 2027, {}), D(1000)) == []  # locked: kept
