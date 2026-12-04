"""Terrain per field (V3): height, slope and hollows where water gathers (Danmarks Højdemodel).

The terrain model (DHM, 0.4 m) is fetched from Datafordeleren's WCS for the field's box at a
coarser cell (2 m, or more on big fields), as a plain 32-bit TIFF read here without a raster
library. Hollows: the terrain is filled up to its spill points (priority flood); where the filled
surface lies more than HOLLOW_M above the terrain, water stands after rain.
"""

import heapq
import struct
from dataclasses import dataclass
from decimal import Decimal

import httpx
import numpy as np
import shapely
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from markregister import omraader
from markregister.config import get_settings
from markregister.models import Mark, MarkTerraen, MarkVersion

WCS = "https://wcs.datafordeler.dk/DHMNedboer/dhm_wcs/1.0.0/WCS"
CELL_M = 2.0
MAX_CELLS = 600  # per side; bigger fields get bigger cells
HOLLOW_M = 0.2  # water deeper than this counts as a hollow
WORTH_CHECKING_PCT = (
    10  # hollows on this share of a field: worth looking at (drainage, extensification)
)


class TerrainError(RuntimeError):
    pass


def client() -> httpx.Client:
    return httpx.Client(timeout=120, headers={"User-Agent": "markregister"})


def read_float_tiff(data: bytes) -> np.ndarray:
    """An uncompressed single-band 32-bit float TIFF (as DHM's WCS sends it) as an array."""
    if data[:2] not in (b"II", b"MM"):
        raise TerrainError("Højdemodellen sendte ikke et TIFF-billede.")
    end = "<" if data[:2] == b"II" else ">"
    (ifd,) = struct.unpack(end + "I", data[4:8])
    (n,) = struct.unpack(end + "H", data[ifd : ifd + 2])
    tags = {}
    sizes = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 11: 4, 12: 8, 16: 8}
    codes = {1: "B", 2: "c", 3: "H", 4: "I", 11: "f", 12: "d", 16: "Q"}
    for i in range(n):
        tag, typ, count, value = struct.unpack(
            end + "HHII", data[ifd + 2 + 12 * i : ifd + 14 + 12 * i]
        )
        size = sizes.get(typ, 1) * count
        raw = (
            data[ifd + 10 + 12 * i : ifd + 14 + 12 * i] if size <= 4 else data[value : value + size]
        )
        if typ in codes:
            tags[tag] = struct.unpack(end + codes[typ] * count, raw[: sizes[typ] * count])
    width, height = tags[256][0], tags[257][0]
    if tags.get(259, (1,))[0] != 1 or tags.get(258, (32,))[0] != 32 or tags.get(339, (3,))[0] != 3:
        raise TerrainError("Højdemodellens billede er ikke ukomprimerede 32-bit kommatal.")
    chunks = [data[o : o + c] for o, c in zip(tags[273], tags[279], strict=True)]
    arr = np.frombuffer(b"".join(chunks), dtype=end + "f4")[: width * height]
    return arr.reshape(height, width).astype("float64")


def fetch_dem(bbox: tuple[float, float, float, float], http: httpx.Client | None = None):
    """(heights, cell size) for a box in EPSG:25832; row 0 is the north edge."""
    key = get_settings().datafordeler_api_key
    if not key:
        raise TerrainError("Datafordelerens API-nøgle mangler, så højdemodellen kan ikke hentes.")
    minx, miny, maxx, maxy = bbox
    cell = max(CELL_M, (maxx - minx) / MAX_CELLS, (maxy - miny) / MAX_CELLS)
    w, h = max(3, round((maxx - minx) / cell)), max(3, round((maxy - miny) / cell))
    http = http or client()
    r = http.get(WCS, params={
        "service": "WCS", "version": "1.0.0", "request": "GetCoverage", "coverage": "dhm_terraen",
        "crs": "EPSG:25832", "bbox": f"{minx},{miny},{minx + w * cell},{miny + h * cell}",
        "width": w, "height": h, "format": "GTiff", "apikey": key,
    })  # fmt: skip
    if r.status_code != 200:
        raise TerrainError(f"Højdemodellen svarede {r.status_code}.")
    dem = read_float_tiff(r.content)
    dem[(dem < -100) | (dem > 500)] = np.nan  # no data
    return dem, cell


def fill(dem: np.ndarray) -> np.ndarray:
    """The terrain filled to its spill points (priority flood from the edges)."""
    h, w = dem.shape
    filled = np.where(np.isnan(dem), -np.inf, dem).copy()
    done = np.zeros(dem.shape, dtype=bool)
    heap = []
    for r in range(h):
        for c in range(w):
            if r in (0, h - 1) or c in (0, w - 1) or np.isnan(dem[r, c]):
                heapq.heappush(heap, (filled[r, c], r, c))
                done[r, c] = True
    while heap:
        z, r, c = heapq.heappop(heap)
        for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            rr, cc = r + dr, c + dc
            if 0 <= rr < h and 0 <= cc < w and not done[rr, cc]:
                done[rr, cc] = True
                filled[rr, cc] = max(filled[rr, cc], z)
                heapq.heappush(heap, (filled[rr, cc], rr, cc))
    return np.where(np.isnan(dem), np.nan, filled)


@dataclass
class Terrain:
    celle_m: float
    hoejde_middel: float
    hoejde_min: float
    hoejde_max: float
    haeldning_middel_pct: float
    haeldning_max_pct: float
    lavning_pct: float
    lavning_ha: float
    lavning_dybde_m: float


def analyse(dem: np.ndarray, cell: float, inside: np.ndarray) -> Terrain:
    """Numbers for the cells inside the field (the whole box takes part in the flood)."""
    gy, gx = np.gradient(dem, cell)
    slope = np.hypot(gx, gy) * 100
    depth = fill(dem) - dem
    ok = inside & ~np.isnan(dem)
    if not ok.any():
        raise TerrainError("Højdemodellen har ingen data inden for marken.")
    hollow = ok & (depth > HOLLOW_M)
    n = ok.sum()
    return Terrain(
        celle_m=round(cell, 1),
        hoejde_middel=round(float(np.nanmean(dem[ok])), 2),
        hoejde_min=round(float(np.nanmin(dem[ok])), 2),
        hoejde_max=round(float(np.nanmax(dem[ok])), 2),
        haeldning_middel_pct=round(float(np.nanmean(slope[ok])), 1),
        haeldning_max_pct=round(float(np.nanpercentile(slope[ok], 98)), 1),  # not one odd cell
        lavning_pct=round(float(hollow.sum() / n * 100), 1),
        lavning_ha=round(float(hollow.sum() * cell * cell / 10_000), 2),
        lavning_dybde_m=round(float(depth[ok].max()), 2),
    )


def for_field(db: Session, version: MarkVersion, http: httpx.Client | None = None) -> MarkTerraen:
    shape = omraader.to_shape(version.geometri)
    minx, miny, maxx, maxy = shape.bounds
    pad = 20  # a margin, so water leaving the field is seen
    dem, cell = fetch_dem((minx - pad, miny - pad, maxx + pad, maxy + pad), http)
    h, w = dem.shape
    xs = (minx - pad) + (np.arange(w) + 0.5) * cell
    ys = (miny - pad) + (h - np.arange(h) - 0.5) * cell  # row 0 is north
    gx, gy = np.meshgrid(xs, ys)
    inside = shapely.contains_xy(shape, gx, gy)
    t = analyse(dem, cell, inside)
    values = {k: Decimal(str(v)) for k, v in t.__dict__.items()}
    stmt = insert(MarkTerraen).values(mark_version_id=version.id, **values)
    db.execute(stmt.on_conflict_do_update(index_elements=["mark_version_id"], set_=values))
    db.flush()
    return db.get(MarkTerraen, version.id)


@dataclass
class FieldTerrain:
    version_id: int
    marknr: str
    navn: str | None
    areal_ha: float
    t: MarkTerraen | None
    vaerd_at_undersoege: str | None  # why, when hollows cover much of it


def per_field(db: Session, saeson: int) -> list[FieldTerrain]:
    rows = db.execute(
        select(MarkVersion, Mark.marknr, Mark.navn)
        .join(Mark, Mark.id == MarkVersion.mark_id)
        .where(MarkVersion.saeson == saeson)
        .order_by(Mark.marknr)
    ).all()
    out = []
    for v, nr, navn in rows:
        t = db.get(MarkTerraen, v.id)
        why = None
        if (
            t is not None
            and t.lavning_pct is not None
            and float(t.lavning_pct) >= WORTH_CHECKING_PCT
        ):
            why = (
                f"Vand samles på {float(t.lavning_pct):.0f} % af marken "
                f"({float(t.lavning_ha):.2f} ha). "
                "Tjek dræn, eller om den våde del egner sig til ekstensivering."
            )
        out.append(FieldTerrain(v.id, nr, navn, float(v.areal_ha or 0), t, why))
    return out
