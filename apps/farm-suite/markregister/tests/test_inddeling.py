"""Markgrænser and dyrkningsområder (PO 2026-12-13).

A markgrænse is the farm's physical field; the season's dyrkningsområder lie inside it, may leave
gaps, can all be deleted, and join when they touch (also with different reported numbers), never
across markgrænser."""

from datetime import date

import pytest
from shapely.geometry import LineString
from sqlalchemy import select

from markregister import inddeling, marker, markgraenser, omraader, plan
from markregister.models import Aktivitet, Jordstykke, Mark, Markblok, MarkVersion
from tests.geofixtures import X0, Y0, rect

Y = 2027


def areas(db, version):
    return {a.navn: a for a in omraader.parts_of(db, version)}


def line(x):
    return LineString([(X0 + x, Y0 - 10), (X0 + x, Y0 + 110)])


def halves(db, v):
    inddeling.split(db, Y, [a.id for a in omraader.parts_of(db, v)], [line(100)], save=True)
    return sorted(omraader.parts_of(db, v), key=lambda x: omraader.to_shape(x.geometri).bounds[0])


def block(db, nr, shape):
    db.add(
        Markblok(
            bedrift_id=marker.default_farm(db).id,
            aar=Y,
            markbloknr=nr,
            geometri=omraader.ewkt(omraader.as_multipolygon(shape)),
        )
    )
    db.flush()
    return db.scalar(select(Markblok).where(Markblok.markbloknr == nr))


def test_deleting_an_area_leaves_the_markgraense_and_its_planned_work(db):
    v = marker.create_field(db, Y, "5", None, rect(0, 0, 200, 100))
    a, b = halves(db, v)
    work = plan.PlannedWork("jordbearbejdning", date(Y, 3, 20), redskab="Harve")
    (both,) = plan.plan_work(db, Y, [a.id, b.id], work, None)
    (only_b,) = plan.plan_work(db, Y, [b.id], work, None)
    assert inddeling.delete_areas(db, Y, [b.id]) == ["1 planlagt kørsel slettet."]
    db.refresh(v)
    assert float(v.areal_ha) == pytest.approx(2.0)  # the markgrænse stays
    assert db.get(Aktivitet, only_b.id).slettet is not None
    assert db.get(Aktivitet, both.id).slettet is None  # still on the other area
    inddeling.delete_areas(db, Y, [a.id])  # the last one too: nothing cultivated
    assert omraader.parts_of(db, v) == []


def test_a_markgraense_with_an_already_deleted_pass_can_be_removed(db):
    v = marker.create_field(db, Y, "6", None, rect(0, 0, 100, 100))
    work = plan.PlannedWork("jordbearbejdning", date(Y, 3, 20), redskab="Harve")
    (old,) = plan.plan_work(db, Y, [a.id for a in areas(db, v).values()], work, None)
    plan.delete_planned(db, old.id)  # deleted earlier: still linked to the area
    markgraenser.remove(db, Y, v.mark_id)
    assert db.get(MarkVersion, v.id) is None


def test_touching_areas_join_even_with_other_numbers(db):
    v = marker.create_field(db, Y, "1", None, rect(0, 0, 200, 100))
    a, b = halves(db, v)
    inddeling.rename(db, Y, b.id, "5-0c", "5-0c")
    work = plan.PlannedWork("jordbearbejdning", date(Y, 3, 20), redskab="Harve")
    plan.plan_work(db, Y, [a.id], work, None)
    plan.plan_work(db, Y, [b.id], work, None)
    joined = inddeling.join(db, Y, [a.id, b.id])
    assert float(joined.areal_ha) == pytest.approx(2.0)
    planned = db.scalars(select(Aktivitet).where(Aktivitet.slettet.is_(None))).all()
    assert len(planned) == 2  # both passes kept


def test_areas_in_two_markgraenser_do_not_join(db):
    v1 = marker.create_field(db, Y, "1", None, rect(0, 0, 100, 100))
    v2 = marker.create_field(db, Y, "2", None, rect(100, 0, 100, 100))
    (a,), (b,) = omraader.parts_of(db, v1), omraader.parts_of(db, v2)
    with pytest.raises(inddeling.DivisionError, match="forskellige markgrænser"):
        inddeling.join(db, Y, [a.id, b.id])


def test_a_drawn_area_fills_free_land_in_its_markgraense(db):
    v = marker.create_field(db, Y, "3", None, rect(0, 0, 200, 100))
    a, b = halves(db, v)
    inddeling.delete_areas(db, Y, [b.id])
    new = inddeling.new_area(db, Y, rect(50, 0, 200, 100), None)  # overlaps a, sticks out
    assert float(new.areal_ha) == pytest.approx(1.0) and new.navn == "3-2"


def test_a_markgraense_from_a_block_takes_only_the_farms_land(db):
    farm = marker.default_farm(db)
    db.add(
        Jordstykke(
            bedrift_id=farm.id,
            ejerlavskode=1,
            matrikelnummer="1a",
            geometri=omraader.ewkt(omraader.as_multipolygon(rect(0, 0, 100, 100))),
            valgt=True,
        )
    )
    b = block(db, "600000-01", rect(0, 0, 300, 100))  # the rest is a neighbour's
    v, _ = markgraenser.from_block(db, Y, b.id, "7", "Bakken")
    assert float(v.areal_ha) == pytest.approx(1.0) and v.markblok == "600000-01"


def test_a_markgraense_is_taken_from_another_year_and_removed(db):
    v0 = marker.create_field(db, Y - 1, "8", None, rect(0, 0, 100, 100))
    omraader.new_version(db, v0.mark_id, Y, rect(0, 0, 150, 100), part_name="8")
    markgraenser.take_from_year(db, Y, v0.mark_id, Y - 1)
    v = db.scalar(
        select(MarkVersion).where(MarkVersion.mark_id == v0.mark_id, MarkVersion.saeson == Y)
    )
    assert float(v.areal_ha) == pytest.approx(1.0)
    markgraenser.remove(db, Y, v0.mark_id)
    assert db.get(MarkVersion, v0.id) is not None  # other years stay


def test_redraw_from_blocks_moves_areas_and_cuts_one_that_spans(db):
    v1 = marker.create_field(db, Y, "1", "Bakken", rect(0, 0, 200, 100))
    v5 = marker.create_field(db, Y, "5", None, rect(200, 0, 100, 100))
    (a5,) = omraader.parts_of(db, v5)
    work = plan.PlannedWork("jordbearbejdning", date(Y, 3, 20), redskab="Harve")
    plan.plan_work(db, Y, [a5.id], work, None)
    block(db, "600000-01", rect(0, 0, 150, 100))  # a ditch at x=150
    block(db, "600000-02", rect(150, 0, 150, 100))
    preview = markgraenser.redraw(db, Y)
    assert len(preview.graenser) == 2 and preview.delt == ["1 (2 markgrænser)"]
    markgraenser.redraw(db, Y, save=True)
    db.expire_all()
    names = {
        m.marknr: float(v.areal_ha)
        for v, m in db.execute(select(MarkVersion, Mark).join(Mark).where(MarkVersion.saeson == Y))
    }
    assert names == {"1": pytest.approx(1.5), "5": pytest.approx(1.5)}
    assert db.get(MarkVersion, v1.id).mark.navn == "Bakken"


# --- the two pages and their API ---


@pytest.fixture
def api(client, user):
    from tests.helpers import csrf_from, login

    login(client, user)
    client.headers.update({"x-csrf-token": csrf_from(client.get("/sessioner"))})
    return client


def test_pages_and_api(api, monkeypatch):
    from shapely.geometry import mapping

    from markregister import markblokke
    from tests.geofixtures import to_wgs84

    monkeypatch.setattr(markblokke, "fetch", lambda db, aar, http=None: 0)
    gj = lambda g: mapping(to_wgs84(g))  # noqa: E731
    made = api.post(
        "/api/marker",
        json={"saeson": Y, "marknr": "1", "navn": "Bakken", "geometry": gj(rect(0, 0, 200, 100))},
    )
    assert made.status_code == 201
    g = api.get("/bedrift/markgraenser?saeson=2027")
    assert (
        g.status_code == 200
        and 'data-tilstand="graenser"' in g.text
        and "Tegn ny markgrænse" in g.text
    )
    o = api.get("/bedrift/tegn?saeson=2027")
    assert o.status_code == 200 and 'data-tilstand="omraader"' in o.text
    fc = api.get("/api/markgraenser?saeson=2027").json()
    assert fc["features"][0]["properties"]["navn"] == "Bakken"
    areas = api.get("/api/omraader?saeson=2027").json()["features"]
    line = mapping(to_wgs84(line_at(100)))
    cut = api.post(
        "/api/omraader/del",
        json={"saeson": Y, "omraader": [areas[0]["id"]], "linjer": [line], "gem": True},
    )
    assert cut.status_code == 200 and len(cut.json()["omraader"]) == 2
    ids = [f["id"] for f in api.get("/api/omraader?saeson=2027").json()["features"]]
    joined = api.post("/api/omraader/saml", json={"saeson": Y, "omraader": ids})
    assert joined.status_code == 200 and joined.json()["areal_ha"] == pytest.approx(2.0)
    (left,) = [f["id"] for f in api.get("/api/omraader?saeson=2027").json()["features"]]
    renamed = api.put(
        f"/api/omraader/{left}/navn", json={"saeson": Y, "navn": "Øst", "indberetningsnr": "1-0"}
    )
    assert renamed.json()["indberetningsnr"] == "1-0"
    gone = api.post("/api/omraader/slet", json={"saeson": Y, "omraader": [left]})
    assert gone.status_code == 200 and api.get("/api/omraader?saeson=2027").json()["features"] == []
    mark_id = fc["features"][0]["id"]
    filled = api.post(f"/api/marker/{mark_id}/omraade", json={"saeson": Y})
    assert filled.status_code == 201 and filled.json()["areal_ha"] == pytest.approx(2.0)
    (area,) = api.get("/api/omraader?saeson=2027").json()["features"]
    smaller = api.put(
        f"/api/omraader/{area['id']}/geometri",
        json={"saeson": Y, "geometry": gj(rect(0, 0, 50, 100))},
    )
    assert smaller.status_code == 200 and smaller.json()["areal_ha"] == pytest.approx(0.5)
    split = api.post(
        "/api/markgraenser/del", json={"saeson": Y, "mark": mark_id, "linjer": [line], "gem": True}
    )
    assert [g["navn"] for g in split.json()["graenser"]] == ["1", "1b"]
    ids = [f["id"] for f in api.get("/api/markgraenser?saeson=2027").json()["features"]]
    joined = api.post("/api/markgraenser/saml", json={"saeson": Y, "marker": ids})
    assert joined.status_code == 200 and joined.json()["areal_ha"] == pytest.approx(2.0)


def line_at(x):
    return LineString([(X0 + x, Y0 - 10), (X0 + x, Y0 + 110)])


def test_an_area_is_made_from_the_whole_markgraense_and_then_from_its_free_land(db):
    v = marker.create_field(db, Y, "9", None, rect(0, 0, 200, 100))
    (only,) = omraader.parts_of(db, v)
    inddeling.delete_areas(db, Y, [only.id])
    a = inddeling.fill_boundary(db, Y, v.mark_id, None)
    assert float(a.areal_ha) == pytest.approx(2.0)  # identical to the markgrænse
    left, right = halves(db, v)
    inddeling.delete_areas(db, Y, [right.id])
    b = inddeling.fill_boundary(db, Y, v.mark_id, "9-ny")
    assert b.navn == "9-ny" and float(b.areal_ha) == pytest.approx(1.0)  # only the free land
    with pytest.raises(inddeling.DivisionError):
        inddeling.fill_boundary(db, Y, v.mark_id, None)  # nothing free


def test_a_drawn_area_is_redrawn_inside_its_markgraense_and_its_pass_follows(db):
    v = marker.create_field(db, Y, "10", None, rect(0, 0, 200, 100))
    left, right = halves(db, v)
    work = plan.PlannedWork("jordbearbejdning", date(Y, 3, 20), redskab="Harve")
    (p,) = plan.plan_work(db, Y, [left.id], work, None)
    # drawn too big: over the other area and outside the markgrænse
    a = inddeling.reshape(db, Y, left.id, rect(-50, 0, 150, 100))
    assert float(a.areal_ha) == pytest.approx(1.0)
    a = inddeling.reshape(db, Y, left.id, rect(0, 0, 60, 100))
    assert float(a.areal_ha) == pytest.approx(0.6)
    act = db.get(Aktivitet, p.id)
    assert omraader.to_shape(act.geometri).area == pytest.approx(6000, rel=1e-3)


def test_seams_in_a_markgraense_are_taken_out(db):
    from shapely.geometry import Polygon

    from markregister import markform

    # two strips that almost meet (a 5 cm seam), and a pond of 30 x 30 m
    a, b = rect(0, 0, 100, 100), rect(100.05, 0, 200, 100)
    pond = Polygon([(X0 + 20, Y0 + 20), (X0 + 50, Y0 + 20), (X0 + 50, Y0 + 50), (X0 + 20, Y0 + 50)])
    joined = markform.clean(a.union(b).difference(pond))
    assert len(joined.geoms) == 1 and len(joined.geoms[0].interiors) == 1  # the pond stays
    v = marker.create_field(db, Y, "11", None, a.union(b))
    markgraenser.tidy(db, Y, save=True)
    db.refresh(v)
    assert len(omraader.to_shape(v.geometri).geoms) == 1


def test_a_markgraense_is_split_with_a_line_and_joined_again(db):
    v = marker.create_field(db, Y, "12", "Lange", rect(0, 0, 300, 100))
    left, right = halves(db, v)  # 12 and a line at x=100: areas 0-100 and 100-300
    work = plan.PlannedWork("jordbearbejdning", date(Y, 3, 20), redskab="Harve")
    (p,) = plan.plan_work(db, Y, [right.id], work, None)
    preview = markgraenser.split(db, Y, v.mark_id, [line(200)], save=False)
    assert [(nr, round(g.area)) for nr, g in preview.graenser] == [("12", 20000), ("12b", 10000)]
    markgraenser.split(db, Y, v.mark_id, [line(200)], save=True)
    new = db.scalar(select(Mark).where(Mark.marknr == "12b"))
    nv = db.scalar(select(MarkVersion).where(MarkVersion.mark_id == new.id))
    assert float(db.get(MarkVersion, v.id).areal_ha) == pytest.approx(2.0)
    assert float(nv.areal_ha) == pytest.approx(1.0)
    # the right area was cut in two; its pass follows both pieces
    assert len(omraader.parts_of(db, nv)) == 1 and len(omraader.parts_of(db, v)) == 2
    assert db.get(Aktivitet, p.id).slettet is None
    with pytest.raises(markgraenser.BoundaryError):
        markgraenser.join(db, Y, [v.mark_id])  # needs two
    markgraenser.join(db, Y, [v.mark_id, new.id])
    db.expire_all()
    assert float(db.get(MarkVersion, v.id).areal_ha) == pytest.approx(3.0)
    assert db.get(MarkVersion, nv.id) is None
    assert len(omraader.parts_of(db, db.get(MarkVersion, v.id))) == 3


def test_markgraenser_that_do_not_touch_are_not_joined(db):
    a = marker.create_field(db, Y, "13", None, rect(0, 0, 100, 100))
    b = marker.create_field(db, Y, "14", None, rect(150, 0, 250, 100))
    with pytest.raises(markgraenser.BoundaryError, match="rører ikke"):
        markgraenser.join(db, Y, [a.mark_id, b.mark_id])
