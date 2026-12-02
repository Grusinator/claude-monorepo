import pytest

from flockfence.geo import Fence, simplify, validate_polygon

from .conftest import SQUARE


# verifies: REQ-FUN-04
def test_signed_distance_inside_outside():
    f = Fence(SQUARE)
    # centre of a ~200 m square: ~100 m inside
    assert f.signed_distance(55.6209, 11.8516) == pytest.approx(100, abs=3)
    # 0.0001 deg lat ≈ 11.1 m south of the south edge
    assert f.signed_distance(55.6199, 11.8516) == pytest.approx(-11.1, abs=0.3)
    assert f.contains(55.6209, 11.8516)
    assert not f.contains(55.6230, 11.8516)


# verifies: REQ-FUN-04
def test_area_and_perimeter():
    f = Fence(SQUARE)
    assert f.area_m2() == pytest.approx(200 * 201, rel=0.03)
    assert f.perimeter_m() == pytest.approx(4 * 200, rel=0.03)


# verifies: REQ-FUN-04
def test_validate_detects_bowtie_and_small():
    bow = [SQUARE[0], SQUARE[2], SQUARE[1], SQUARE[3]]
    assert any("cross" in p for p in validate_polygon(bow))
    tiny = [(55.0, 11.0), (55.00001, 11.0), (55.00001, 11.00001)]
    assert any("area" in p for p in validate_polygon(tiny))
    assert validate_polygon(SQUARE) == []


# verifies: REQ-FUN-07
def test_simplify_removes_collinear_walk_points():
    walked = []
    for i in range(11):  # points along the south edge
        walked.append((55.6200, 11.8500 + i * 0.00032))
    walked += [(55.6218, 11.8532), (55.6218, 11.8500)]
    s = simplify(walked, 1.0)
    assert len(s) == 4
