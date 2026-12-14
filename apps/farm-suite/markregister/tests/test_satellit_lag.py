"""Satellite pictures as layers (V7b): true and false colour per day, a layer picker and opacity on
the map, and a map of the whole farm. A fake Copernicus as in test_satellit.py.

Fixed scale, the same every day: visible bands (blue, green, red) from reflectance 0-0.3 and near
infrared from 0-0.6 to 0-255 in the picture, so two days can be compared by eye.
"""

import io
import time
from datetime import date

import numpy as np
import pytest
from PIL import Image
from sqlalchemy import select

from tests.geofixtures import X0
from tests.helpers import csrf_from
from tests.test_satellit import (  # noqa: F401 - fixtures
    CLOUD,
    D1,
    D2,
    VEG,
    C,
    Day,
    FakeCdse,
    S,
    everywhere,
    farm,
    rows,
    web,
    west_east,
)
from tests.test_satellit import mapped as field_page  # noqa: F401 - the fixture
from tests.test_soegeliste import browser  # noqa: F401 - the fixture

RED_06 = 0.5 * (1 - 0.6) / (1 + 0.6)  # the red band the fake gives for an NDVI of 0.6


def png(data: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(data)).convert("RGBA"))


def close(pixel, expected, tol=2):
    return all(abs(int(a) - b) <= tol for a, b in zip(pixel, expected, strict=False))


@pytest.fixture
def coloured(db, farm, S):  # noqa: F811
    """Day 1: NDVI 0.6 everywhere. Day 2: the east half (x >= 50) under cloud."""
    east_cloud = lambda x, y: np.where(x < X0 + 50, VEG, CLOUD)  # noqa: E731
    fake = FakeCdse({D1: Day(everywhere(0.6)), D2: Day(everywhere(0.6), east_cloud)})
    S.refresh(db, farm, adapter=fake, today=date(2026, 5, 8))
    return farm


def test_true_and_false_colour_are_kept_per_day_with_clouds_transparent(db, coloured, S):  # noqa: F811
    assert (
        rows(db, "rgb") == 2 + 1
    )  # fields 1 + 2 both days; field 3 lies east, under cloud on day 2
    m = coloured.ids["1"]
    true = png(S.picture(db, m, D1, "rgb"))
    expected = (RED_06 / 0.3 * 255, 0.08 / 0.3 * 255, 0.04 / 0.3 * 255, 255)
    assert close(true[5, 5], expected[:3]) and true[5, 5][3] > 0
    false = png(S.picture(db, m, D1, "falsk"))
    assert close(false[5, 5], (0.5 / 0.6 * 255, RED_06 / 0.3 * 255, 0.08 / 0.3 * 255))
    cloudy = png(S.picture(db, m, D2, "rgb"))
    assert cloudy[5, 1][3] > 0 and cloudy[5, 8][3] == 0  # west seen, east under cloud


def test_the_colour_scale_is_the_same_every_day(db, farm, S):  # noqa: F811
    darker_east = west_east(0.6, 0.0, 50)  # the east half bare (red 0.5, beyond the scale)
    fake = FakeCdse({D1: Day(everywhere(0.6)), D2: Day(darker_east)})
    S.refresh(db, farm, adapter=fake, today=date(2026, 5, 8))
    m = farm.ids["1"]
    a, b = png(S.picture(db, m, D1, "rgb")), png(S.picture(db, m, D2, "rgb"))
    assert close(a[5, 1], b[5, 1][:3])  # the west half looks the same on both days
    assert b[5, 8][0] == 255  # bright red is clipped, not rescaled


def test_days_fetched_before_colour_are_fetched_once_more(db, coloured, S):  # noqa: F811
    """Pictures from before V7b have no colour: the next run fetches Sentinel-2 from the start."""
    from sqlalchemy import delete

    from markregister.models import SatellitBillede, SatellitKoersel

    db.execute(delete(SatellitBillede).where(SatellitBillede.kilde == "rgb"))
    for run in db.scalars(select(SatellitKoersel)):
        run.hentet = {k: v for k, v in run.hentet.items() if ":rgb:" not in k}
    db.flush()
    fake = FakeCdse({D1: Day(everywhere(0.6)), D2: Day(everywhere(0.6))})
    S.refresh(db, coloured, adapter=fake, today=date(2026, 5, 8))
    assert sorted(c[3] for c in fake.s2_calls()) == [date(2026, 1, 1)] * 2
    assert rows(db, "rgb") == 2 * 2 and rows(db) == 2 * 2  # colour back, indices not doubled
    fake.calls.clear()
    S.refresh(db, coloured, adapter=fake, today=date(2026, 5, 8))
    assert sorted(c[3] for c in fake.s2_calls()) == [date(2026, 5, 6)] * 2  # then only the new


def test_the_farm_map_has_every_field_and_the_days_any_field_has(db, coloured, S):  # noqa: F811
    days = S.farm_days(db, 2026, "ndvi")
    assert [d["dato"] for d in days["dage"]] == ["2026-05-01", "2026-05-06"]
    (s, w), (n, e) = days["bounds"]
    assert s < n and w < e
    img = png(S.farm_picture(db, 2026, D1, "ndvi"))
    fields = [S.field_geom(db, coloured.ids[k], 2026) for k in ("1", "2", "3")]
    grid = S.grid_for(fields)
    assert img.shape[:2] == (grid.h, grid.w)
    col3 = (int(fields[2].centroid.x) - grid.x0) // 10  # field 3, 20 km away, is there too
    row = (grid.y0 - int(fields[2].centroid.y)) // 10
    assert img[row, col3][3] > 0
    assert img[row, (int(fields[0].centroid.x) - grid.x0) // 10 + 10][3] == 0  # 100 m east: between


# --- pages -------------------------------------------------------------------------------------


def test_the_farm_satellite_page_and_its_data(client, web):  # noqa: F811
    client.post("/bedrift/satellit/hent", data={"csrf_token": csrf_from(client.get("/sessioner"))})
    page = client.get("/bedrift/satellit?saeson=2026")
    assert page.status_code == 200 and 'id="bedriftsatkort"' in page.text
    assert "Contains modified Copernicus Sentinel data 2026" in page.text
    assert f"/marker/{web}/satellit" in page.text  # a click on a field opens its page
    days = client.get("/api/satellit/bedrift/dage?saeson=2026&indeks=rgb").json()
    assert [d["dato"] for d in days["dage"]] == ["2026-05-01", "2026-05-06"]
    r = client.get("/satellit/bedrift/billede/2026-05-01.png?saeson=2026&indeks=falsk")
    assert r.status_code == 200 and r.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_an_empty_farm_satellite_page_says_how_to_fetch(client, user):
    from tests.helpers import login

    login(client, user)
    page = client.get("/bedrift/satellit?saeson=2026")
    assert page.status_code == 200 and "Hent satellitdata" in page.text


# --- in a browser ------------------------------------------------------------------------------


def test_pick_a_layer_and_its_opacity_and_keep_it_while_turning_days(field_page):  # noqa: F811
    page = field_page
    page.wait_for_selector("#satkort img.leaflet-image-layer")
    page.select_option("#satlag", "rgb")
    img = "#satkort img.leaflet-image-layer"
    page.wait_for_function(f"() => document.querySelector('{img}').src.includes('indeks=rgb')")
    page.fill("#satgennemsigtig", "40")
    page.dispatch_event("#satgennemsigtig", "input")
    assert (
        page.eval_on_selector("#satkort img.leaflet-image-layer", "i => i.style.opacity") == "0.4"
    )
    first = page.inner_text("#satdag")
    page.click("button[data-naeste]")
    page.wait_for_function("(f) => document.querySelector('#satdag').innerText !== f", arg=first)
    src = page.eval_on_selector("#satkort img.leaflet-image-layer", "i => i.src")
    assert "indeks=rgb" in src
    assert page.errors == []


def test_the_farm_map_turns_days(field_page):  # noqa: F811
    page = field_page
    page.goto("/bedrift/satellit?saeson=2026")
    page.wait_for_selector("#bedriftsatkort img.leaflet-image-layer")
    first = page.inner_text("#satdag")
    page.click("button[data-naeste]")
    page.wait_for_function("(f) => document.querySelector('#satdag').innerText !== f", arg=first)
    time.sleep(0.2)
    assert page.errors == []
