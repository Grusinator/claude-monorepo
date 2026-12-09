"""S2: templates with a crop's work steps, and planning a template's steps on chosen areas."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from markregister import (
    afgroeder,
    aktiviteter,
    goedning,
    inputs,
    marker,
    maskiner,
    plan,
    saasaed,
    saesonplan,
    skabeloner,
    striber,
)
from markregister.models import (
    Aktivitet,
    AktivitetSproejtning,
    AuditLog,
    Dyrkningsomraade,
    Skabelon,
    SkabelonTrin,
)
from tests.geofixtures import rect
from tests.helpers import csrf_from, login
from tests.test_saaning_saasaed import open_page  # noqa: F401 - the fixture
from tests.test_soegeliste import browser  # noqa: F401 - the fixture

S = 2027
MAIZE, WHEAT = 5, 11
TODAY = date(2026, 12, 7)


def setup(db):
    afgroeder.import_file(db, None)
    for nr, x in (("3", 0), ("4", 100)):
        marker.create_field(db, S, nr, None, rect(x, 0, 80, 500), confirm_overlap=True)  # 4 ha
    ids = list(db.scalars(select(Dyrkningsomraade.id).order_by(Dyrkningsomraade.navn)))
    plan.set_crop(db, S, ids, striber.CropInput(MAIZE))
    return ids


@pytest.fixture
def areas(db):
    return setup(db)


def products(db):
    n = goedning.form_values("goedning", "27", "", "", "4")
    ns = inputs.create(db, inputs.parse_form("goedning", "NS 27-4", "kg", "", *n, ""))
    spray = inputs.create(db, inputs.parse_form("middel", "Middel A", "l", "1-23"))
    seed = saasaed.create(db, saasaed.parse_form(db, "", str(MAIZE), "Ambition", "", ""))
    return ns, spray, seed


def row(type_, fra, til, **kw):
    return {
        "type": type_,
        "fra": fra,
        "til": til,
        "aar": "hoest",
        "redskab": "",
        "input_id": "",
        "dosis": "",
        "note": "",
        **kw,
    }


def form(db, navn="Min majs", rows=None, kode=str(MAIZE), drift="konventionel"):
    rows = rows or [row("jordbearbejdning", "1/4", "20/4", redskab="slags:plov")]
    return skabeloner.parse_form(db, navn, kode, drift, "", rows)


def choice(type_, fra, til, **kw):
    return skabeloner.Choice(type_, fra, til, **kw)


def passes(db):
    return list(db.scalars(select(Aktivitet).order_by(Aktivitet.dato, Aktivitet.mark_id)))


# --- the templates ---


def test_standards_for_four_crops_in_both_forms(areas, db):
    # P10 changed the requirement: every crop profile now has templates (test_skabeloner_p10.py
    # also checks forms and periods). The first four crops are still here in both forms.
    std = skabeloner.STANDARD.values()
    assert {(t.afgroede_kode, t.dyrkningsform) for t in std} >= {
        (c, d) for c in (1, 11, 31, 5) for d in ("oekologisk", "konventionel")
    }
    for t in std:
        if t.afgroede_kode not in (1, 11, 31, 5):
            continue
        kinds = [s.type for s in t.trin]
        assert "saaning" in kinds and "hoest" in kinds
        assert set(kinds) <= set(plan.PLAN_TYPES)
        if t.dyrkningsform == "oekologisk":
            assert "sproejtning" not in kinds
        for s in t.trin:
            start, end = skabeloner.period(s, S)
            assert date(2026, 8, 1) <= start <= end <= date(2027, 10, 31), (t.navn, s)
    maize = skabeloner.STANDARD["majs-konventionel"]
    assert [s.type for s in maize.trin].count("sproejtning") == 3


def test_create_change_copy_and_delete(areas, db):
    t = skabeloner.create(db, form(db))
    assert [x.navn for x in skabeloner.own(db)] == ["Min majs"]
    rows = [row("hoest", "1/10", "31/10"), row("jordbearbejdning", "1/12", "15/1", aar="foer")]
    skabeloner.update(db, t.id, form(db, "Majs uden plov", rows))
    got = skabeloner.get(db, str(t.id))
    assert got.navn == "Majs uden plov"
    assert [s.type for s in got.trin] == ["jordbearbejdning", "hoest"]  # in the season's order
    assert skabeloner.period(got.trin[0], S) == (date(2026, 12, 1), date(2027, 1, 15))
    copy = skabeloner.copy(db, "majs-konventionel")
    assert copy.navn == "Majs, konventionel (kopi)"
    assert len(skabeloner.get(db, str(copy.id)).trin) == len(
        skabeloner.STANDARD["majs-konventionel"].trin
    )
    again = skabeloner.copy(db, "majs-konventionel")
    assert again.navn != copy.navn
    skabeloner.delete(db, t.id)
    assert db.get(Skabelon, t.id) is None
    assert not db.scalar(select(func.count()).where(SkabelonTrin.skabelon_id == t.id))


@pytest.mark.parametrize(
    ("kw", "message"),
    [
        ({"navn": " "}, "navn"),
        ({"kode": "99999"}, "afgrøde"),
        ({"drift": "x"}, "økologisk"),
        ({"rows": [row("", "", "")]}, "mindst ét"),
        ({"rows": [row("rumfart", "1/4", "2/4")]}, "arbejde"),
        ({"rows": [row("hoest", "31/2", "1/4")]}, "dag og måned"),
        ({"rows": [row("hoest", "", "1/4")]}, "dag og måned"),
        ({"rows": [row("hoest", "1/8", "1/9", dosis="5")]}, "vare"),
    ],
)
def test_a_template_is_checked(areas, db, kw, message):
    with pytest.raises(skabeloner.TemplateError, match=message):
        form(db, **kw)


def test_a_product_must_fit_the_work(areas, db):
    ns, spray, _ = products(db)
    with pytest.raises(skabeloner.TemplateError, match="kan ikke bruges"):
        form(db, rows=[row("sproejtning", "1/5", "9/5", input_id=str(ns.id), dosis="1")])
    f = form(db, rows=[row("sproejtning", "1/5", "9/5", input_id=str(spray.id), dosis="1,5")])
    assert f.trin[0].dosis_pr_ha == Decimal("1.5")


def test_a_template_survives_that_its_machine_and_product_are_removed(areas, db):
    ns, _, _ = products(db)
    m = maskiner.create(db, maskiner.parse_form("Bogballe", "goedningsspreder", "12"))
    r = row("goedskning", "1/4", "9/4", redskab=f"id:{m.id}", input_id=str(ns.id), dosis="200")
    t = skabeloner.create(db, form(db, rows=[r]))
    db.flush()
    maskiner.remove(db, m.id)
    inputs.remove(db, ns)
    db.expire_all()
    (p,) = skabeloner.propose(db, S, areas, str(t.id), TODAY)
    assert p.type == "goedskning" and not p.input_id


# --- proposing the steps for areas ---


def test_the_proposal_has_dates_the_farms_machine_and_seed(areas, db):
    _, _, seed = products(db)
    maskiner.add_standard(db, ["plov-4"])
    plough = maskiner.active(db)[0]
    ps = skabeloner.propose(db, S, areas, "majs-konventionel", TODAY)
    till = next(p for p in ps if p.type == "jordbearbejdning")
    assert till.redskab == f"id:{plough.id}" and till.fra.year == 2027 and till.valgt
    sow = next(p for p in ps if p.type == "saaning")
    assert sow.input_id == seed.id  # the farm's only maize seed
    assert all(p.valgt and not p.advarsler for p in ps)
    assert not passes(db)  # nothing is saved by looking


def test_work_already_there_or_a_past_period_is_not_ticked(areas, db):
    work = plan.PlannedWork("hoest", date(2027, 10, 10))
    plan.plan_work(db, S, areas[:1], work, None)
    ps = skabeloner.propose(db, S, areas, "majs-konventionel", TODAY)
    harvest = next(p for p in ps if p.type == "hoest")
    assert not harvest.valgt and "3 har allerede" in harvest.advarsler[0]
    assert [p.type for p in ps if not p.valgt] == ["hoest"]
    ps = skabeloner.propose(db, S, areas, "vinterhvede-konventionel", TODAY)
    sow = next(p for p in ps if p.type == "saaning")
    assert not sow.valgt and any("overstået" in a for a in sow.advarsler)


# --- planning the chosen steps ---


def test_each_chosen_step_becomes_a_planned_pass_per_field(areas, db):
    ns, spray, seed = products(db)
    maskiner.add_standard(db, ["plov-4"])
    plough = maskiner.active(db)[0]
    made = skabeloner.apply(
        db,
        S,
        areas,
        [
            choice(
                "jordbearbejdning", date(2027, 4, 1), date(2027, 4, 20), redskab=f"id:{plough.id}"
            ),
            choice("jordbearbejdning", date(2027, 4, 21), date(2027, 5, 1), redskab="slags:harve"),
            choice(
                "saaning", date(2027, 4, 25), date(2027, 5, 5), input_id=seed.id, dosis=Decimal(25)
            ),
            choice(
                "goedskning",
                date(2027, 4, 25),
                date(2027, 5, 5),
                input_id=ns.id,
                dosis=Decimal(300),
            ),
            choice(
                "sproejtning",
                date(2027, 5, 10),
                date(2027, 5, 20),
                input_id=spray.id,
                dosis=Decimal(1),
                note="Mod ukrudt",
            ),
            choice("vanding", date(2027, 7, 1), date(2027, 7, 20)),
        ],
        None,
    )
    assert len(made) == 12 and all(a.status == "planlagt" for a in made)
    first = passes(db)[0]
    assert (first.dato, first.dato_til) == (date(2027, 4, 1), date(2027, 4, 20))
    assert first.redskab_id == plough.id
    assert aktiviteter.detail_dict(db, first)["vender_jord"] is True
    sprayed = db.scalars(select(AktivitetSproejtning)).all()
    assert {s.formaal for s in sprayed} == {"Mod ukrudt"}
    plan.delete_planned(db, first.id)  # like any other planned pass


@pytest.mark.parametrize("type_", ["saaning", "goedskning", "sproejtning"])
def test_a_product_and_a_dose_are_required_and_nothing_is_half_saved(areas, db, type_):
    ns, spray, seed = products(db)
    item = {"saaning": seed, "goedskning": ns, "sproejtning": spray}[type_]
    good = choice("hoest", date(2027, 10, 1), date(2027, 10, 31))
    for kw in ({}, {"input_id": item.id}):
        with pytest.raises(plan.PlanError):
            skabeloner.apply(
                db, S, areas, [good, choice(type_, date(2027, 4, 1), date(2027, 4, 9), **kw)], None
            )
        assert not passes(db)


def test_no_step_or_a_backwards_period_is_refused(areas, db):
    with pytest.raises(plan.PlanError, match="mindst ét"):
        skabeloner.apply(db, S, areas, [], None)
    with pytest.raises(plan.PlanError, match="før"):
        skabeloner.apply(db, S, areas, [choice("hoest", date(2027, 9, 9), date(2027, 9, 1))], None)


def test_changing_a_template_leaves_planned_passes_alone(areas, db):
    t = skabeloner.create(db, form(db))
    (p,) = skabeloner.propose(db, S, areas, str(t.id), TODAY)
    skabeloner.apply(db, S, areas, [choice(p.type, p.fra, p.til, redskab=p.redskab)], None)
    before = [(a.id, a.dato, a.dato_til) for a in passes(db)]
    skabeloner.update(db, t.id, form(db, rows=[row("hoest", "1/9", "9/9")]))
    skabeloner.delete(db, t.id)
    assert [(a.id, a.dato, a.dato_til) for a in passes(db)] == before


# --- the period of a pass ---


def test_the_period_follows_changes_and_ends_when_the_work_is_done(areas, db):
    work = plan.PlannedWork("valsning", date(2026, 11, 1), dato_til=date(2026, 11, 20))
    (a,) = plan.plan_work(db, S, areas[:1], work, None)
    aktiviteter.edit_planned(db, a.id, aktiviteter.Revision(date(2026, 11, 10)))
    assert a.dato_til == date(2026, 11, 20)
    aktiviteter.edit_planned(db, a.id, aktiviteter.Revision(date(2026, 11, 25)))
    assert a.dato_til is None  # moved past the end
    aktiviteter.edit_planned(
        db, a.id, aktiviteter.Revision(date(2026, 11, 1), dato_til=date(2026, 11, 30))
    )
    assert a.dato_til == date(2026, 11, 30)
    with pytest.raises(aktiviteter.ActivityError, match="før"):
        aktiviteter.edit_planned(
            db, a.id, aktiviteter.Revision(date(2026, 11, 1), dato_til=date(2026, 10, 1))
        )
    aktiviteter.carry_out(db, a.id, aktiviteter.Revision(date(2026, 11, 5)), None)
    assert a.status == "udfoert" and a.dato_til is None
    with pytest.raises(IntegrityError):
        plan.plan_work(db, S, areas[:1], work, None)[0].status = "udfoert"
        db.flush()


def test_copied_passes_keep_the_length_of_the_period(areas, db):
    work = plan.PlannedWork("valsning", date(2027, 4, 1), dato_til=date(2027, 4, 11))
    (a,) = plan.plan_work(db, S, areas[:1], work, None)
    (b,) = saesonplan.copy(db, S, areas[0], areas[1:], [a.id], None)
    assert (b.dato, b.dato_til) == (a.dato, a.dato_til)


def test_sowing_needs_seed_on_the_server_too(areas, db):
    with pytest.raises(plan.PlanError, match="såning"):
        plan.plan_work(db, S, areas, plan.PlannedWork("saaning", date(2027, 4, 1)), None)


# --- the pages ---


@pytest.fixture
def web(client, user, app_db):
    with Session(app_db) as db:
        client.areas = setup(db)
        db.commit()
    login(client, user)
    client.token = csrf_from(client.get("/sessioner"))
    return client


def post(web, path, **data):
    return web.post(path, data={"csrf_token": web.token, **data})


def test_make_and_use_a_template_on_the_pages(web, app_db):
    page = web.get("/plan/skabeloner").text
    assert "Majs, konventionel" in page and "Majs, økologisk" in page and "skøn" in page
    assert 'href="/plan/skabeloner"' in web.get(f"/plan/saeson?saeson={S}").text
    steps = {
        k: [v] for k, v in row("jordbearbejdning", "1/4", "20/4", redskab="slags:plov").items()
    }
    data = {"navn": "Min majs", "afgroede": str(MAIZE), "dyrkningsform": "konventionel"}
    bad = post(web, "/plan/skabeloner/ny", **data, **{**steps, "fra": ["99/4"]})
    assert bad.status_code == 422 and "99/4" in bad.text and "Min majs" in bad.text
    assert post(web, "/plan/skabeloner/ny", **data, **steps).status_code == 303
    with Session(app_db) as db:
        tid = db.scalar(select(Skabelon.id))
    assert 'value="1/4"' in web.get(f"/plan/skabeloner/{tid}").text
    a, b = web.areas
    use = web.get(f"/plan/skabelon?aar={S}&omraade={a}&omraade={b}").text
    assert "Passer til afgrøden" in use and "Min majs" in use
    use = web.get(f"/plan/skabelon?aar={S}&omraade={a}&omraade={b}&skabelon={tid}").text
    assert 'value="2027-04-01"' in use and 'value="2027-04-20"' in use
    chosen = {
        "aar": S,
        "skabelon": tid,
        "omraade": [a, b],
        "valgt": ["0"],
        "type_0": "jordbearbejdning",
        "redskab_0": "slags:plov",
        "input_id_0": "",
        "dosis_0": "",
        "note_0": "",
    }
    bad = post(web, "/plan/skabelon", **chosen, fra_0="2027-04-09", til_0="2027-04-02")
    assert bad.status_code == 422 and 'value="2027-04-09"' in bad.text  # what was typed is kept
    r = post(web, "/plan/skabelon", **chosen, fra_0="2027-04-02", til_0="2027-04-09")
    assert r.status_code == 303
    with Session(app_db) as db:
        assert len(passes(db)) == 2
        assert db.scalar(select(AuditLog).where(AuditLog.handling == "skabelon_brugt"))
    season = web.get(f"/plan/saeson?saeson={S}").text
    assert "02.04–09.04.2027" in season
    assert post(web, f"/plan/skabeloner/{tid}/slet").status_code == 303
    assert "Min majs" not in web.get("/plan/skabeloner").text


def test_steps_are_added_and_removed_in_the_form(open_page, app_db):  # noqa: F811
    page = open_page("/plan/skabeloner/ny", viewport={"width": 390, "height": 800})
    page.get_by_label("Navn").fill("Kort majs")
    crop = page.get_by_role("combobox", name="Afgrøde")
    crop.fill(str(MAIZE))
    page.get_by_role("listbox").get_by_role("option").first.click()
    for type_, day in (("hoest", "1/10"), ("valsning", "1/5"), ("andet", "1/6")):
        if type_ != "hoest":
            page.get_by_role("button", name="Tilføj trin").click()
        step = page.locator("#trinliste .trin").last
        step.locator("[name=type]").select_option(type_)
        step.locator("[name=fra]").fill(day)
        step.locator("[name=til]").fill(day)
    page.get_by_role("button", name="Fjern trin").last.click()
    assert not page.evaluate("document.documentElement.scrollWidth > window.innerWidth")
    page.get_by_role("button", name="Gem skabelon").click()
    page.wait_for_load_state()
    assert not page.errors
    with Session(app_db) as db:
        (t,) = skabeloner.own(db)
    assert t.afgroede_kode == MAIZE and [s.type for s in t.trin] == ["valsning", "hoest"]


def test_another_areas_crop_is_pointed_out(web):
    a, _ = web.areas
    page = web.get(f"/plan/skabelon?aar={S}&omraade={a}&skabelon=vinterhvede-oekologisk").text
    assert "Majs til modenhed" in page and "skabelonen er til Vinterhvede" in page


def test_a_standard_is_copied_not_changed(web, app_db):
    assert web.get("/plan/skabeloner/majs-konventionel").status_code == 404
    r = post(web, "/plan/skabeloner/majs-konventionel/kopier")
    assert r.status_code == 303 and r.headers["location"].startswith("/plan/skabeloner/")
    assert "(kopi)" in web.get(r.headers["location"]).text


def test_the_period_is_changed_on_the_plan_page(web, app_db):
    body = {
        "type": "valsning",
        "omraader": web.areas[:1],
        "dato": "2027-04-01",
        "dato_til": "2027-04-09",
    }
    head = {"x-csrf-token": web.token}
    assert web.post(f"/api/plan/{S}/arbejde", json=body, headers=head).status_code == 200
    with Session(app_db) as db:
        (a,) = passes(db)
    assert web.get(f"/api/plan/arbejde/{a.id}").json()["dato_til"] == "2027-04-09"
    assert "01.04–09.04.2027" in web.get(f"/plan?aar={S}").text
    body = {"dato": "2027-04-01", "dato_til": ""}
    assert web.post(f"/api/plan/arbejde/{a.id}/ret", json=body, headers=head).status_code == 200
    with Session(app_db) as db:
        assert passes(db)[0].dato_til is None


def test_the_period_is_on_the_printed_plan_and_the_field_page(client, user, app_db):
    with Session(app_db) as db:
        areas = setup(db)
        work = plan.PlannedWork("valsning", date(S, 4, 1), dato_til=date(S, 4, 20))
        (a,) = plan.plan_work(db, S, areas[:1], work, None)
        mark_id = a.mark_id
        db.commit()
    login(client, user)
    for path in (f"/bedrift/udskrift?saeson={S}", f"/marker/{mark_id}?saeson={S}&fane=koersler"):
        assert f"01.04–20.04.{S}" in client.get(path).text, path
