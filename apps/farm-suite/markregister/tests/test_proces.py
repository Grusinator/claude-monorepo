"""P10 part 5: planning as five steps on one page. Each step is "klar" or says what is missing;
a change in an earlier step marks later approved steps "skal tjekkes igen" and deletes nothing.
Step 4 makes each field's passes from its crop's template with the chosen kg N."""

from decimal import Decimal as D
from urllib.parse import unquote

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import markplan, proces
from markregister.models import Aktivitet, AktivitetInput, MarkFakta, MarkVersion
from tests.helpers import csrf_from, login
from tests.test_goedning import fertiliser
from tests.test_optimering import field

NAMES = ["Marker", "Markfakta", "Afgrøder og kvælstof", "Markplan pr. mark", "Behov og udskrift"]


def by_no(steps):
    return {s.nr: s for s in steps}


def test_the_five_steps_say_ready_or_what_is_missing(db):
    empty = proces.steps(db, 2027)
    assert [s.navn for s in empty] == NAMES
    assert empty[0].mangler == ["Ingen marker i 2027."] and empty[0].tilstand == "mangler"
    v = field(db)
    s = by_no(proces.steps(db, 2027))
    assert s[1].tilstand == "klar" and s[2].tilstand == "klar" and s[3].tilstand == "klar"
    assert s[4].mangler == ["Mark 1: ingen kørsler."] and s[5].tilstand == "mangler"
    db.get(MarkFakta, v.id).dominerende_jb = None
    s = by_no(proces.steps(db, 2027))
    assert s[2].mangler == ["Mark 1: jordtype (bruger middelmarken)."]


def test_a_change_in_an_earlier_step_marks_later_steps(db):
    v = field(db)
    for nr in (1, 2, 3):
        proces.approve(db, 2027, nr, None)
    s = by_no(proces.steps(db, 2027))
    assert [s[n].tilstand for n in (1, 2, 3)] == ["godkendt"] * 3
    before = markplan.plan_choices(db, 2027)
    db.get(MarkFakta, v.id).dominerende_jb = 4  # step 2 changes
    db.flush()
    s = by_no(proces.steps(db, 2027))
    assert s[1].tilstand == "godkendt"
    assert s[2].tilstand == "skal tjekkes igen" and s[3].tilstand == "skal tjekkes igen"
    assert markplan.plan_choices(db, 2027) == before  # nothing deleted
    proces.approve(db, 2027, 3, None)
    assert by_no(proces.steps(db, 2027))[3].tilstand == "godkendt"


def test_the_field_plan_is_made_from_the_templates_with_the_chosen_n(db):
    v = field(db)
    v.planlagt_n_kg_ha = D(90)
    npk = fertiliser(db, "NS 27", n="27")
    made = proces.make_field_plan(db, 2027, {}, npk.id, None)
    passes = db.scalars(select(Aktivitet).where(Aktivitet.mark_id == v.mark_id)).all()
    kinds = [a.type for a in passes]
    assert "goedskning" in kinds and "hoest" in kinds
    assert "vanding" not in kinds  # the field cannot be irrigated
    assert "saaning" not in kinds and "Mark 1: såning mangler udsæd." in made.mangler
    fert = next(a for a in passes if a.type == "goedskning")
    dose = db.scalar(select(AktivitetInput.dosis_pr_ha).where(
        AktivitetInput.aktivitet_id == fert.id))  # fmt: skip
    assert round(dose * D("0.27")) == 90  # kg N per ha as chosen on the board
    assert made.koersler == len(passes)
    again = proces.make_field_plan(db, 2027, {}, npk.id, None)
    assert again.koersler == 0  # what is there is not made twice
    s = by_no(proces.steps(db, 2027))
    assert s[4].tilstand == "klar" and s[5].tilstand == "klar"


def test_irrigation_only_where_the_field_can_be_irrigated(db):
    v = field(db)
    db.scalar(select(MarkVersion).where(MarkVersion.id == v.id)).mark.kan_vandes = True
    proces.make_field_plan(db, 2027, {}, None, None)
    kinds = db.scalars(select(Aktivitet.type).where(Aktivitet.mark_id == v.mark_id)).all()
    assert "vanding" in kinds


def test_the_steps_page(client, user, app_db):
    with Session(app_db) as db:
        v = field(db)
        mark_id = v.mark_id
        db.commit()
    login(client, user)
    page = client.get("/plan/trin?saeson=2027")
    assert page.status_code == 200 and "Plan 2027" in page.text
    assert all(n in page.text for n in NAMES) and "ingen kørsler" in page.text
    assert (
        f'name="skabelon_{mark_id}"' in page.text and 'href="/plan/bord?saeson=2027"' in page.text
    )
    token = csrf_from(page)
    data = {"csrf_token": token, "saeson": "2027", "handling": "godkend:3"}
    r = client.post("/plan/trin", data=data, follow_redirects=False)
    assert r.status_code == 303
    r = client.post("/plan/trin", data={"csrf_token": token, "saeson": "2027", "handling": "lav",
                                        "goedning": ""}, follow_redirects=False)  # fmt: skip
    assert r.status_code == 303 and "kørsler" in unquote(r.headers["location"])
    page = client.get("/plan/trin?saeson=2027").text
    assert "godkendt" in page and "ingen kørsler" not in page
