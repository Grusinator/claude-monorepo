"""P10 part 5: what the plan still misses, and each area's passes made from its crop's template
with the chosen kg N.

PO 2026-12-13 (UI approved): the Oversigt page with five steps to approve is gone; what is missing
is shown on Afgrødeplan and Driftsplan, and the passes are made from Driftsplan."""

from decimal import Decimal as D
from urllib.parse import unquote

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import proces
from markregister.models import Aktivitet, AktivitetInput, Dyrkningsomraade, MarkFakta, MarkVersion
from tests.helpers import area_of, csrf_from, login
from tests.test_goedning import fertiliser
from tests.test_optimering import field


def test_what_the_plan_misses(db):
    empty = proces.missing(db, 2027)
    assert empty[1] == ["Ingen marker i 2027."] and empty[5]
    v = field(db)
    m = proces.missing(db, 2027)
    assert m[1] == [] and m[2] == [] and m[3] == []
    assert m[4] == ["Markgrænse 1: ingen kørsler."] and m[5]
    db.get(MarkFakta, v.id).dominerende_jb = None
    assert proces.missing(db, 2027)[2] == ["Markgrænse 1: jordtype (bruger middelmarken)."]


def test_the_field_plan_is_made_from_the_templates_with_the_chosen_n(db):
    v = field(db)
    db.get(Dyrkningsomraade, area_of(db, v)).planlagt_n_kg_ha = D(90)  # per area (PO 2026-12-13)
    npk = fertiliser(db, "NS 27", n="27")
    made = proces.make_field_plan(db, 2027, {}, npk.id, None)
    passes = db.scalars(select(Aktivitet).where(Aktivitet.mark_id == v.mark_id)).all()
    kinds = [a.type for a in passes]
    assert "goedskning" in kinds and "hoest" in kinds
    assert "vanding" not in kinds  # the field cannot be irrigated
    assert "saaning" not in kinds and "Område 1: såning mangler udsæd." in made.mangler  # per area
    fert = next(a for a in passes if a.type == "goedskning")
    dose = db.scalar(select(AktivitetInput.dosis_pr_ha).where(
        AktivitetInput.aktivitet_id == fert.id))  # fmt: skip
    assert round(dose * D("0.27")) == 90  # kg N per ha as chosen on the board
    assert made.koersler == len(passes)
    again = proces.make_field_plan(db, 2027, {}, npk.id, None)
    assert again.koersler == 0  # what is there is not made twice
    m = proces.missing(db, 2027)
    assert m[4] == [] and m[5] == []


def test_irrigation_only_where_the_field_can_be_irrigated(db):
    v = field(db)
    db.scalar(select(MarkVersion).where(MarkVersion.id == v.id)).mark.kan_vandes = True
    # P17: irrigation comes from the irrigation plan: only areas irrigated on Afgrødeplan
    proces.make_field_plan(db, 2027, {}, None, None)
    kinds = db.scalars(select(Aktivitet.type).where(Aktivitet.mark_id == v.mark_id)).all()
    assert "vanding" not in kinds
    db.get(Dyrkningsomraade, area_of(db, v)).vandes = True
    proces.make_field_plan(db, 2027, {}, None, None)
    kinds = db.scalars(select(Aktivitet.type).where(Aktivitet.mark_id == v.mark_id)).all()
    assert "vanding" in kinds


def test_passes_from_the_templates_on_driftsplan(client, user, app_db):
    with Session(app_db) as db:
        area = area_of(db, field(db))
        db.commit()
    login(client, user)
    page = client.get("/plan?aar=2027")
    assert f'name="skabelon_{area}"' in page.text and "ingen kørsler" in page.text
    r = client.post("/plan/fra-skabeloner", data={"csrf_token": csrf_from(page), "aar": "2027",
                    "goedning": ""}, follow_redirects=False)  # fmt: skip
    assert r.status_code == 303 and "kørsler lavet" in unquote(r.headers["location"])
    assert "ingen kørsler" not in client.get("/plan?aar=2027").text
