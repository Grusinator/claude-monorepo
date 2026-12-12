"""T1.5 (next year from this year) and T1.11 (strips come along)."""

import pytest
from shapely.geometry import LineString
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister import afgroeder, marker, omraader, striber
from markregister.models import Afgroedevalg, AuditLog, Dyrkningsomraade, Mark, MarkVersion
from tests.geofixtures import X0, Y0, rect
from tests.helpers import csrf_from, login


def seed_2027(db):
    """Five active fields (3 split in two, with a crop) and one inactive field in 2027."""
    afgroeder.import_file(db, None)
    for i in range(5):
        marker.create_field(db, 2027, str(i + 1), None, rect(i * 200, 0, 100, 1000))
    split = db.scalar(select(MarkVersion).join(Mark).where(Mark.marknr == "3"))
    omraader.split_field(db, split, "3", [LineString([(X0 + 440, Y0), (X0 + 440, Y0 + 1000)])])
    part = db.scalar(select(Dyrkningsomraade).where(Dyrkningsomraade.navn == "3a"))
    striber.set_crop(db, part, striber.CropInput(31))
    v = marker.create_field(db, 2027, "6", None, rect(1200, 0, 100, 100))
    db.get(Mark, v.mark_id).aktiv = False
    db.flush()
    return split


def versions(db, saeson):
    return db.scalar(
        select(func.count()).select_from(MarkVersion).where(MarkVersion.saeson == saeson)
    )


def test_active_fields_get_a_version_next_year_with_the_same_boundary(db):
    seed_2027(db)
    result = marker.copy_year(db, 2027, 2028)
    assert result.created == ["1", "2", "3", "4", "5"] and result.already_there == []
    assert versions(db, 2028) == 5
    for nr in ("1", "3", "5"):
        g27, g28 = (
            db.scalar(
                select(func.ST_AsText(MarkVersion.geometri))
                .join(Mark)
                .where(Mark.marknr == nr, MarkVersion.saeson == y)
            )
            for y in (2027, 2028)
        )
        assert g27 == g28


def test_running_it_again_changes_nothing(db):
    seed_2027(db)
    marker.copy_year(db, 2027, 2028)
    again = marker.copy_year(db, 2027, 2028)
    assert again.created == [] and again.already_there == ["1", "2", "3", "4", "5"]
    assert versions(db, 2028) == 5


def test_strips_come_along_by_default_but_crops_do_not(db):
    seed_2027(db)
    marker.copy_year(db, 2027, 2028)
    v28 = db.scalar(
        select(MarkVersion).join(Mark).where(Mark.marknr == "3", MarkVersion.saeson == 2028)
    )
    parts = db.scalars(
        select(Dyrkningsomraade)
        .where(Dyrkningsomraade.mark_version_id == v28.id)
        .order_by(Dyrkningsomraade.sortering)
    ).all()
    assert [(p.navn, float(p.areal_ha)) for p in parts] == [("3a", 4.0), ("3b", 6.0)]
    assert (
        db.scalar(
            select(func.count())
            .select_from(Afgroedevalg)
            .where(Afgroedevalg.omraade_id.in_([p.id for p in parts]))
        )
        == 0
    )


def test_whole_fields_option_gives_one_strip_each(db):
    seed_2027(db)
    marker.copy_year(db, 2027, 2028, keep_strips=False)
    v28 = db.scalar(
        select(MarkVersion).join(Mark).where(Mark.marknr == "3", MarkVersion.saeson == 2028)
    )
    parts = db.scalars(
        select(Dyrkningsomraade).where(Dyrkningsomraade.mark_version_id == v28.id)
    ).all()
    assert [(p.navn, float(p.areal_ha)) for p in parts] == [("3", 10.0)]


def test_changes_next_year_do_not_touch_this_year(db):
    split27 = seed_2027(db)
    marker.copy_year(db, 2027, 2028)
    v28 = db.scalar(
        select(MarkVersion).join(Mark).where(Mark.marknr == "3", MarkVersion.saeson == 2028)
    )
    omraader.split_field(db, v28, "3", [LineString([(X0 + 470, Y0), (X0 + 470, Y0 + 1000)])])
    omraader.set_boundary(
        db,
        db.scalar(
            select(MarkVersion).join(Mark).where(Mark.marknr == "1", MarkVersion.saeson == 2028)
        ),
        rect(0, 0, 120, 1000),
    )
    db.expire_all()
    parts27 = db.scalars(
        select(Dyrkningsomraade)
        .where(Dyrkningsomraade.mark_version_id == split27.id)
        .order_by(Dyrkningsomraade.sortering)
    ).all()
    assert [(p.navn, float(p.areal_ha)) for p in parts27] == [("3a", 4.0), ("3b", 6.0)]
    assert (
        float(
            db.scalar(
                select(MarkVersion.areal_ha)
                .join(Mark)
                .where(Mark.marknr == "1", MarkVersion.saeson == 2027)
            )
        )
        == 10.0
    )


def test_copying_into_the_same_year_is_refused(db):
    with pytest.raises(marker.FieldError):
        marker.copy_year(db, 2027, 2027)


# --- the page ---


def test_list_offers_next_year_and_copies_with_the_chosen_strip_option(client, user, app_db):
    with Session(app_db) as db:
        seed_2027(db)
        db.commit()
    login(client, user)
    page = client.get("/marker?saeson=2027")
    assert "Opret sæson 2028 ud fra 2027" in page.text and 'value="behold" checked' in page.text
    r = client.post(
        "/marker/kopier-saeson",
        data={"csrf_token": csrf_from(page), "fra": "2027", "til": "2028", "striber": "hel"},
    )
    assert (
        r.status_code == 303 and r.headers["location"] == "/marker?saeson=2028&kopieret=5&fandtes=0"
    )
    done = client.get(r.headers["location"]).text
    assert "5 marker er oprettet i 2028" in done
    assert "Opret sæson 2029 ud fra 2028" in done and "områder</span>" not in done
    with Session(app_db) as db:
        audit = db.scalar(select(AuditLog).where(AuditLog.handling == "aar_kopieret"))
        assert (
            audit.efter["oprettet"] == ["1", "2", "3", "4", "5"] and audit.efter["striber"] == "hel"
        )


def test_empty_year_offers_to_copy_from_the_year_before(client, user, app_db):
    with Session(app_db) as db:
        seed_2027(db)
        db.commit()
    login(client, user)
    page = client.get("/marker?saeson=2029").text
    assert "Kopiér markerne fra 2027" in page
