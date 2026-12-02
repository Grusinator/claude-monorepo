"""The farm's address, the property found from it (BFE), tapping parcels, and candidate fields.

Candidate fields for a year = the farm's own CVR + fields around the address + fields on or near
the property's parcels (land let out is reported by the tenant). See tests/fakes.py.
"""

import json

import pytest
from pyproj import Transformer
from shapely.ops import unary_union
from sqlalchemy import func, select

from markregister import afgroeder, ejendom, omraader
from markregister.adapters import datafordeler, sgav
from markregister.models import Bedrift, Dyrkningsomraade, Jordstykke, Mark, MarkVersion
from tests import fakes

KEY = "hemmelig-noegle-123"
TO_WGS = Transformer.from_crs(25832, 4326, always_xy=True).transform


def field_point(marknr: str, year: int = 2026) -> tuple[float, float]:
    f = next(
        f
        for f in sgav.fields_by_cvr(
            fakes.OTHER if marknr in fakes.LET_OUT else fakes.OWN, year, fakes.sgav()
        )
        if f.marknr == marknr
    )
    p = f.geometry.representative_point()
    return p.x, p.y


# --- address search (adapter) ---


def test_address_search_finds_street_number_and_town():
    seen = []
    found = datafordeler.search_addresses("markvej 7 haderslev", KEY, fakes.dar((0, 0), seen))
    assert [a.betegnelse for a in found] == ["Markvej 7, 6100 Haderslev"]
    assert seen[0]["variables"]["where"]["adgangsadressebetegnelse"]["startsWith"] == "Markvej 7,"
    both = datafordeler.search_addresses("Markvej 7", KEY, fakes.dar((0, 0)))
    assert len(both) == 2
    assert datafordeler.search_addresses("ma", KEY, fakes.dar((0, 0))) == []


def test_address_by_id_refuses_anything_but_an_id():
    with pytest.raises(ValueError):
        datafordeler.address_by_id("x' OR 1=1", KEY, fakes.dar((0, 0)))


# --- the farm's address ---


@pytest.fixture
def placed(db):
    """A farm with CVR and an address at field 15-0 (let out to another farm)."""
    afgroeder.import_file(db, None)
    ejendom.set_farm(db, "Gården", fakes.OWN)
    xy = field_point("15-0")
    ejendom.set_address(db, KEY, fakes.ADDRESS_ID, fakes.dar(xy))
    return db, xy


def test_address_is_saved_with_its_point(placed):
    db, (x, y) = placed
    farm = db.scalar(select(Bedrift))
    assert farm.adresse == "Markvej 7, 6100 Haderslev" and farm.adresse_id == fakes.ADDRESS_ID
    p = omraader.to_shape(farm.punkt)
    assert abs(p.x - x) < 0.01 and abs(p.y - y) < 0.01
    with pytest.raises(ejendom.PropertyError, match="findes ikke"):
        ejendom.set_address(db, KEY, "0a3f5080-abb3-32b8-e044-000000000000", fakes.dar((x, y)))
    with pytest.raises(ejendom.PropertyError, match="API-nøgle"):
        ejendom.set_address(db, None, fakes.ADDRESS_ID)


def test_maps_open_at_the_address_until_there_are_fields(placed):
    db, (x, y) = placed
    view = ejendom.map_view(db)
    lon, lat = TO_WGS(x, y)
    assert (
        view["zoom"] == 15
        and abs(view["center"][0] - lat) < 1e-6
        and abs(view["center"][1] - lon) < 1e-6
    )
    ejendom.fetch_reported(db, fakes.OWN, [2026], fakes.sgav())
    ejendom.import_reported(db, fakes.OWN, [2026])
    (s, w), (n, e) = ejendom.map_view(db)["bounds"]
    assert s < n and w < e


def test_no_view_without_anything(db):
    assert ejendom.map_view(db) is None


# --- the property from the address ---


def test_the_whole_property_is_found_from_the_parcel_at_the_address(placed):
    db, (x, y) = placed
    seen = []
    new, total = ejendom.property_from_address(db, KEY, fakes.matrikel(seen))
    here = datafordeler.parcels_at_point(x, y, KEY, fakes.matrikel())
    assert len(here) == 1 and here[0].bfe_nr
    assert "samletFastEjendomLokalId=" in seen[-1].url.params["CQL_FILTER"]
    chosen = db.scalars(select(Jordstykke).where(Jordstykke.valgt)).all()
    assert new == total == len(chosen) >= 1
    assert all(p.bfe_nr == here[0].bfe_nr for p in chosen)


def test_tapping_a_parcel_adds_it_and_tapping_again_removes_it(placed):
    db, (x, y) = placed
    lon, lat = TO_WGS(x, y)
    seen = []
    row, on = ejendom.toggle_parcel_at(db, KEY, lon, lat, fakes.matrikel(seen))
    assert on and row.valgt and len(seen) == 1
    row2, on2 = ejendom.toggle_parcel_at(db, KEY, lon, lat, fakes.matrikel(seen))
    assert row2.id == row.id and not on2 and len(seen) == 1  # known parcel: no new request


def test_tapping_where_there_is_no_parcel(placed):
    db, _ = placed
    with pytest.raises(ejendom.PropertyError, match="intet jordstykke"):
        ejendom.toggle_parcel_at(db, KEY, 10.0, 55.0, fakes.matrikel())


# --- candidate fields for a year ---


def test_candidates_are_own_fields_fields_on_the_property_and_nearby(placed):
    db, (x, y) = placed
    ejendom.property_from_address(db, KEY, fakes.matrikel())
    geo = ejendom.candidate_fields(db, 2026, fakes.sgav())
    by_nr = {f["properties"]["marknr"]: f["properties"] for f in geo["features"]}
    own = {n for n, p in by_nr.items() if p["kategori"] == "egen"}
    assert own and own.isdisjoint(fakes.LET_OUT)
    prop = unary_union(
        [
            omraader.to_shape(p.geometri)
            for p in db.scalars(select(Jordstykke).where(Jordstykke.valgt))
        ]
    )
    for nr in fakes.LET_OUT & set(by_nr):
        g = sgav.fields_by_cvr(fakes.OTHER, 2026, fakes.sgav())
        g = next(f.geometry for f in g if f.marknr == nr)
        expected = "paa_ejendom" if g.intersection(prop).area >= 0.2 * g.area else "naerheden"
        assert by_nr[nr]["kategori"] == expected
    assert "15-0" in by_nr  # the field at the address is always a candidate
    assert not any(p["lagt_ind"] for p in by_nr.values())
    json.dumps(geo)  # plain JSON for the map


def test_a_let_out_field_is_added_with_its_sub_fields(placed):
    db, _ = placed
    geo = ejendom.candidate_fields(db, 2026, fakes.sgav())
    f150 = next(f for f in geo["features"] if f["properties"]["marknr"] == "15-0")
    s = ejendom.add_reported(db, f150["properties"]["id"], fakes.sgav())
    assert s.marker_oprettet == 1 and s.rows[0].dele == ["15-0", "15-1"]
    mark = db.scalar(select(Mark).where(Mark.marknr == "15"))
    v = db.scalar(
        select(MarkVersion).where(MarkVersion.mark_id == mark.id, MarkVersion.saeson == 2026)
    )
    names = sorted(
        db.scalars(select(Dyrkningsomraade.navn).where(Dyrkningsomraade.mark_version_id == v.id))
    )
    assert names == ["15-0", "15-1"]
    again = ejendom.candidate_fields(db, 2026, fakes.sgav())
    assert next(f for f in again["features"] if f["properties"]["marknr"] == "15-0")["properties"][
        "lagt_ind"
    ]
    s2 = ejendom.add_reported(db, f150["properties"]["id"], fakes.sgav())
    assert s2.rows[0].status == "findes allerede"


def test_candidates_need_an_address_or_cvr(db):
    with pytest.raises(ejendom.PropertyError, match="adresse eller CVR"):
        ejendom.candidate_fields(db, 2026, fakes.sgav())


def test_candidate_search_stays_near_the_farm(placed):
    db, (x, y) = placed
    seen = []
    ejendom.candidate_fields(db, 2026, fakes.sgav(seen=seen))
    for r in seen:
        if "bbox" in r.url.params:
            minx, miny, maxx, maxy = (float(v) for v in r.url.params["bbox"].split(",")[:4])
            assert (
                minx >= x - ejendom.SEARCH_RADIUS_M - 1 and maxx <= x + ejendom.SEARCH_RADIUS_M + 1
            )
    assert db.scalar(select(func.count()).select_from(Mark)) == 0  # looking adds nothing
