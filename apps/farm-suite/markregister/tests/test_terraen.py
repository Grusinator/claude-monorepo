"""Terrain per field (V3): the TIFF reader, slope, hollows (priority flood), and the page."""

import struct

import httpx
import numpy as np
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import marker, terraen
from markregister.config import Settings
from markregister.models import MarkTerraen
from tests.geofixtures import rect
from tests.helpers import csrf_from, login


def write_tiff(arr: np.ndarray) -> bytes:
    """A minimal uncompressed little-endian float32 TIFF, as DHM's WCS sends."""
    h, w = arr.shape
    pixels = arr.astype("<f4").tobytes()
    tags = [
        (256, 3, 1, w),
        (257, 3, 1, h),
        (258, 3, 1, 32),
        (259, 3, 1, 1),
        (262, 3, 1, 1),
        (273, 4, 1, 0),
        (277, 3, 1, 1),
        (278, 3, 1, h),
        (279, 4, 1, len(pixels)),
        (339, 3, 1, 3),
    ]
    ifd_size = 2 + 12 * len(tags) + 4
    data_at = 8 + ifd_size
    out = b"II" + struct.pack("<HI", 42, 8) + struct.pack("<H", len(tags))
    for tag, typ, count, value in tags:
        value = data_at if tag == 273 else value
        packed = struct.pack("<H", value) + b"\0\0" if typ == 3 else struct.pack("<I", value)
        out += struct.pack("<HHI", tag, typ, count) + packed
    return out + struct.pack("<I", 0) + pixels


def bowl(h=60, w=60, depth=1.0) -> np.ndarray:
    """A flat field at 50 m with a pit (10 x 10 cells) in the middle."""
    dem = np.full((h, w), 50.0)
    dem[h // 2 - 5 : h // 2 + 5, w // 2 - 5 : w // 2 + 5] -= depth
    return dem


def test_the_tiff_reader_round_trip():
    dem = np.arange(12, dtype=float).reshape(3, 4) / 4
    assert np.allclose(terraen.read_float_tiff(write_tiff(dem)), dem)
    with pytest.raises(terraen.TerrainError, match="ikke et TIFF"):
        terraen.read_float_tiff(b"<html>")


def test_slope_and_hollows():
    xs = np.arange(50) * 2.0
    plane = np.tile(xs * 0.05, (50, 1))  # rises 5 cm per m
    inside = np.ones(plane.shape, dtype=bool)
    t = terraen.analyse(plane, 2.0, inside)
    assert (t.haeldning_middel_pct, t.lavning_pct) == (5.0, 0.0)
    filled = terraen.fill(bowl())
    assert filled[30, 30] == 50.0  # the pit fills to its rim
    t = terraen.analyse(bowl(), 2.0, np.ones((60, 60), dtype=bool))
    assert (t.lavning_pct, t.lavning_ha, t.lavning_dybde_m) == (2.8, 0.04, 1.0)  # 100 of 3600 cells


def fake_wcs(request: httpx.Request) -> httpx.Response:
    p = request.url.params
    assert p["coverage"] == "dhm_terraen" and p["apikey"] == "test-key"
    return httpx.Response(
        200, content=write_tiff(bowl(int(p["height"]), int(p["width"]), depth=0.5))
    )


@pytest.fixture
def wcs(monkeypatch):
    monkeypatch.setattr(
        terraen, "client", lambda: httpx.Client(transport=httpx.MockTransport(fake_wcs))
    )
    monkeypatch.setattr(terraen, "get_settings", lambda: Settings(datafordeler_api_key="test-key"))


def test_terrain_for_a_field_is_stored_and_flagged(db, wcs, monkeypatch):
    v = marker.create_field(db, 2026, "1", "Mosen", rect(0, 0, 40, 40), confirm_overlap=True)
    monkeypatch.setattr(terraen, "WORTH_CHECKING_PCT", 5)
    t = terraen.for_field(db, v)
    assert float(t.celle_m) == 2.0 and float(t.lavning_dybde_m) == 0.5 and float(t.lavning_pct) > 5
    (row,) = terraen.per_field(db, 2026)
    assert row.t is not None and row.vaerd_at_undersoege.startswith("Vand samles på")


def test_terrain_page(client, user, app_db, wcs):
    with Session(app_db) as db:
        marker.create_field(db, 2026, "1", "Mosen", rect(0, 0, 40, 40), confirm_overlap=True)
        db.commit()
    login(client, user)
    page = client.get("/bedrift/terraen?saeson=2026")
    assert page.status_code == 200 and "ikke beregnet" in page.text
    r = client.post("/bedrift/terraen/beregn?saeson=2026", data={"csrf_token": csrf_from(page)})
    assert r.status_code == 303 and "fejl" not in r.headers["location"]
    page = client.get("/bedrift/terraen?saeson=2026").text
    assert "ikke beregnet" not in page and "0,5 m" in page
    with Session(app_db) as db:
        assert db.scalar(select(MarkTerraen)) is not None
    assert 'href="/bedrift/terraen?saeson=' in client.get("/bedrift?aar=2026").text
