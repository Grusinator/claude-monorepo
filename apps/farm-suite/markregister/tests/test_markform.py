"""A field is one connected piece (PO 2026-12-13): gaps under 1 m close, ditches do not."""

import pytest
from shapely.geometry import MultiPolygon

from markregister import marker, markform, omraader
from tests.geofixtures import rect

Y = 2027


def test_pieces_under_a_metre_apart_are_one_field():
    one = markform.one_piece(rect(0, 0, 100, 100).union(rect(100.5, 0, 100, 100)))
    assert len(one.geoms) == 1 and one.area >= 20_000
    with pytest.raises(markform.ShapeError, match="2 adskilte stykker"):
        markform.one_piece(rect(0, 0, 100, 100).union(rect(103, 0, 100, 100)))  # a ditch


def test_the_database_refuses_a_markgraense_in_pieces(db):
    # PO 2026-12-13: a markgrænse is one piece, whichever code writes it (migration 0049)
    from sqlalchemy.exc import IntegrityError

    v = marker.create_field(db, Y, "9", None, rect(0, 0, 100, 100))
    v.geometri = omraader.ewkt(MultiPolygon([rect(0, 0, 100, 100), rect(103, 0, 50, 100)]))
    with pytest.raises(IntegrityError, match="mark_version_et_stykke"):
        db.flush()


def test_a_boundary_from_another_year_must_be_one_piece_and_off_the_neighbours(db):
    from markregister import markgraenser

    v = marker.create_field(db, Y, "9", None, rect(0, 0, 100, 100))
    marker.create_field(db, Y, "10", None, rect(100, 0, 100, 100))
    # last year field 9 reached into what is field 10 now
    omraader.new_version(db, v.mark_id, Y - 1, rect(0, 0, 150, 100), part_name="9")
    _, notes = markgraenser.take_from_year(db, Y, v.mark_id, Y - 1)
    db.refresh(v)
    assert float(v.areal_ha) == pytest.approx(1.0)
    assert notes == ["0.50 ha i markgrænse 10 er skåret fra."]
    # a boundary that would be two pieces is refused
    with pytest.raises(marker.FieldError, match="2 adskilte stykker"):
        marker.change_boundary(
            db, v.mark_id, Y, MultiPolygon([rect(0, 0, 40, 100), rect(300, 0, 40, 100)])
        )


def test_rename_keeps_numbers_unique(db):
    a = marker.create_field(db, Y, "1", None, rect(0, 0, 100, 100))
    marker.create_field(db, Y, "2", None, rect(300, 0, 100, 100))
    assert markform.rename(db, a.mark_id, "1", "Bakken").navn == "Bakken"
    with pytest.raises(markform.ShapeError, match="allerede brugt"):
        markform.rename(db, a.mark_id, "2", None)
