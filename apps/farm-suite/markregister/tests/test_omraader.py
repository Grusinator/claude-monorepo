"""T1.7: sub-areas cover each field version exactly; boundary changes keep it so."""

import pytest
from shapely import box
from sqlalchemy import func, select

from markregister import omraader
from markregister.models import Afgroede, Afgroedevalg, Bedrift, Dyrkningsomraade, Mark, MarkVersion
from markregister.omraader import PartitionError

X0, Y0 = 530_000, 6_120_000


def rect(x, y, w, h):
    return box(X0 + x, Y0 + y, X0 + x + w, Y0 + y + h)


FIELD = rect(0, 0, 100, 1000)  # 10 ha
LEFT, RIGHT = rect(0, 0, 40, 1000), rect(40, 0, 60, 1000)  # 4 ha + 6 ha


@pytest.fixture
def version(db):
    farm = Bedrift(navn="Testgård")
    db.add(farm)
    db.flush()
    mark = Mark(bedrift_id=farm.id, marknr="3", aktiv=True)
    db.add(mark)
    db.flush()
    return omraader.new_version(db, mark.id, 2027, FIELD, part_name="3")


def areas(db, version):
    db.expire_all()
    parts = db.scalars(
        select(Dyrkningsomraade)
        .where(Dyrkningsomraade.mark_version_id == version.id)
        .order_by(Dyrkningsomraade.sortering)
    ).all()
    return {p.navn: float(p.areal_ha) for p in parts}


def assert_parts_cover_field(db, version):
    db.expire_all()
    field_ha = float(db.get(MarkVersion, version.id).areal_ha)
    parts_ha = db.scalar(
        select(func.sum(Dyrkningsomraade.areal_ha)).where(
            Dyrkningsomraade.mark_version_id == version.id
        )
    )
    assert abs(float(parts_ha) - field_ha) <= 0.01


def test_new_field_gets_one_part_covering_it(db, version):
    assert areas(db, version) == {"3": 10.0}
    assert_parts_cover_field(db, version)


# --- the partition rule ---


def test_a_clean_split_is_accepted():
    omraader.check_partition(FIELD, [LEFT, RIGHT])


def test_small_drawing_slack_is_accepted():
    # A 0.5 m gap along a 1000 m line is 50 m², under the 0.01 ha tolerance.
    omraader.check_partition(FIELD, [rect(0, 0, 40, 1000), rect(40.05, 0, 59.95, 1000)])


@pytest.mark.parametrize(
    "parts, message",
    [
        ([rect(0, 0, 40, 1000), rect(41, 0, 59, 1000)], "dækker ikke 0.10 ha"),
        ([rect(0, 0, 41, 1000), rect(40, 0, 60, 1000)], "overlapper med 0.10 ha"),
        ([rect(0, 0, 40, 1000), rect(40, 0, 61, 1000)], "uden for marken"),
        ([], "mindst ét dyrkningsområde"),
    ],
)
def test_gaps_overlaps_and_spill_over_0_01_ha_are_refused(parts, message):
    with pytest.raises(PartitionError, match=message):
        omraader.check_partition(FIELD, parts)


def test_replace_parts_stores_a_valid_split(db, version):
    omraader.replace_parts(db, version, [("3a", LEFT), ("3b", RIGHT)])
    assert areas(db, version) == {"3a": 4.0, "3b": 6.0}
    assert_parts_cover_field(db, version)


def test_replace_parts_refuses_an_invalid_split_and_keeps_the_old(db, version):
    with pytest.raises(PartitionError):
        omraader.replace_parts(db, version, [("3a", LEFT)])
    assert areas(db, version) == {"3": 10.0}


def test_parts_need_distinct_names(db, version):
    with pytest.raises(PartitionError, match="samme navn"):
        omraader.replace_parts(db, version, [("3a", LEFT), ("3a", RIGHT)])


def test_parts_with_a_crop_are_not_replaced(db, version):
    part = db.scalar(select(Dyrkningsomraade).where(Dyrkningsomraade.mark_version_id == version.id))
    db.merge(Afgroede(kode=1, navn="Vårbyg", gruppe="korn"))
    db.flush()
    db.add(Afgroedevalg(omraade_id=part.id, hovedafgroede_kode=1))
    db.flush()
    with pytest.raises(PartitionError, match="afgrøder registreret"):
        omraader.replace_parts(db, version, [("3a", LEFT), ("3b", RIGHT)])


# --- boundary changes ---


def test_one_part_follows_the_new_boundary(db, version):
    change = omraader.set_boundary(db, version, rect(0, 0, 120, 1000))
    assert change.warnings == []
    assert areas(db, version) == {"3": 12.0}
    assert_parts_cover_field(db, version)


def test_several_parts_are_clipped_when_the_field_shrinks(db, version):
    omraader.replace_parts(db, version, [("3a", LEFT), ("3b", RIGHT)])
    change = omraader.set_boundary(db, version, rect(0, 0, 80, 1000))
    assert areas(db, version) == {"3a": 4.0, "3b": 4.0}
    assert any("3b er beskåret med 2.00 ha" in w for w in change.warnings)
    assert_parts_cover_field(db, version)


def test_new_land_goes_to_the_part_it_borders(db, version):
    omraader.replace_parts(db, version, [("3a", LEFT), ("3b", RIGHT)])
    change = omraader.set_boundary(db, version, rect(-20, 0, 120, 1000))  # 2 ha to the west
    assert areas(db, version) == {"3a": 6.0, "3b": 6.0}
    assert any("2.00 ha nyt areal er lagt til område 3a" in w for w in change.warnings)
    assert_parts_cover_field(db, version)


def test_a_part_outside_the_new_boundary_is_removed_with_a_warning(db, version):
    omraader.replace_parts(db, version, [("3a", LEFT), ("3b", RIGHT)])
    change = omraader.set_boundary(db, version, rect(40, 0, 60, 1000))
    assert areas(db, version) == {"3b": 6.0}
    assert any("3a ligger uden for" in w for w in change.warnings)


def test_a_part_with_a_crop_cannot_vanish(db, version):
    omraader.replace_parts(db, version, [("3a", LEFT), ("3b", RIGHT)])
    part = db.scalar(select(Dyrkningsomraade).where(Dyrkningsomraade.navn == "3a"))
    db.merge(Afgroede(kode=1, navn="Vårbyg", gruppe="korn"))
    db.flush()
    db.add(Afgroedevalg(omraade_id=part.id, hovedafgroede_kode=1))
    db.flush()
    with pytest.raises(PartitionError, match="3a ville forsvinde"):
        omraader.set_boundary(db, version, rect(40, 0, 60, 1000))
