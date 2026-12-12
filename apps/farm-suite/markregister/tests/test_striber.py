"""T1.9: split a field with drawn lines (snapped to edges), and merge strips."""

import pytest
from shapely.geometry import LineString, Polygon, mapping
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import omraader
from markregister.models import Afgroede, Afgroedevalg, AuditLog, Dyrkningsomraade
from markregister.omraader import PartitionError
from tests.geofixtures import X0, Y0, rect, to_wgs84
from tests.helpers import csrf_from, login

FIELD = rect(0, 0, 100, 1000)  # 100 m wide (x), 1000 m long (y): 10 ha


def vline(x, y0=0, y1=1000):
    """A north-south line at x, from edge to edge (snapped exactly to the boundary)."""
    return LineString([(X0 + x, Y0 + y0), (X0 + x, Y0 + y1)])


def areas(pieces):
    return sorted(round(p.area / 10_000, 2) for p in pieces)


# --- geometry ---


def test_a_line_from_edge_to_edge_splits_in_two():
    assert areas(omraader.split_geometries([FIELD], [vline(40)])) == [4.0, 6.0]


def test_a_line_snapped_exactly_to_the_edges_still_cuts():
    # Ends exactly on the boundary: without the 2 m extension, shapely would not cut.
    assert len(omraader.split_geometries([FIELD], [vline(40, 0, 1000)])) == 2


def test_several_lines_give_several_strips():
    pieces = omraader.split_geometries([FIELD], [vline(20), vline(50), vline(80)])
    assert areas(pieces) == [2.0, 2.0, 3.0, 3.0]


def test_a_bent_line_follows_the_real_boundary():
    bent = LineString([(X0 + 30, Y0), (X0 + 30, Y0 + 500), (X0 + 60, Y0 + 1000)])
    pieces = omraader.split_geometries([FIELD], [bent])
    assert len(pieces) == 2 and abs(sum(p.area for p in pieces) - FIELD.area) < 1


def test_a_line_that_stops_inside_the_field_is_refused():
    with pytest.raises(PartitionError, match="krydser ikke marken helt"):
        omraader.split_geometries([FIELD], [vline(40, 0, 600)])


def test_a_line_outside_the_field_is_refused():
    with pytest.raises(PartitionError, match="Delelinje 1 krydser ikke"):
        omraader.split_geometries([FIELD], [vline(300)])


def test_a_sliver_from_a_slip_is_refused():
    with pytest.raises(PartitionError, match="kun"):
        omraader.split_geometries([FIELD], [vline(0.03)])


def test_strips_are_named_in_order_across_the_line():
    pieces = omraader.split_geometries([FIELD], [vline(70), vline(20)])
    named = omraader.name_pieces("3", pieces, vline(70))
    assert [(n, round(g.area / 10_000, 1)) for n, g in named] == [
        ("3a", 2.0),
        ("3b", 5.0),
        ("3c", 3.0),
    ]
    assert [n for n, g in sorted(named, key=lambda t: t[1].centroid.x)] == ["3a", "3b", "3c"]


def test_an_unsplit_field_keeps_its_number_as_name():
    assert omraader.name_pieces("3", [FIELD], vline(1))[0][0] == "3"


# --- through the API ---


@pytest.fixture
def api(client, user):
    login(client, user)
    client.headers.update({"x-csrf-token": csrf_from(client.get("/sessioner"))})
    return client


@pytest.fixture
def field_id(api):
    r = api.post(
        "/api/marker", json={"saeson": 2027, "marknr": "3", "geometry": mapping(to_wgs84(FIELD))}
    )
    return r.json()["mark_id"]


def lines_wgs84(*lines):
    return [mapping(to_wgs84(line)) for line in lines]


def stored(app_db):
    with Session(app_db) as db:
        rows = db.scalars(select(Dyrkningsomraade).order_by(Dyrkningsomraade.sortering)).all()
        return [(p.navn, round(float(p.areal_ha), 1)) for p in rows]


def test_preview_shows_strips_and_saves_nothing(api, field_id, app_db):
    r = api.post(
        f"/api/marker/{field_id}/del", json={"saeson": 2027, "linjer": lines_wgs84(vline(40))}
    )
    assert r.status_code == 200 and r.json()["gemt"] is False
    assert [(d["navn"], round(d["areal_ha"], 1)) for d in r.json()["omraader"]] == [
        ("3a", 4.0),
        ("3b", 6.0),
    ]
    assert stored(app_db) == [("3", 10.0)]


def test_saving_a_split_stores_the_strips_and_audits(api, field_id, app_db):
    r = api.post(
        f"/api/marker/{field_id}/del",
        json={"saeson": 2027, "linjer": lines_wgs84(vline(40)), "gem": True},
    )
    assert r.status_code == 200 and r.json()["gemt"] is True
    assert stored(app_db) == [("3a", 4.0), ("3b", 6.0)]
    with Session(app_db) as db:
        audit = db.scalar(select(AuditLog).where(AuditLog.handling == "mark_delt"))
        assert audit.efter["striber"] == ["3a", "3b"]
    fc = api.get("/api/omraader?saeson=2027").json()
    assert {f["properties"]["navn"] for f in fc["features"]} == {"3a", "3b"}
    assert {f["properties"]["antal_i_mark"] for f in fc["features"]} == {2}


def test_splitting_again_divides_the_existing_strips(api, field_id, app_db):
    api.post(
        f"/api/marker/{field_id}/del",
        json={"saeson": 2027, "linjer": lines_wgs84(vline(40)), "gem": True},
    )
    api.post(
        f"/api/marker/{field_id}/del",
        json={"saeson": 2027, "linjer": lines_wgs84(vline(70)), "gem": True},
    )
    assert stored(app_db) == [("3a", 4.0), ("3b", 3.0), ("3c", 3.0)]


def test_a_bad_line_gives_a_clear_message(api, field_id):
    r = api.post(
        f"/api/marker/{field_id}/del",
        json={"saeson": 2027, "linjer": lines_wgs84(vline(40, 0, 500))},
    )
    assert r.status_code == 409 and "fra kant til kant" in r.json()["detail"]
    r = api.post(
        f"/api/marker/{field_id}/del",
        json={"saeson": 2027, "linjer": [mapping(to_wgs84(Polygon(FIELD.exterior)))]},
    )
    assert r.status_code == 422


def test_merging_neighbours_and_refusing_non_neighbours(api, field_id, app_db):
    api.post(
        f"/api/marker/{field_id}/del",
        json={"saeson": 2027, "linjer": lines_wgs84(vline(20), vline(50)), "gem": True},
    )
    with Session(app_db) as db:
        ids = {p.navn: p.id for p in db.scalars(select(Dyrkningsomraade))}
    r = api.post(
        f"/api/marker/{field_id}/flet", json={"saeson": 2027, "omraader": [ids["3a"], ids["3c"]]}
    )
    assert r.status_code == 409 and "grænser ikke op" in r.json()["detail"]
    r = api.post(
        f"/api/marker/{field_id}/flet", json={"saeson": 2027, "omraader": [ids["3b"], ids["3c"]]}
    )
    assert r.status_code == 200
    assert stored(app_db) == [("3a", 2.0), ("3b", 8.0)]


def test_merging_all_strips_gives_back_the_whole_field(api, field_id, app_db):
    api.post(
        f"/api/marker/{field_id}/del",
        json={"saeson": 2027, "linjer": lines_wgs84(vline(40)), "gem": True},
    )
    with Session(app_db) as db:
        ids = [p.id for p in db.scalars(select(Dyrkningsomraade))]
    api.post(f"/api/marker/{field_id}/flet", json={"saeson": 2027, "omraader": ids})
    assert stored(app_db) == [("3", 10.0)]


def test_strips_with_a_crop_cannot_be_split_or_merged(api, field_id, app_db):
    api.post(
        f"/api/marker/{field_id}/del",
        json={"saeson": 2027, "linjer": lines_wgs84(vline(40)), "gem": True},
    )
    with Session(app_db) as db:
        db.merge(Afgroede(kode=1, navn="Vårbyg", gruppe="korn"))
        parts = db.scalars(select(Dyrkningsomraade)).all()
        db.add(Afgroedevalg(omraade_id=parts[0].id, hovedafgroede_kode=1))
        db.commit()
        ids = [p.id for p in parts]
    r = api.post(
        f"/api/marker/{field_id}/del",
        json={"saeson": 2027, "linjer": lines_wgs84(vline(70)), "gem": True},
    )
    assert r.status_code == 409 and "næste sæson" in r.json()["detail"]
    r = api.post(f"/api/marker/{field_id}/flet", json={"saeson": 2027, "omraader": ids})
    assert r.status_code == 409
    assert stored(app_db) == [("3a", 4.0), ("3b", 6.0)]
