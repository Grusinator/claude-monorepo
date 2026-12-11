"""Crop rotation rules (V20): pauses, wheat after cereal, long cereal and winter runs, the score."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import afgroeder, marker, plan, saedskifte, striber
from markregister.models import Dyrkningsomraade, MarkFakta
from tests.geofixtures import rect
from tests.helpers import login

GROUPS = {1: "korn", 3: "korn", 10: "korn", 11: "korn", 14: "korn", 22: "olie", 30: "baelgsaed"}
NAMES = {1: "Vårbyg", 3: "Vårhavre", 10: "Vinterbyg", 11: "Vinterhvede", 14: "Vinterrug"}
NAMES |= {22: "Vinterraps", 30: "Ærter"}


def seq(*codes, last=2027):
    first = last - len(codes) + 1
    return [(first + i, c, NAMES[c], False) for i, c in enumerate(codes)]


def test_pauses():
    found, score = saedskifte.check(seq(22, 11, 1, 22), GROUPS)
    assert score == 70 and "3 år efter korsblomstrede" in found[0].tekst
    found, score = saedskifte.check(seq(22, 11, 1, 1, 22), GROUPS)
    assert found == [] and score == 100
    found, _ = saedskifte.check(seq(30, 1, 1, 1, 30), GROUPS)  # 4 years: enough for legumes,
    assert [f.tekst.split(" (")[0] for f in found] == ["Ærter kun 4 år efter ærter"]  # not peas


def test_wheat_after_cereal_and_runs():
    found, score = saedskifte.check(seq(22, 11), GROUPS)
    assert found == [] and score == 100  # rape before wheat: a good break (capped at 100)
    found, score = saedskifte.check(seq(30, 1, 11), GROUPS)
    assert score == 90 and "goldfodsyge" in found[0].tekst
    assert saedskifte.check(seq(3, 11), GROUPS)[0] == []  # oats is a break for wheat
    found, _ = saedskifte.check(seq(30, 1, 1, 1, 1), GROUPS)
    assert "4. år med korn" in found[0].tekst
    found, _ = saedskifte.check(seq(22, 10, 14, 11), GROUPS)
    assert any("vinterafgrøde i træk" in f.tekst for f in found)
    assert saedskifte.check(seq(1, 1) + [(2028, None, "–", True)], GROUPS) == ([], None)


def field(db):
    afgroeder.import_file(db, None)
    v = marker.create_field(db, 2027, "1", "Mosen", rect(0, 0, 100, 400), confirm_overlap=True)
    area = db.scalar(select(Dyrkningsomraade.id).where(Dyrkningsomraade.mark_version_id == v.id))
    plan.set_crop(db, 2027, [area], striber.CropInput(22, None))  # winter rape
    history = [
        {"aar": 2026, "kode": 1, "afgroede": "Vårbyg", "pct": 100},
        {"aar": 2025, "kode": 22, "afgroede": "Vinterraps", "pct": 100},
        {"aar": 2018, "kode": 1, "afgroede": "Vårbyg", "pct": 100},  # outside the window
    ]
    db.add(MarkFakta(mark_version_id=v.id, dominerende_jb=1, jb_kilde="test", historik=history))
    db.flush()
    return v


def test_history_and_plan_per_field(db):
    field(db)
    (row,) = saedskifte.per_field(db, 2027)
    assert [(y, c) for y, c, *_ in row.folge] == [(2025, 22), (2026, 1), (2027, 22)]
    assert row.folge[-1][3] is True and row.score == 70


def test_rotation_page(client, user, app_db):
    with Session(app_db) as db:
        field(db)
        db.commit()
    login(client, user)
    page = client.get("/bedrift/saedskifte?saeson=2027").text
    assert "Sædskifte 2027" in page and "korsblomstrede" in page and "<strong>70</strong>" in page
    steps = client.get(
        "/plan/trin?saeson=2027"
    ).text  # P10 (PO 2026-12-11): linked from step 3, not a tab
    assert "/plan/saedskifte?saeson=2027" in steps


def test_matrix_takes_the_most_overlapping_area_then_markdata(db):
    """P7: a 2026 area under the 2027 one gives the 2026 cell; without areas, Markdata fills in."""
    field(db)
    old = marker.create_field(db, 2026, "1", "Mosen", rect(0, 0, 100, 300), confirm_overlap=True)
    area = db.scalar(select(Dyrkningsomraade.id).where(Dyrkningsomraade.mark_version_id == old.id))
    plan.set_crop(db, 2026, [area], striber.CropInput(11, None))  # winter wheat
    db.flush()
    cols, (row,) = saedskifte.matrix(db, 2027)
    assert cols == [2023, 2024, 2025, 2026, 2027]
    assert row.celler[2027].navn.startswith("Vinterraps") and row.celler[2027].gruppe == "olie"
    assert row.celler[2026].navn.startswith("Vinterhvede") and row.celler[2026].kilde == "plan"
    assert row.celler[2025].navn == "Vinterraps" and row.celler[2025].kilde == "Markdata"
    assert row.celler[2023] is None


def test_matrix_page(client, user, app_db):
    with Session(app_db) as db:
        field(db)
        db.commit()
    login(client, user)
    page = client.get("/plan/saedskifte?saeson=2027")
    assert page.status_code == 200 and "Sædskiftematrix" in page.text
    assert 'data-colour="#f2e14c"' in page.text and "cropcell reported" in page.text
