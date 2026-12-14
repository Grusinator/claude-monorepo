"""B6 + B1: the farm's CVR, its fields from SGAV and its cadastral parcels from Datafordeler.

The fixtures are real answers, anonymised (CVR 12345678, journal numbers replaced, coordinates moved
130 km south into the test area). No test talks to the internet.
"""

from pathlib import Path

import httpx
import pytest
from pyproj import Transformer
from sqlalchemy import func, select

from markregister import afgroeder, ejendom, omraader
from markregister.adapters import datafordeler, sgav
from markregister.models import (
    Afgroedevalg,
    Dyrkningsomraade,
    FaellesskemaMark,
    Jordstykke,
    Mark,
    MarkVersion,
)

FIX = Path(__file__).parent / "fixtures"
CVR = "12345678"
KEY = "hemmelig-noegle-123"


def sgav_transport(years=(2025, 2026), seen=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        year = int(request.url.params["typeNames"].rsplit("_", 1)[1])
        if year not in years:
            return httpx.Response(400, text="<ows:ExceptionReport/>")
        body = (FIX / f"sgav_marker_{year}.json").read_bytes()  # ISO-8859-1, as the server sends it
        return httpx.Response(
            200, content=body, headers={"content-type": "application/json;charset=ISO-8859-1"}
        )

    return httpx.Client(transport=httpx.MockTransport(handler))


def matrikel_transport(seen=None, status=200):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if status != 200:
            return httpx.Response(status, json={"status": status})
        return httpx.Response(
            200,
            content=(FIX / "matrikel_jordstykker.xml").read_bytes(),
            headers={"content-type": "application/gml+xml; version=3.2"},
        )

    return httpx.Client(transport=httpx.MockTransport(handler))


# --- adapters ---


def test_sgav_fields_are_parsed_with_danish_letters_and_utm32():
    fields = sgav.fields_by_cvr(CVR, 2025, sgav_transport())
    assert len(fields) == 13
    names = {f.afgroede for f in fields}
    assert any("å" in n or "æ" in n or "ø" in n for n in names if n), names
    f = next(f for f in fields if f.marknr == "13-0")
    assert f.afgkode == 11 and f.cvr == CVR and abs(f.geometry.area / 10_000 - 4.98) < 0.01
    minx, miny, _, _ = f.geometry.bounds
    assert 500_000 < minx < 600_000 and 6_100_000 < miny < 6_130_000


def test_sgav_asks_for_one_cvr_and_refuses_anything_else():
    seen = []
    sgav.fields_by_cvr(CVR, 2026, sgav_transport(seen=seen))
    q = seen[0].url.params
    assert q["CQL_FILTER"] == f"CVR='{CVR}'" and q["typeNames"] == "Marker:Marker_2026"
    for bad in ("1234567", "12345678' OR '1'='1", "abcdefgh", ""):
        with pytest.raises(ValueError):
            sgav.fields_by_cvr(bad, 2026, sgav_transport())


def test_missing_year_is_an_error_not_a_crash():
    with pytest.raises(sgav.SgavError, match="2019"):
        sgav.fields_by_cvr(CVR, 2019, sgav_transport())


def test_parcels_are_parsed_from_gml():
    parcels = datafordeler.parse_parcels((FIX / "matrikel_jordstykker.xml").read_bytes())
    assert len(parcels) == 197
    assert all(p.geometry.is_valid and p.geometry.area > 0 for p in parcels)
    p = next(p for p in parcels if p.matrikelnummer == "14c")
    assert p.ejerlavskode == 781551 and p.bfe_nr and abs(p.geometry.area - 11315) < 5
    minx, miny, _, _ = p.geometry.bounds
    assert 500_000 < minx < 600_000 and 6_100_000 < miny < 6_130_000  # easting, northing


def test_parcel_lookup_by_number_uses_a_safe_filter():
    seen = []
    datafordeler.parcel_by_number(781052, "23c", KEY, matrikel_transport(seen))
    q = seen[0].url.params
    assert q["CQL_FILTER"] == "ejerlavskode=781052 AND matrikelnummer='23c'" and q["apikey"] == KEY
    with pytest.raises(ValueError):
        datafordeler.parcel_by_number(781052, "23c' OR 1=1", KEY, matrikel_transport())


def test_parcel_errors_never_show_the_key(monkeypatch, caplog):
    monkeypatch.setattr(datafordeler.time, "sleep", lambda s: None)
    with pytest.raises(datafordeler.DatafordelerError) as e:
        datafordeler.parcels_in_bbox((0, 0, 10, 10), KEY, matrikel_transport(status=503))
    assert KEY not in str(e.value) and KEY not in caplog.text
    with pytest.raises(ValueError, match="for stort"):
        datafordeler.parcels_in_bbox((0, 0, 10_000, 10_000), KEY, matrikel_transport())


# --- farm and CVR ---


def test_farm_name_and_cvr(db):
    before, after = ejendom.set_farm(db, "  Gården  ", "1234 5678")
    assert after == {"navn": "Gården", "cvr": CVR} and before["cvr"] is None
    for bad in ("123", "1234567a"):
        with pytest.raises(ejendom.PropertyError, match="8 cifre"):
            ejendom.set_farm(db, "Gården", bad)
    with pytest.raises(ejendom.PropertyError, match="navn"):
        ejendom.set_farm(db, " ", CVR)


def test_cvr_is_found_by_a_point_on_a_field(monkeypatch):
    monkeypatch.setattr(sgav, "latest_year", lambda today=None: 2026)
    f = next(f for f in sgav.fields_by_cvr(CVR, 2026, sgav_transport()) if f.marknr == "13-0")
    c = f.geometry.representative_point()
    lon, lat = Transformer.from_crs(25832, 4326, always_xy=True).transform(c.x, c.y)
    found = ejendom.cvr_at(lon, lat, sgav_transport())
    assert len(found) == 1 and found[0].cvr == CVR and found[0].marker == ["13-0"]
    assert found[0].aar == 2026 and found[0].afgroeder


def test_cvr_lookup_falls_back_to_last_year(monkeypatch):
    monkeypatch.setattr(sgav, "latest_year", lambda today=None: 2027)  # 2027 not published yet
    f = sgav.fields_by_cvr(CVR, 2026, sgav_transport())[0]
    c = f.geometry.representative_point()
    lon, lat = Transformer.from_crs(25832, 4326, always_xy=True).transform(c.x, c.y)
    assert ejendom.cvr_at(lon, lat, sgav_transport())[0].aar == 2026


# --- fields from the single application ---


def test_reported_fields_are_copied_once_per_year(db):
    result = ejendom.fetch_reported(db, CVR, [2026, 2025, 2019], sgav_transport())
    assert result[2026] == 12 and result[2025] == 13 and "2019" in result[2019]
    ejendom.fetch_reported(db, CVR, [2026], sgav_transport())  # again: replaced, not doubled
    assert db.scalar(select(func.count()).select_from(FaellesskemaMark)) == 25
    years = ejendom.cached_years(db, CVR)
    assert [(y.aar, y.antal) for y in years] == [(2026, 12), (2025, 13)]


@pytest.fixture
def cached(db):
    afgroeder.import_file(db, None)
    ejendom.fetch_reported(db, CVR, [2026, 2025], sgav_transport())
    return db


def test_preview_saves_nothing(cached):
    db = cached
    summary = ejendom.preview_import(db, CVR, [2026])
    assert summary.marker_oprettet == 11 and summary.saesoner_oprettet == 11
    assert db.scalar(select(func.count()).select_from(Mark)) == 0
    assert db.scalar(select(func.count()).select_from(FaellesskemaMark)) == 25


def test_import_makes_fields_seasons_and_areas_with_crops(cached):
    db = cached
    s = ejendom.import_reported(db, CVR, [2026])
    assert s.marker_oprettet == 11 and s.saesoner_oprettet == 11 and not s.advarsler
    # 15-0 and 15-1 are one field "15" with two cultivation areas
    v = db.scalar(
        select(MarkVersion).join(Mark).where(Mark.marknr == "15", MarkVersion.saeson == 2026)
    )
    areas = db.scalars(
        select(Dyrkningsomraade)
        .where(Dyrkningsomraade.mark_version_id == v.id)
        .order_by(Dyrkningsomraade.navn)
    ).all()
    assert [a.navn for a in areas] == ["15-0", "15-1"]
    assert v.markblok
    reported = {
        r.marknr: r
        for r in db.scalars(
            select(FaellesskemaMark).where(
                FaellesskemaMark.aar == 2026, FaellesskemaMark.marknr.like("15-%")
            )
        )
    }
    for a in areas:
        assert abs(float(a.areal_ha) - float(reported[a.navn].areal_ha)) < 0.02
        crop = db.scalar(select(Afgroedevalg).where(Afgroedevalg.omraade_id == a.id))
        assert crop.hovedafgroede_kode == reported[a.navn].afgkode


def test_strips_with_one_number_that_do_not_touch_become_separate_markgraenser(cached):
    # PO 2026-12-13: a markgrænse is one connected piece; 15-1 moved 3 km away
    from shapely import affinity

    db = cached
    far = db.scalar(
        select(FaellesskemaMark).where(
            FaellesskemaMark.aar == 2026, FaellesskemaMark.marknr == "15-1"
        )
    )
    far.geometri = omraader.ewkt(affinity.translate(omraader.to_shape(far.geometri), 3000, 0))
    db.flush()
    s = ejendom.import_reported(db, CVR, [2026])
    rows = [r for r in s.rows if r.dele and r.dele[0].startswith("15-")]
    assert sorted(r.dele for r in rows) == [["15-0"], ["15-1"]]
    assert len({r.marknr for r in rows}) == 2


def test_older_years_join_the_same_fields_and_nothing_is_imported_twice(cached):
    db = cached
    ejendom.import_reported(db, CVR, [2026])
    s = ejendom.import_reported(db, CVR, [2025, 2026])
    by_year = {}
    for r in s.rows:
        by_year.setdefault(r.aar, []).append(r)
    assert all(r.status == "findes allerede" for r in by_year[2026])
    assert sum(r.status.startswith("samme mark") for r in by_year[2025]) >= 10
    field12 = next(r for r in by_year[2025] if r.dele == ["12-0", "12-1"])
    assert field12.marknr == "12" and field12.status == "samme mark som 12"
    assert (
        db.scalar(select(func.count()).select_from(MarkVersion).where(MarkVersion.saeson == 2025))
        == 11
    )
    assert db.scalar(select(func.count()).select_from(Mark)) == 11 + s.marker_oprettet


# --- cadastral parcels ---


@pytest.fixture
def with_fields(cached):
    ejendom.import_reported(cached, CVR, [2026])
    return cached


def test_parcels_are_fetched_around_the_fields_and_the_overlapping_ones_suggested(with_fields):
    db = with_fields
    seen = []
    new, fetched = ejendom.fetch_parcels(db, KEY, matrikel_transport(seen))
    assert new == fetched == 197 and len(seen) >= 1
    bbox = [float(v) for v in seen[0].url.params["bbox"].split(",")[:4]]
    assert bbox[2] - bbox[0] <= ejendom.TILE_M
    chosen = db.scalars(select(Jordstykke).where(Jordstykke.valgt)).all()
    assert 0 < len(chosen) < 197
    # every suggested parcel really is mostly covered by a field
    for p in chosen:
        assert ejendom._suggest(
            db, ejendom.marker.default_farm(db), ejendom.omraader.to_shape(p.geometri)
        )


def test_fetching_again_keeps_the_users_choice(with_fields):
    db = with_fields
    ejendom.fetch_parcels(db, KEY, matrikel_transport())
    first = db.scalar(select(Jordstykke).where(Jordstykke.valgt).order_by(Jordstykke.id))
    added, removed = ejendom.set_selection(
        db, {p.id for p in ejendom.parcels(db) if p.valgt and p.id != first.id}
    )
    assert removed == [f"{first.matrikelnummer} ({first.ejerlavskode})"] and added == []
    new, _ = ejendom.fetch_parcels(db, KEY, matrikel_transport())
    assert new == 0 and db.get(Jordstykke, first.id).valgt is False
    assert db.scalar(select(func.count()).select_from(Jordstykke)) == 197


def test_parcels_need_a_key_and_fields(db):
    with pytest.raises(ejendom.PropertyError, match="API-nøgle"):
        ejendom.fetch_parcels(db, None, matrikel_transport())
    with pytest.raises(ejendom.PropertyError, match="markerne først"):
        ejendom.fetch_parcels(db, KEY, matrikel_transport())


def test_a_parcel_can_be_added_by_number(db):
    p = ejendom.add_parcel(db, KEY, "781551", "14C", matrikel_transport())
    assert p.matrikelnummer == "14c" and p.valgt
    with pytest.raises(ejendom.PropertyError, match="Ejerlavskoden"):
        ejendom.add_parcel(db, KEY, "abc", "14c", matrikel_transport())
