"""Satellite data per field (V7): Sentinel-2 indices and Sentinel-1 radar, fetched per cluster of
fields from Copernicus (a fake Copernicus here, no network), kept as PostGIS rasters on a fixed 10 m
grid, and read back as a point's time series, a field's mean with its coverage and a day's picture.

Synthetic scenes: B08 (near infrared) is 0.5 everywhere and B04 = B05 = B11 are chosen so that NDVI,
NDRE and NDMI all equal the value the scene asks for. SCL is Sentinel-2's own classification:
4 vegetation and 5 bare soil count; 3 shadow, 8/9 cloud and the rest do not.
"""

import math
import time
from dataclasses import dataclass
from datetime import date

import numpy as np
import pytest
import requests
from shapely.geometry import Point, mapping
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from markregister import marker
from markregister.models import Bedrift
from tests.geofixtures import X0, Y0, rect, to_wgs84
from tests.helpers import csrf_from, login

VEG, SOIL, SHADOW, CLOUD = 4, 5, 3, 9
D1, D2, D3 = date(2026, 5, 1), date(2026, 5, 6), date(2026, 5, 11)


@pytest.fixture
def S():
    from markregister import satellit

    return satellit


@pytest.fixture
def C():
    from markregister.adapters import cdse

    return cdse


def centers(grid):
    """Pixel centres (x, y) in EPSG:25832; row 0 is the top (north) row."""
    xs = grid.x0 + 5 + 10 * np.arange(grid.w)
    ys = grid.y0 - 5 - 10 * np.arange(grid.h)
    return np.meshgrid(xs, ys)


def everywhere(v):
    return lambda x, y: np.full(x.shape, float(v))


def west_east(west, east, split_x):
    return lambda x, y: np.where(x < X0 + split_x, float(west), float(east))


@dataclass
class Day:
    ndvi: object  # f(x, y) -> values
    scl: object = None  # f(x, y) -> classes; all vegetation when None
    vh: float = 0.01  # radar, linear
    vv: float = 0.1
    blue: float = 0.04  # reflectance of B02 and B03 (V7b)
    green: float = 0.08


class FakeCdse:
    def __init__(self, days: dict, fail: dict | None = None):
        self.days = days
        self.fail = fail or {}  # (kind, call number) -> exception, raised once
        self.calls = []

    def _check(self, kind):
        n = sum(1 for c in self.calls if c[0] == kind)
        if (kind, n) in self.fail:
            raise self.fail.pop((kind, n))

    def fetch_s2(self, grid, geoms, start, end):
        from markregister.adapters import cdse

        self._check("s2")
        self.calls.append(("s2", grid, list(geoms), start, end))
        out = []
        for d, day in sorted(self.days.items()):
            if not start <= d <= end:
                continue
            x, y = centers(grid)
            n = day.ndvi(x, y)
            red = 0.5 * (1 - n) / (1 + n)
            scl = day.scl(x, y) if day.scl else np.full(x.shape, VEG)
            bands = {"B04": red, "B05": red, "B08": np.full(x.shape, 0.5), "B11": red, "SCL": scl}
            bands |= {"B02": np.full(x.shape, day.blue), "B03": np.full(x.shape, day.green)}
            out.append(cdse.S2Scene(dato=d, bands=bands))
        return out

    def fetch_s1(self, grid, geoms, start, end):
        from markregister.adapters import cdse

        self._check("s1")
        self.calls.append(("s1", grid, list(geoms), start, end))
        shape = (grid.h, grid.w)
        return [
            cdse.S1Scene(dato=d, vh=np.full(shape, day.vh), vv=np.full(shape, day.vv))
            for d, day in sorted(self.days.items())
            if start <= d <= end
        ]

    def s2_calls(self):
        return [c for c in self.calls if c[0] == "s2"]


@pytest.fixture
def farm(db, S, monkeypatch):
    """Fields 1 and 2 lie 100 m apart, field 3 is 20 km away; all in 2026."""
    monkeypatch.setattr(S, "FIRST_DAY", date(2026, 1, 1))
    f1 = marker.create_field(db, 2026, "1", "Bakken", rect(0, 0, 100, 100), confirm_overlap=True)
    f2 = marker.create_field(db, 2026, "2", "Engen", rect(200, 0, 100, 100), confirm_overlap=True)
    f3 = marker.create_field(db, 2026, "3", "Kæret", rect(20_000, 0, 100, 100), True)
    db.flush()
    farm = db.scalar(select(Bedrift))
    farm.ids = {"1": f1.mark_id, "2": f2.mark_id, "3": f3.mark_id}
    return farm


def rows(db, kilde="s2"):
    from markregister.models import SatellitBillede

    return db.scalar(
        select(func.count()).select_from(SatellitBillede).where(SatellitBillede.kilde == kilde)
    )


# --- the pieces --------------------------------------------------------------------------------


def test_fields_close_together_share_a_cluster_far_ones_do_not(S):
    items = [(1, rect(0, 0, 100, 100)), (2, rect(300, 0, 100, 100)), (3, rect(20_000, 0, 50, 50))]
    items.append((4, rect(3_000, 0, 100, 100)))  # 2.6 km from field 2: same cluster
    assert S.clusters(items, gap_m=5_000) == [[1, 2, 4], [3]]


def test_the_grid_is_on_whole_10_m_and_covers_the_fields(S):
    g = S.grid_for([rect(3, 7, 100, 50), rect(150, 0, 20, 20)])
    assert g.x0 % 10 == 0 and g.y0 % 10 == 0
    assert g.x0 <= X0 + 3 and g.y0 >= Y0 + 57
    assert g.x0 + 10 * g.w >= X0 + 170 and g.y0 - 10 * g.h <= Y0 + 0
    assert g.w * g.h < 25 * 10  # no more than the bounding box, rounded out


def test_indices_from_the_bands_and_clouds_as_no_data_per_pixel(S):
    b = {
        "B04": np.array([[0.1, 0.1, 0.1, 0.1]]),
        "B05": np.array([[0.2, 0.2, 0.2, 0.2]]),
        "B08": np.array([[0.5, 0.5, 0.5, 0.5]]),
        "B11": np.array([[0.3, 0.3, 0.3, 0.3]]),
        "SCL": np.array([[VEG, SOIL, SHADOW, CLOUD]]),
    }
    i = S.indices(b)
    assert i["ndvi"][0, 0] == pytest.approx(0.4 / 0.6)
    assert i["ndre"][0, 1] == pytest.approx(0.3 / 0.7)
    assert i["ndmi"][0, 0] == pytest.approx(0.2 / 0.8)
    for k in ("ndvi", "ndre", "ndmi"):
        assert not np.isnan(i[k][0, :2]).any() and np.isnan(i[k][0, 2:]).all()


def test_a_raster_goes_into_postgis_and_back(db, S):
    g = S.Grid(x0=X0, y0=Y0 + 30, w=4, h=3)
    nd = np.linspace(-0.2, 0.9, 12).reshape(3, 4)
    nd[1, 2] = np.nan
    bands = {"ndvi": nd, "ndre": nd / 2, "ndmi": -nd}
    wkb = S.to_raster(g, bands)
    db.execute(text("CREATE EXTENSION IF NOT EXISTS postgis_raster"))
    r = text("CAST(CAST(:w AS bytea) AS raster)")
    q = f"SELECT ST_Width({r}), ST_Height({r}), ST_NumBands({r}), ST_SRID({r}), "
    q += f"ST_Value({r}, 1, ST_SetSRID(ST_Point(:x, :y), 25832))"
    w, h, n, srid, v = db.execute(text(q), {"w": wkb, "x": X0 + 15, "y": Y0 + 25}).one()
    assert (w, h, n, srid) == (4, 3, 3, 25832)
    assert v == pytest.approx(nd[0, 1], abs=1e-4)  # row 0 is the top row
    g2, back = S.from_raster(wkb)
    assert (g2.x0, g2.y0, g2.w, g2.h) == (X0, Y0 + 30, 4, 3)
    assert np.isnan(back["ndvi"][1, 2]) and np.allclose(back["ndre"][0], nd[0] / 2, atol=1e-4)


def test_edge_pixels_are_left_out_and_a_narrow_strip_is_too_small(S):
    field = rect(0, 0, 100, 100)
    g = S.grid_for([field])
    assert S.inner_pixels(g, field).sum() == 64  # 8 x 8: a pixel must lie 10 m inside the edge
    strip = rect(0, 0, 25, 500)
    assert S.inner_pixels(S.grid_for([strip]), strip).sum() < S.MIN_PIXELS


def test_the_openeo_errors_become_ours(C):
    from openeo.rest import OpenEoApiError

    def api(status):
        return OpenEoApiError(http_status_code=status, code="X", message="nej")

    assert isinstance(C.translate(api(401)), C.AuthError)
    assert isinstance(C.translate(api(403)), C.AuthError)
    assert isinstance(C.translate(api(402)), C.QuotaError)
    assert isinstance(C.translate(api(429)), C.QuotaError)
    assert isinstance(C.translate(api(500)), C.ServiceError)
    assert isinstance(C.translate(requests.Timeout("slow")), C.ServiceError)
    assert all(issubclass(e, C.CdseError) for e in (C.AuthError, C.QuotaError, C.ServiceError))


def test_without_keys_it_says_how_to_get_them(S):
    from markregister.config import Settings

    with pytest.raises(S.NotConfigured, match="OAuth"):
        S.make_adapter(Settings(cdse_client_id=None, cdse_client_secret=None))


# --- fetching ----------------------------------------------------------------------------------


def test_the_whole_farm_per_cluster_from_the_first_day_then_only_what_is_new(db, farm, S):
    """After the first run, each run fetches from three days before the last one again (PO
    2026-12-09), for pictures Copernicus finished after that run; the days are not doubled."""
    fake = FakeCdse({D1: Day(everywhere(0.5)), D2: Day(everywhere(0.6)), D3: Day(everywhere(0.7))})
    r = S.refresh(db, farm, adapter=fake, today=date(2026, 5, 8))
    calls = fake.s2_calls()
    assert len(calls) == 2  # fields 1 + 2 together, field 3 alone
    assert sorted(len(c[2]) for c in calls) == [1, 2]
    assert all((c[3], c[4]) == (date(2026, 1, 1), date(2026, 5, 8)) for c in calls)
    assert all(type(g).__name__ in ("Polygon", "MultiPolygon") for c in calls for g in c[2])
    assert r.fejl == [] and rows(db) == 2 * 2 and rows(db, "s1") == 2 * 2
    fake.calls.clear()
    S.refresh(db, farm, adapter=fake, today=date(2026, 5, 12))
    assert [(c[3], c[4]) for c in fake.s2_calls()] == [(date(2026, 5, 6), date(2026, 5, 12))] * 2
    assert rows(db) == 2 * 3
    fake.calls.clear()
    S.refresh(db, farm, adapter=fake, today=date(2026, 5, 12))  # again the same day
    assert [(c[3], c[4]) for c in fake.s2_calls()] == [(date(2026, 5, 10), date(2026, 5, 12))] * 2
    assert rows(db) == 2 * 3 and rows(db, "s1") == 2 * 3


def test_years_before_the_first_boundaries_use_the_first_ones(db, farm, S, monkeypatch):
    """PO 2026-12-09: the fields have boundaries from 2026 on; earlier years use those."""
    monkeypatch.setattr(S, "FIRST_DAY", date(2025, 1, 1))
    last_year = date(2025, 6, 1)
    fake = FakeCdse({last_year: Day(everywhere(0.4)), D1: Day(everywhere(0.7))})
    S.refresh(db, farm, adapter=fake, today=date(2026, 5, 8))
    spans = sorted((c[3], c[4]) for c in fake.s2_calls())
    year_2025 = (date(2025, 1, 1), date(2025, 12, 31))
    assert spans == [year_2025] * 2 + [(date(2026, 1, 1), date(2026, 5, 8))] * 2  # two clusters
    m = farm.ids["1"]
    assert [(f.dato, round(f.middel, 2)) for f in S.field_series(db, m, 2025)] == [(last_year, 0.4)]
    assert S.earlier_seasons(db, m, 2026, "ndvi") == [2025]
    assert not S.too_small(db, m, 2025)


def test_a_day_is_kept_when_any_pixel_of_a_field_is_clear(db, farm, S):
    all_cloud = Day(everywhere(0.5), scl=lambda x, y: np.full(x.shape, CLOUD))
    fifth = Day(everywhere(0.5), scl=lambda x, y: np.where(x < X0 + 20, VEG, CLOUD))
    fake = FakeCdse({D1: all_cloud, D2: fifth})
    S.refresh(db, farm, adapter=fake, today=date(2026, 5, 8))
    from markregister.models import SatellitBillede

    days = set(db.scalars(select(SatellitBillede.dato).where(SatellitBillede.kilde == "s2")))
    assert days == {D2}


def test_a_changed_boundary_fetches_its_season_again(db, farm, S):
    fake = FakeCdse({D1: Day(everywhere(0.5)), D2: Day(everywhere(0.6))})
    S.refresh(db, farm, adapter=fake, today=date(2026, 5, 8))
    marker.change_boundary(db, farm.ids["1"], 2026, rect(0, 0, 100, 150))
    db.flush()
    fake.calls.clear()
    S.refresh(db, farm, adapter=fake, today=date(2026, 5, 8))
    again = [c for c in fake.s2_calls() if len(c[2]) == 2]
    assert [(c[3], c[4]) for c in again] == [(date(2026, 1, 1), date(2026, 5, 8))]
    alone = [(c[3], c[4]) for c in fake.s2_calls() if len(c[2]) == 1]
    assert alone == [(date(2026, 5, 6), date(2026, 5, 8))]  # field 3: only the last three days
    assert rows(db) == 2 * 2  # the old pictures of fields 1 + 2 are replaced, not kept as well


def test_a_cluster_that_fails_does_not_stop_the_others(db, farm, S, C):
    fake = FakeCdse({D1: Day(everywhere(0.5))}, fail={("s2", 0): C.ServiceError("nede")})
    r = S.refresh(db, farm, adapter=fake, today=date(2026, 5, 8))
    assert len(r.fejl) == 1 and "nede" in r.fejl[0] and not r.stoppet
    assert rows(db) == 1  # the other cluster came home
    fake.calls.clear()
    S.refresh(db, farm, adapter=fake, today=date(2026, 5, 8))
    starts = sorted(c[3] for c in fake.s2_calls())
    assert starts == [date(2026, 1, 1), date(2026, 5, 6)]  # tried again from the start
    assert rows(db) == 2


def test_an_interrupted_run_keeps_what_came_home_and_shows_while_running(db, farm, S):
    """Saved as it goes: the run is visible from the start, and each job's pictures are kept even
    if the run dies later (a restart, the PC going to sleep)."""
    from markregister.models import SatellitKoersel

    fake = FakeCdse({D1: Day(everywhere(0.5))}, fail={("s1", 0): RuntimeError("strømmen gik")})
    with pytest.raises(RuntimeError):
        S.refresh(db, farm, adapter=fake, today=date(2026, 5, 8))
    db.rollback()
    assert rows(db) == 1  # the first cluster's Sentinel-2 came home before the crash
    run = db.scalar(select(SatellitKoersel))
    assert run is not None and run.slut is None
    assert [k.split(":")[:2] for k in run.hentet] == [["2026", "s2"]]
    fake.calls.clear()
    S.refresh(db, farm, adapter=fake, today=date(2026, 5, 8))
    assert sorted(c[3] for c in fake.s2_calls()) == [date(2026, 1, 1), date(2026, 5, 6)]
    assert rows(db) == 2


def test_quota_used_up_stops_but_keeps_what_came_home(db, farm, S, C):
    from markregister.models import SatellitKoersel

    fake = FakeCdse({D1: Day(everywhere(0.5))}, fail={("s1", 0): C.QuotaError("kvote")})
    r = S.refresh(db, farm, adapter=fake, today=date(2026, 5, 8))
    assert r.stoppet and len(fake.s2_calls()) == 1  # the second cluster was not tried
    assert rows(db) == 1
    run = db.scalar(select(SatellitKoersel).order_by(SatellitKoersel.id.desc()))
    assert run.slut is not None and "kvote" in run.fejl


# --- reading -----------------------------------------------------------------------------------


@pytest.fixture
def fetched(db, farm, S):
    """Field 1 (x 0-100): day 1 NDVI 0.4 west / 0.8 east of x = 50; day 2 the same but the east
    half under cloud; day 3 clouds over the west half and 0.6 east."""
    split = west_east(0.4, 0.8, 50)
    east_cloud = lambda x, y: np.where(x < X0 + 50, VEG, CLOUD)  # noqa: E731
    west_cloud = lambda x, y: np.where(x < X0 + 50, CLOUD, VEG)  # noqa: E731
    fake = FakeCdse(
        {D1: Day(split), D2: Day(split, east_cloud), D3: Day(everywhere(0.6), west_cloud)}
    )
    S.refresh(db, farm, adapter=fake, today=date(2026, 5, 12))
    return farm


def test_a_points_series_is_the_mean_of_clear_pixels_within_10_m(db, fetched, S):
    m = fetched.ids["1"]
    east = S.point_series(db, m, X0 + 75, Y0 + 50, indeks="ndvi")
    assert [(d, round(v, 3)) for d, v in east] == [(D1, 0.8), (D3, 0.6)]  # day 2: cloud there
    west = S.point_series(db, m, X0 + 25, Y0 + 50, indeks="ndvi")
    assert [(d, round(v, 3)) for d, v in west] == [(D1, 0.4), (D2, 0.4)]


def test_radar_is_kept_in_db_and_read_as_vh_over_vv(db, fetched, S):
    s = S.point_series(db, fetched.ids["1"], X0 + 50, Y0 + 50, indeks="vh_vv", kilde="s1")
    assert [d for d, _ in s] == [D1, D2, D3]
    assert all(v == pytest.approx(-10.0, abs=0.01) for _, v in s)  # -20 dB minus -10 dB


def test_a_fields_mean_comes_with_how_much_of_it_was_seen(db, fetched, S):
    days = S.field_series(db, fetched.ids["1"], 2026, indeks="ndvi")
    got = [(d.dato, round(d.middel, 3), round(d.daekning, 2)) for d in days]
    # inner pixels: x 10-90; west 10-50 is 4 of 8 columns
    assert got == [(D1, 0.6, 1.0), (D2, 0.4, 0.5), (D3, 0.6, 0.5)]


def test_two_days_are_compared_on_the_pixels_seen_both_days(db, fetched, S):
    m1, m2, n = S.compare(db, fetched.ids["1"], D1, D3, indeks="ndvi")
    assert (round(m1, 3), round(m2, 3), n) == (0.8, 0.6, 32)  # only the east half; not 0.6 vs 0.6


def test_a_field_too_narrow_for_the_satellite_says_so(db, farm, S):
    m = marker.create_field(db, 2026, "9", "Striben", rect(500, 0, 25, 500), True).mark_id
    db.flush()
    assert S.too_small(db, m, 2026) and not S.too_small(db, farm.ids["1"], 2026)


def test_the_graph_shows_this_year_against_earlier_years(db, farm, S, monkeypatch):
    monkeypatch.setattr(S, "FIRST_DAY", date(2025, 1, 1))
    marker.create_field(db, 2025, "1", "Bakken", rect(0, 0, 100, 100), confirm_overlap=True)
    db.flush()
    last_year = date(2025, 5, 3)
    fake = FakeCdse({last_year: Day(everywhere(0.3)), D1: Day(everywhere(0.7))})
    S.refresh(db, farm, adapter=fake, today=date(2026, 5, 8))
    m = farm.ids["1"]
    assert S.earlier_seasons(db, m, 2026, "ndvi") == [2025]
    earlier = {2025: S.field_series(db, m, 2025, "ndvi")}
    g = S.chart(S.field_series(db, m, 2026, "ndvi"), 2026, "ndvi", 0.5, earlier)
    (t,) = g["tidligere"]
    x, y = (float(v) for v in t["line"].split(","))
    now_x = float(g["line"].split(",")[0])
    assert t["aar"] == 2025 and x > now_x  # 3 May 2025 sits just after 1 May on this year's axis
    assert y > float(g["line"].split(",")[1])  # 0.3 lies below 0.7


# --- pages -------------------------------------------------------------------------------------


@pytest.fixture
def web(client, user, app_db, S, monkeypatch):
    """A logged-in farm with field 1, fetched by the button with a fake Copernicus."""
    monkeypatch.setattr(S, "FIRST_DAY", date(2026, 1, 1))
    with Session(app_db) as db:
        m = marker.create_field(db, 2026, "1", "Bakken", rect(0, 0, 100, 100), True).mark_id
        db.commit()
    fake = FakeCdse({D1: Day(west_east(0.4, 0.8, 50)), D2: Day(everywhere(0.6))})
    monkeypatch.setattr(S, "make_adapter", lambda settings: fake)
    login(client, user)
    return m


def test_the_button_on_markdata_fetches_in_the_background(client, app_db, web):
    from markregister.models import SatellitKoersel

    page = client.get("/bedrift/markdata?saeson=2026")
    assert "Hent satellitdata" in page.text
    r = client.post("/bedrift/satellit/hent", data={"csrf_token": csrf_from(page)})
    assert r.status_code == 303 and "fejl" not in r.headers["location"]
    with Session(app_db) as db:
        run = db.scalar(select(SatellitKoersel))
        assert run.slut is not None and not run.fejl
        assert rows(db) == 2


def test_without_keys_the_button_explains(client, app_db, web, S, monkeypatch):
    def none(settings):
        raise S.NotConfigured("Opret en OAuth-klient ...")

    monkeypatch.setattr(S, "make_adapter", none)
    page = client.get("/bedrift/markdata?saeson=2026")
    r = client.post("/bedrift/satellit/hent", data={"csrf_token": csrf_from(page)})
    assert r.status_code == 303 and "fejl" in r.headers["location"]
    assert "OAuth" in client.get(r.headers["location"]).text


def test_the_satellite_page_has_map_days_coverage_and_the_source(client, web):
    client.post("/bedrift/satellit/hent", data={"csrf_token": csrf_from(client.get("/sessioner"))})
    page = client.get(f"/marker/{web}/satellit?saeson=2026")
    assert page.status_code == 200
    assert 'id="satkort"' in page.text
    assert "Contains modified Copernicus Sentinel data 2026" in page.text
    assert "100 % af marken set" in page.text
    days = client.get(f"/api/satellit/{web}/dage?saeson=2026&indeks=ndvi").json()
    assert [d["dato"] for d in days["dage"]] == ["2026-05-01", "2026-05-06"]
    (s, w), (n, e) = days["bounds"]
    assert s < n and w < e
    png = client.get(f"/satellit/{web}/billede/2026-05-01.png?indeks=ndvi")
    assert png.status_code == 200 and png.headers["content-type"] == "image/png"
    assert png.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_a_point_on_the_map_gives_its_series_and_can_be_kept(client, web):
    client.post("/bedrift/satellit/hent", data={"csrf_token": csrf_from(client.get("/sessioner"))})
    lon, lat = to_wgs84(Point(X0 + 75, Y0 + 50)).coords[0]
    s = client.get(f"/api/satellit/{web}/punkt?lat={lat}&lon={lon}&indeks=ndvi").json()
    assert [(p["dato"], round(p["v"], 2)) for p in s["serie"]] == [
        ("2026-05-01", 0.8),
        ("2026-05-06", 0.6),
    ]
    page = client.get(f"/marker/{web}/satellit?saeson=2026")
    r = client.post(
        f"/marker/{web}/satellit/punkter",
        data={"csrf_token": csrf_from(page), "navn": "Lavningen", "lat": lat, "lon": lon},
    )
    assert r.status_code == 303
    assert "Lavningen" in client.get(f"/marker/{web}/satellit?saeson=2026").text


def test_another_farm_cannot_read_the_pictures(client, web, app_db, app_engine):
    from markregister.db import use_farm

    client.post("/bedrift/satellit/hent", data={"csrf_token": csrf_from(client.get("/sessioner"))})
    with Session(app_db) as db:
        farm = db.scalar(select(Bedrift.id))
    with Session(app_engine) as db:
        use_farm(db, farm + 1, None)
        assert db.scalar(text("SELECT count(*) FROM satellit_billede")) == 0
        assert db.scalar(text("SELECT count(*) FROM satellit_koersel")) == 0
        use_farm(db, farm, None)
        assert db.scalar(text("SELECT count(*) FROM satellit_billede WHERE kilde = 's2'")) == 2


# --- in a browser ------------------------------------------------------------------------------


from tests.test_soegeliste import browser  # noqa: E402, F401 - the fixture


@pytest.fixture
def mapped(browser, client, user, app_db, web):  # noqa: F811
    import threading

    import uvicorn

    from markregister.main import app
    from tests.helpers import allow_code_reuse, code_for

    client.post("/bedrift/satellit/hent", data={"csrf_token": csrf_from(client.get("/sessioner"))})
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    url = f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, base_url=url)
    page = ctx.new_page()
    page.set_default_timeout(10_000)
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    allow_code_reuse(app_db, user)
    page.goto("/login")
    page.fill("input[name=email]", user.email)
    page.fill("input[name=kodeord]", user.password)
    page.click("main form button[type=submit]")
    page.fill("input[name=kode]", code_for(user.secret))
    page.click("main form button[type=submit]")
    page.wait_for_url("**/idag")
    page.goto(f"/marker/{web}/satellit?saeson=2026")
    yield page
    ctx.close()
    server.should_exit = True
    thread.join(10)


def test_click_the_map_see_the_series_and_turn_the_days(mapped):
    page = mapped
    page.wait_for_selector("#satkort img.leaflet-image-layer")
    first = page.inner_text("#satdag")
    box = page.locator("#satkort").bounding_box()
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.wait_for_selector("svg.satgraf polyline", state="attached")  # a flat line has no height
    page.click("button[data-naeste]")
    page.wait_for_function("(f) => document.querySelector('#satdag').innerText !== f", arg=first)
    assert page.errors == []


def test_math_is_sane():
    """Guard for the synthetic scenes: the red band for an NDVI of 0.6 with NIR 0.5."""
    red = 0.5 * (1 - 0.6) / (1 + 0.6)
    assert math.isclose((0.5 - red) / (0.5 + red), 0.6)
    assert mapping(rect(0, 0, 1, 1))["type"] == "Polygon"
