"""Satellite data per field (V7): the crop's state from Sentinel-2 and Sentinel-1.

Fields lying within 5 km of each other form a cluster; each cluster is fetched as one job per source
(adapters/cdse.py) and kept as one PostGIS raster per day on a fixed 10 m grid in EPSG:25832. Clouds
are "no data" per pixel, so a day with only a fifth of a field clear is still kept. A point's time
series is the mean of the clear pixels within 10 m of it. A field's mean leaves out pixels less than
10 m inside the edge and always comes with how much of the field was seen; two days are compared on
the pixels seen both days. A season here is the calendar year.
"""

from __future__ import annotations

import hashlib
import io
import struct
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

import numpy as np
import shapely
from geoalchemy2.shape import from_shape, to_shape
from pyproj import Transformer
from shapely.geometry import Point
from sqlalchemy import LargeBinary, cast, delete, exists, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from markregister.adapters import cdse
from markregister.models import (
    Bedrift,
    Mark,
    MarkVersion,
    SatellitBillede,
    SatellitKoersel,
    SatellitPunkt,
)

FIRST_DAY = date(2024, 1, 1)
CLUSTER_GAP_M = 5_000
RES = 10  # m
EDGE_M = 10  # a field's mean leaves out pixels whose centre is closer to the edge than this
NEAR_M = 10  # a point's value: the clear pixels with their centre this close
REFETCH_DAYS = 3  # the last days are fetched again: Copernicus finishes some pictures later
MIN_PIXELS = 10  # fewer inner pixels: the field is too small or narrow for the satellite
CLEAR_SCL = (4, 5)  # Sentinel-2's own classes: vegetation, bare soil
SRID = 25832
NODATA = -9999.0
S2_BANDS = ("ndvi", "ndre", "ndmi")
S1_BANDS = ("vh", "vv")
RGB_BANDS = ("blaa", "groen", "roed", "nir")  # 8-bit, 1-255 over a fixed scale, 0 = no data (V7b)
RGB_SCALE = {"blaa": 0.3, "groen": 0.3, "roed": 0.3, "nir": 0.6}  # reflectance shown as full colour
COLOURS = {  # picture layers in colour: their red, green and blue channels
    "rgb": ("Farvebillede", ("roed", "groen", "blaa"), "Som øjet ser det, 10 m pixels."),
    "falsk": (
        "Falsk farve",
        ("nir", "roed", "groen"),
        "Nær-infrarød som rød: sund vækst er kraftig rød, bar jord grålig, vand mørkt.",
    ),
}
ATTRIBUTION = "Contains modified Copernicus Sentinel data {year}"


@dataclass(frozen=True)
class Index:
    navn: str
    kilde: str
    lo: float  # colour and graph range
    hi: float
    lys: tuple[int, int, int]  # the colour at lo ... hi (one hue, light to dark)
    moerk: tuple[int, int, int]
    forklaring: str


INDICES = {
    "ndvi": Index(
        "NDVI", "s2", 0.0, 1.0, (247, 244, 214), (0, 90, 50),
        "Grøn biomasse. Bar jord ca. 0,1–0,2, tæt afgrøde 0,8–0,9.",
    ),
    "ndre": Index(
        "NDRE", "s2", 0.0, 0.7, (247, 244, 214), (0, 90, 50),
        "Klorofyl og kvælstof; mætter senere end NDVI i en tæt afgrøde.",
    ),
    "ndmi": Index(
        "NDMI", "s2", -0.3, 0.6, (240, 236, 220), (20, 70, 150),
        "Vand i bladene. Lavt eller faldende kan betyde tørkestress.",
    ),
    "vh_vv": Index(
        "Radar VH/VV", "s1", -20.0, -5.0, (235, 235, 235), (40, 40, 40),
        "Radar gennem skyer (dB). Stiger, når afgrøden bliver høj og tæt; falder ved høst.",
    ),
}  # fmt: skip


class SatelliteError(Exception):
    pass


class NotConfigured(SatelliteError):
    pass


@dataclass(frozen=True)
class Grid:
    """x0, y0: top-left corner (EPSG:25832, whole 10 m); w x h pixels of 10 m; row 0 is north."""

    x0: int
    y0: int
    w: int
    h: int

    def centres(self) -> tuple[np.ndarray, np.ndarray]:
        xs = self.x0 + RES / 2 + RES * np.arange(self.w)
        ys = self.y0 - RES / 2 - RES * np.arange(self.h)
        return np.meshgrid(xs, ys)

    def bounds_wgs84(self) -> list[list[float]]:
        to_wgs = Transformer.from_crs(SRID, 4326, always_xy=True).transform
        xs = (self.x0, self.x0 + RES * self.w)
        ys = (self.y0 - RES * self.h, self.y0)
        lon, lat = zip(*(to_wgs(x, y) for x in xs for y in ys), strict=True)
        return [[min(lat), min(lon)], [max(lat), max(lon)]]  # all four corners: UTM is not square


@dataclass
class Result:
    billeder: int = 0
    fejl: list[str] = field(default_factory=list)
    stoppet: bool = False


@dataclass
class FieldDay:
    dato: date
    middel: float
    daekning: float  # share of the field's inner pixels that were clear
    pixels: int


# --- the pieces --------------------------------------------------------------------------------


def make_adapter(settings):
    if not (settings.cdse_client_id and settings.cdse_client_secret):
        raise NotConfigured(
            "Satellitdata kræver en OAuth-klient fra Copernicus Data Space: log ind på "
            "dataspace.copernicus.eu, opret en OAuth-klient under brugerindstillinger, og sæt "
            "MARKREGISTER_CDSE_CLIENT_ID og MARKREGISTER_CDSE_CLIENT_SECRET i .env."
        )
    return cdse.Cdse(settings.cdse_client_id, settings.cdse_client_secret)


def clusters(items, gap_m: float = CLUSTER_GAP_M) -> list[list[int]]:
    """Fields (id, geometry) closer than gap_m to each other, directly or through others."""
    items = list(items)
    parent = list(range(len(items)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            if items[i][1].distance(items[j][1]) < gap_m:
                parent[root(i)] = root(j)
    groups: dict[int, list] = {}
    for i, (key, _) in enumerate(items):
        groups.setdefault(root(i), []).append(key)
    return sorted((sorted(g) for g in groups.values()), key=lambda g: g[0])


def grid_for(geoms) -> Grid:
    minx, miny, maxx, maxy = shapely.union_all(list(geoms)).bounds
    x0 = int(np.floor(minx / RES)) * RES
    y0 = int(np.ceil(maxy / RES)) * RES
    w = int(np.ceil((maxx - x0) / RES))
    h = int(np.ceil((y0 - miny) / RES))
    return Grid(x0=x0, y0=y0, w=max(w, 1), h=max(h, 1))


def indices(b: dict) -> dict[str, np.ndarray]:
    """NDVI, NDRE and NDMI from Sentinel-2's bands; pixels that are not vegetation or bare soil
    (cloud, shadow, snow, water ...) are NaN."""
    nir = np.asarray(b["B08"], dtype=np.float64)
    clear = np.isin(np.asarray(b["SCL"]), CLEAR_SCL)

    def nd(other):
        other = np.asarray(other, dtype=np.float64)
        with np.errstate(divide="ignore", invalid="ignore"):
            v = (nir - other) / (nir + other)
        v[~clear | ~np.isfinite(v)] = np.nan
        return v

    return {"ndvi": nd(b["B04"]), "ndre": nd(b["B05"]), "ndmi": nd(b["B11"])}


def colours(b: dict) -> dict[str, np.ndarray]:
    """Blue, green, red and near infrared on the fixed scale (1-255, the same every day), NaN where
    not clear, so two days can be compared by eye."""
    clear = np.isin(np.asarray(b["SCL"]), CLEAR_SCL)
    out = {}
    for name, band in zip(RGB_BANDS, ("B02", "B03", "B04", "B08"), strict=True):
        v = np.asarray(b[band], dtype=np.float64) / RGB_SCALE[name]
        v = 1 + np.round(np.clip(v, 0, 1) * 254)
        v[~clear | ~np.isfinite(v)] = np.nan
        out[name] = v
    return out


def to_raster(g: Grid, bands: dict[str, np.ndarray], byte: bool = False) -> bytes:
    """PostGIS' raster WKB: little-endian, one 32-bit float band per index, NODATA for NaN; with
    `byte`, 8-bit bands with 0 for NaN (the colour pictures)."""
    out = io.BytesIO()
    out.write(struct.pack("<BHH", 1, 0, len(bands)))
    out.write(struct.pack("<dddddd", RES, -RES, g.x0, g.y0, 0, 0))
    out.write(struct.pack("<iHH", SRID, g.w, g.h))
    for v in bands.values():
        if byte:
            out.write(struct.pack("<BB", 4 | 0x40, 0))  # 8BUI, nodata 0
            a = np.where(np.isfinite(v), v, 0).astype(np.uint8)
        else:
            out.write(struct.pack("<Bf", 10 | 0x40, NODATA))  # 32BF with a nodata value
            a = np.where(np.isfinite(v), v, NODATA).astype("<f4")
        out.write(a.tobytes(order="C"))
    return out.getvalue()


_PIXEL = {3: "b", 4: "B", 5: "h", 6: "H", 7: "i", 8: "I", 10: "f", 11: "d"}


def from_raster(wkb: bytes, names=None) -> tuple[Grid, dict[str, np.ndarray]]:
    wkb = bytes(wkb)
    e = "<" if wkb[0] == 1 else ">"
    _, n = struct.unpack_from(e + "HH", wkb, 1)
    sx, sy, x0, y0, _, _ = struct.unpack_from(e + "dddddd", wkb, 5)
    _, w, h = struct.unpack_from(e + "iHH", wkb, 53)
    names = names or {3: S2_BANDS, 2: S1_BANDS, 4: RGB_BANDS}.get(n, range(n))
    pos, out = 61, {}
    for name in names:
        flags = wkb[pos]
        code = _PIXEL[flags & 0x0F]
        size = struct.calcsize(code)
        (nodata,) = struct.unpack_from(e + code, wkb, pos + 1)
        pos += 1 + size
        a = np.frombuffer(wkb, dtype=np.dtype(e + code), count=w * h, offset=pos)
        pos += w * h * size
        a = a.reshape(h, w).astype(np.float64)
        if flags & 0x40:
            a[a == nodata] = np.nan
        out[name] = a
    return Grid(x0=int(round(x0)), y0=int(round(y0)), w=w, h=h), out


def inside_pixels(g: Grid, geom) -> np.ndarray:
    xs, ys = g.centres()
    return shapely.contains_xy(geom, xs, ys)


def inner_pixels(g: Grid, geom) -> np.ndarray:
    """Pixels whose centre lies at least EDGE_M inside the field: no mix of field and hedge."""
    inner = geom.buffer(-EDGE_M)
    if inner.is_empty:
        return np.zeros((g.h, g.w), dtype=bool)
    xs, ys = g.centres()
    return shapely.contains_xy(inner, xs, ys)


def to_db(raw: np.ndarray) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        v = 10 * np.log10(np.asarray(raw, dtype=np.float64))
    v[~np.isfinite(v)] = np.nan
    return v


# --- fetching ----------------------------------------------------------------------------------


def _fields(db: Session, farm_id: int, saeson: int) -> list[tuple[int, str, object]]:
    rows = db.execute(
        select(MarkVersion.mark_id, Mark.marknr, MarkVersion.geometri)
        .join(Mark, Mark.id == MarkVersion.mark_id)
        .where(Mark.bedrift_id == farm_id, MarkVersion.saeson == saeson)
        .order_by(MarkVersion.mark_id)
    ).all()
    return [(m, nr, to_shape(g)) for m, nr, g in rows]


def _key(fields) -> str:
    h = hashlib.sha256()
    for mark_id, _, geom in sorted(fields, key=lambda f: f[0]):
        h.update(str(mark_id).encode())
        h.update(shapely.to_wkb(shapely.normalize(geom), output_dimension=2))
    return h.hexdigest()


def _fetched(db: Session, farm_id: int) -> dict[str, date]:
    done: dict[str, date] = {}
    for hentet in db.scalars(
        select(SatellitKoersel.hentet).where(SatellitKoersel.bedrift_id == farm_id)
    ):
        for k, v in (hentet or {}).items():
            d = date.fromisoformat(v)
            done[k] = max(done.get(k, d), d)
    return done


def _store(db, farm_id, saeson, kilde, key, ids, d, g, bands) -> None:
    stmt = insert(SatellitBillede).values(
        bedrift_id=farm_id, saeson=saeson, kilde=kilde, dato=d, klynge=key, mark_ids=ids,
        raster=func.ST_RastFromWKB(to_raster(g, bands, byte=kilde == "rgb")),
    )  # fmt: skip
    db.execute(
        stmt.on_conflict_do_update(
            constraint="satellit_billede_en_gang", set_={"raster": stmt.excluded.raster}
        )
    )


def _s2(scenes, inside) -> list[tuple[date, dict, dict]]:
    """The days with anything clear on the fields: indices and the colour picture."""
    out = []
    for sc in scenes:
        idx, col = indices(sc.bands), colours(sc.bands)
        for v in (*idx.values(), *col.values()):
            v[~inside] = np.nan
        if np.isfinite(idx["ndvi"]).any():
            out.append((sc.dato, idx, col))
    return out


def _has(db: Session, farm_id: int, saeson: int, key: str, kilde: str) -> bool:
    return db.scalar(
        select(
            exists().where(
                SatellitBillede.bedrift_id == farm_id,
                SatellitBillede.saeson == saeson,
                SatellitBillede.klynge == key,
                SatellitBillede.kilde == kilde,
            )
        )
    )


def _s1(scenes, inside) -> list[tuple[date, dict]]:
    out = []
    for sc in scenes:
        b = {"vh": to_db(sc.vh), "vv": to_db(sc.vv)}
        for v in b.values():
            v[~inside] = np.nan
        if np.isfinite(b["vh"]).any() and np.isfinite(b["vv"]).any():
            out.append((sc.dato, b))
    return out


def _boundary_season(db: Session, farm_id: int, saeson: int) -> int | None:
    """The season whose boundaries describe this one: its own, or, before the farm's first
    boundaries, the first season that has some (PO 2026-12-09)."""
    return db.scalar(
        select(func.min(MarkVersion.saeson))
        .join(Mark, Mark.id == MarkVersion.mark_id)
        .where(Mark.bedrift_id == farm_id, MarkVersion.saeson >= saeson)
    )


def seasons(db: Session, farm_id: int, today: date) -> list[int]:
    """Every season from FIRST_DAY to today that has boundaries of its own or a later one."""
    first = _boundary_season(db, farm_id, FIRST_DAY.year)
    if first is None:
        return []
    own = db.scalars(
        select(MarkVersion.saeson)
        .join(Mark, Mark.id == MarkVersion.mark_id)
        .where(Mark.bedrift_id == farm_id, MarkVersion.saeson.between(first, today.year))
        .distinct()
    ).all()
    return sorted({*range(FIRST_DAY.year, min(first, today.year + 1)), *own})


def refresh(db: Session, farm: Bedrift, adapter=None, today: date | None = None) -> Result:
    """Fetch what is missing for every season with fields since FIRST_DAY. A cluster that fails is
    reported and tried again next time; a used-up quota or refused keys stop the run, and what came
    home is kept either way."""
    from markregister.config import get_settings

    today = today or date.today()
    adapter = adapter or make_adapter(get_settings())
    farm_id = farm.id
    run = SatellitKoersel(bedrift_id=farm_id, hentet={})
    db.add(run)
    db.commit()  # saved as it goes: the run shows while it works, and each job's pictures stay
    done = _fetched(db, farm_id)
    result = Result()
    for saeson in seasons(db, farm_id, today):
        first, end = max(FIRST_DAY, date(saeson, 1, 1)), min(today, date(saeson, 12, 31))
        if first > end:
            continue
        fields = _fields(db, farm_id, _boundary_season(db, farm_id, saeson) or saeson)
        by_id = {f[0]: f for f in fields}
        groups = [[by_id[i] for i in g] for g in clusters([(f[0], f[2]) for f in fields])]
        keys = [_key(g) for g in groups]
        db.execute(
            delete(SatellitBillede).where(
                SatellitBillede.bedrift_id == farm_id,
                SatellitBillede.saeson == saeson,
                SatellitBillede.klynge.not_in(keys),
            )
        )  # boundaries that changed: their pictures go, the new cluster is fetched from the start
        for group, key in zip(groups, keys, strict=True):
            geoms = [f[2] for f in group]
            ids = [f[0] for f in group]
            grid = grid_for(geoms)
            inside = inside_pixels(grid, shapely.union_all(geoms))
            for kilde in ("s2", "s1"):
                k = f"{saeson}:{kilde}:{key}"
                start = (
                    max(first, done[k] - timedelta(days=REFETCH_DAYS - 1)) if k in done else first
                )
                if (
                    kilde == "s2"
                    and k in done
                    and _has(db, farm_id, saeson, key, "s2")
                    and not _has(db, farm_id, saeson, key, "rgb")
                ):
                    start = first  # fetched before the colour pictures (V7b): once more, in colour
                if start > end:
                    continue
                try:
                    if kilde == "s2":
                        days = _s2(adapter.fetch_s2(grid, geoms, start, end), inside)
                    else:
                        days = [
                            (d, b, None)
                            for d, b in _s1(adapter.fetch_s1(grid, geoms, start, end), inside)
                        ]
                except cdse.CdseError as e:
                    names = ", ".join(f[1] for f in group)
                    result.fejl.append(f"{saeson}, mark {names}: {e}")
                    if isinstance(e, cdse.AuthError | cdse.QuotaError):
                        result.stoppet = True
                    break
                for d, bands, col in days:
                    _store(db, farm_id, saeson, kilde, key, ids, d, grid, bands)
                    if col is not None:
                        _store(db, farm_id, saeson, "rgb", key, ids, d, grid, col)
                result.billeder += len(days)
                run.hentet[k] = end.isoformat()
                flag_modified(run, "hentet")
                db.commit()
            if result.stoppet:
                break
        if result.stoppet:
            break
    run.slut = datetime.now(UTC)
    run.billeder = result.billeder
    run.fejl = "\n".join(result.fejl) or None
    credits = getattr(adapter, "credits", None)
    run.credits = credits if isinstance(credits, int | float) else None
    db.flush()
    return result


def last_run(db: Session) -> SatellitKoersel | None:
    return db.scalar(select(SatellitKoersel).order_by(SatellitKoersel.id.desc()).limit(1))


def running(db: Session) -> bool:
    """A run started in the last two hours and not finished (a crashed run does not block)."""
    run = last_run(db)
    if run is None or run.slut is not None:
        return False
    return run.start > datetime.now(UTC) - timedelta(hours=2)


# --- reading -----------------------------------------------------------------------------------


def _index(indeks: str) -> Index:
    if indeks not in INDICES:
        raise SatelliteError(f"Ukendt indeks: {indeks}")
    return INDICES[indeks]


def _rows(db: Session, mark_id: int, kilde: str, saeson: int | None = None, dato=None):
    q = (
        select(SatellitBillede.dato, cast(SatellitBillede.raster, LargeBinary))
        .where(SatellitBillede.kilde == kilde, SatellitBillede.mark_ids.any(mark_id))
        .order_by(SatellitBillede.dato)
    )
    if saeson is not None:
        q = q.where(SatellitBillede.saeson == saeson)
    if dato is not None:
        q = q.where(SatellitBillede.dato == dato)
    for d, wkb in db.execute(q):
        g, bands = from_raster(wkb)
        yield d, g, bands


def _values(bands: dict, indeks: str) -> np.ndarray:
    if indeks == "vh_vv":
        return bands["vh"] - bands["vv"]
    return bands[indeks]


def field_geom(db: Session, mark_id: int, saeson: int):
    """The field's boundary in a season; before its first boundary, the first one."""
    g = db.scalar(
        select(MarkVersion.geometri)
        .where(MarkVersion.mark_id == mark_id, MarkVersion.saeson >= saeson)
        .order_by(MarkVersion.saeson)
        .limit(1)
    )
    return to_shape(g) if g is not None else None


def point_series(
    db: Session, mark_id: int, x: float, y: float, indeks: str = "ndvi", kilde: str | None = None
) -> list[tuple[date, float]]:
    """(day, mean of the clear pixels with their centre within NEAR_M), clear days only."""
    ix = _index(indeks)
    out = []
    for d, g, bands in _rows(db, mark_id, kilde or ix.kilde):
        xs, ys = g.centres()
        near = (xs - x) ** 2 + (ys - y) ** 2 <= NEAR_M**2
        v = _values(bands, indeks)[near]
        v = v[np.isfinite(v)]
        if v.size:
            out.append((d, float(v.mean())))
    return out


def field_series(db: Session, mark_id: int, saeson: int, indeks: str = "ndvi") -> list[FieldDay]:
    ix = _index(indeks)
    geom = field_geom(db, mark_id, saeson)
    if geom is None:
        return []
    out = []
    for d, g, bands in _rows(db, mark_id, ix.kilde, saeson):
        inner = inner_pixels(g, geom)
        total = int(inner.sum())
        v = _values(bands, indeks)[inner]
        v = v[np.isfinite(v)]
        if total and v.size:
            out.append(
                FieldDay(dato=d, middel=float(v.mean()), daekning=v.size / total, pixels=v.size)
            )
    return out


def compare(db: Session, mark_id: int, d1: date, d2: date, indeks: str = "ndvi"):
    """Both days' means over the inner pixels seen on both days: (mean 1, mean 2, pixels)."""
    ix = _index(indeks)
    geom = field_geom(db, mark_id, d1.year)
    a = next(_rows(db, mark_id, ix.kilde, dato=d1), None)
    b = next(_rows(db, mark_id, ix.kilde, dato=d2), None)
    if geom is None or a is None or b is None or a[1] != b[1]:
        return None, None, 0
    va, vb = _values(a[2], indeks), _values(b[2], indeks)
    both = inner_pixels(a[1], geom) & np.isfinite(va) & np.isfinite(vb)
    n = int(both.sum())
    if not n:
        return None, None, 0
    return float(va[both].mean()), float(vb[both].mean()), n


def too_small(db: Session, mark_id: int, saeson: int) -> bool:
    geom = field_geom(db, mark_id, saeson)
    return geom is None or int(inner_pixels(grid_for([geom]), geom).sum()) < MIN_PIXELS


def days(db: Session, mark_id: int, saeson: int, indeks: str = "ndvi") -> dict:
    """The days with anything seen on the field, its mean and coverage, and the picture's bounds."""
    if indeks in COLOURS:
        return _colour_days(db, mark_id, saeson)
    ix = _index(indeks)
    geom = field_geom(db, mark_id, saeson)
    if geom is None:
        return {"dage": [], "bounds": None}
    means = {f.dato: f for f in field_series(db, mark_id, saeson, indeks)}
    out = []
    for d, g, bands in _rows(db, mark_id, ix.kilde, saeson):
        if np.isfinite(_values(bands, indeks)[inside_pixels(g, geom)]).any():
            f = means.get(d)
            out.append({
                "dato": d.isoformat(),
                "middel": round(f.middel, 3) if f else None,
                "daekning": round(f.daekning, 2) if f else 0,
            })  # fmt: skip
    return {"dage": out, "bounds": grid_for([geom]).bounds_wgs84()}


def _colour_days(db: Session, mark_id: int, saeson: int) -> dict:
    geom = field_geom(db, mark_id, saeson)
    if geom is None:
        return {"dage": [], "bounds": None}
    out = []
    for d, g, bands in _rows(db, mark_id, "rgb", saeson):
        seen = np.isfinite(bands["roed"])[inside_pixels(g, geom)]
        if seen.any():
            out.append({"dato": d.isoformat(), "middel": None, "daekning": round(seen.mean(), 2)})
    return {"dage": out, "bounds": grid_for([geom]).bounds_wgs84()}


def _paste(onto: Grid, g: Grid, a: np.ndarray, out: np.ndarray) -> None:
    """Copy the finite pixels of `a` (grid g) into `out` (grid `onto`); same 10 m grid."""
    c0, r0 = (g.x0 - onto.x0) // RES, (onto.y0 - g.y0) // RES
    rs, cs = max(r0, 0), max(c0, 0)
    re_, ce = min(r0 + g.h, onto.h), min(c0 + g.w, onto.w)
    if re_ <= rs or ce <= cs:
        return
    part = a[rs - r0 : re_ - r0, cs - c0 : ce - c0]
    view = out[rs:re_, cs:ce]
    view[np.isfinite(part)] = part[np.isfinite(part)]


def _png(rgba: np.ndarray) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, "PNG")
    return buf.getvalue()


def _layer(rows, onto: Grid, mask: np.ndarray, indeks: str) -> bytes:
    """The rows' pixels pasted onto one grid and coloured: an index from light to dark in one hue,
    or a picture in true or false colour; clouds and everything outside the fields transparent."""
    rgba = np.zeros((onto.h, onto.w, 4), dtype=np.uint8)
    if indeks in COLOURS:
        chans = COLOURS[indeks][1]
        planes = {c: np.full((onto.h, onto.w), np.nan) for c in chans}
        for g, bands in rows:
            for c in chans:
                _paste(onto, g, bands[c], planes[c])
        seen = mask.copy()
        for i, c in enumerate(chans):
            seen &= np.isfinite(planes[c])
            rgba[..., i] = np.nan_to_num((planes[c] - 1) / 254 * 255).clip(0, 255).round()
        rgba[..., 3] = np.where(seen, 255, 0)
        return _png(rgba)
    ix = _index(indeks)
    v = np.full((onto.h, onto.w), np.nan)
    for g, bands in rows:
        _paste(onto, g, _values(bands, indeks), v)
    v[~mask] = np.nan
    t = np.clip((v - ix.lo) / (ix.hi - ix.lo), 0, 1)
    for i in range(3):
        rgba[..., i] = np.nan_to_num(ix.lys[i] + t * (ix.moerk[i] - ix.lys[i])).astype(np.uint8)
    rgba[..., 3] = np.where(np.isfinite(v), 230, 0)
    return _png(rgba)


def _source(indeks: str) -> str:
    return "rgb" if indeks in COLOURS else _index(indeks).kilde


def picture(db: Session, mark_id: int, d: date, indeks: str = "ndvi") -> bytes | None:
    """The field on a day as a PNG on the field's own grid."""
    kilde = _source(indeks)
    geom = field_geom(db, mark_id, d.year)
    row = next(_rows(db, mark_id, kilde, dato=d), None)
    if geom is None or row is None:
        return None
    fg = grid_for([geom])
    return _layer([row[1:]], fg, inside_pixels(fg, geom), indeks)


# --- the whole farm (V7b) ------------------------------------------------------------------------


def _farm_rows(db: Session, saeson: int, kilde: str, dato=None):
    q = (
        select(
            SatellitBillede.dato,
            SatellitBillede.mark_ids,
            cast(SatellitBillede.raster, LargeBinary),
        )
        .where(SatellitBillede.kilde == kilde, SatellitBillede.saeson == saeson)
        .order_by(SatellitBillede.dato)
    )  # the farm's rows only: row-level security in the app
    if dato is not None:
        q = q.where(SatellitBillede.dato == dato)
    for d, ids, wkb in db.execute(q):
        g, bands = from_raster(wkb)
        yield d, ids, g, bands


def _farm_fields(db: Session, saeson: int, kilde: str):
    ids = sorted({
        i for (row_ids,) in db.execute(
            select(SatellitBillede.mark_ids)
            .where(SatellitBillede.kilde == kilde, SatellitBillede.saeson == saeson)
            .distinct()
        ) for i in row_ids
    })  # fmt: skip
    geoms = [field_geom(db, i, saeson) for i in ids]
    return [(i, g) for i, g in zip(ids, geoms, strict=True) if g is not None]


def farm_days(db: Session, saeson: int, indeks: str = "ndvi") -> dict:
    """The days on which any field was seen, and the bounds of all the farm's fields."""
    kilde = _source(indeks)
    fields = _farm_fields(db, saeson, kilde)
    if not fields:
        return {"dage": [], "bounds": None}
    union = shapely.union_all([g for _, g in fields])
    seen = set()
    for d, _, g, bands in _farm_rows(db, saeson, kilde):
        v = bands["roed"] if kilde == "rgb" else _values(bands, indeks)
        if d not in seen and np.isfinite(v[inside_pixels(g, union)]).any():
            seen.add(d)
    out = [{"dato": d.isoformat(), "middel": None, "daekning": None} for d in sorted(seen)]
    return {"dage": out, "bounds": grid_for([g for _, g in fields]).bounds_wgs84()}


def farm_picture(db: Session, saeson: int, d: date, indeks: str = "ndvi") -> bytes | None:
    """All the farm's fields on a day as one PNG, on a grid round all of them."""
    kilde = _source(indeks)
    fields = _farm_fields(db, saeson, kilde)
    rows = [(g, bands) for _, _, g, bands in _farm_rows(db, saeson, kilde, dato=d)]
    if not fields or not rows:
        return None
    geoms = [g for _, g in fields]
    onto = grid_for(geoms)
    return _layer(rows, onto, inside_pixels(onto, shapely.union_all(geoms)), indeks)


def farm_outlines(db: Session, saeson: int) -> list[tuple[int, object]]:
    """The fields with satellite data in a season, for the farm map."""
    return _farm_fields(db, saeson, "s2")


# --- saved points ------------------------------------------------------------------------------


def from_wgs84(lat: float, lon: float) -> tuple[float, float]:
    return Transformer.from_crs(4326, SRID, always_xy=True).transform(lon, lat)


def add_point(db: Session, mark_id: int, navn: str, lat: float, lon: float) -> SatellitPunkt:
    navn = (navn or "").strip()[:60]
    if not navn:
        raise SatelliteError("Giv punktet et navn.")
    if db.get(Mark, mark_id) is None:
        raise SatelliteError("Marken findes ikke.")
    x, y = from_wgs84(lat, lon)
    p = SatellitPunkt(mark_id=mark_id, navn=navn, punkt=from_shape(Point(x, y), srid=SRID))
    db.add(p)
    db.flush()
    return p


def points(db: Session, mark_id: int) -> list[dict]:
    to_wgs = Transformer.from_crs(SRID, 4326, always_xy=True).transform
    out = []
    for p in db.scalars(
        select(SatellitPunkt).where(SatellitPunkt.mark_id == mark_id).order_by(SatellitPunkt.id)
    ):
        pt = to_shape(p.punkt)
        lon, lat = to_wgs(pt.x, pt.y)
        out.append({"id": p.id, "navn": p.navn, "lat": lat, "lon": lon})
    return out


def delete_point(db: Session, mark_id: int, punkt_id: int) -> None:
    db.execute(
        delete(SatellitPunkt).where(SatellitPunkt.id == punkt_id, SatellitPunkt.mark_id == mark_id)
    )


# --- a graph of the field's mean ---------------------------------------------------------------

W, H = 640, 200
PAD_L, PAD_R, PAD_T, PAD_B = 40, 10, 10, 24
MONTHS = ["jan", "feb", "mar", "apr", "maj", "jun", "jul", "aug", "sep", "okt", "nov", "dec"]


def same_day(d: date, saeson: int) -> date:
    """The same day of the year in another season (29 February becomes the 28th)."""
    return date(saeson, d.month, min(d.day, 28) if d.month == 2 else d.day)


def earlier_seasons(db: Session, mark_id: int, saeson: int, indeks: str, n: int = 2) -> list[int]:
    """The latest n seasons before this one that have pictures of the field."""
    ix = _index(indeks)
    return list(
        db.scalars(
            select(SatellitBillede.saeson)
            .where(
                SatellitBillede.kilde == ix.kilde,
                SatellitBillede.mark_ids.any(mark_id),
                SatellitBillede.saeson < saeson,
            )
            .distinct()
            .order_by(SatellitBillede.saeson.desc())
            .limit(n)
        )
    )


EARLIER_COLOURS = ("#8a8a8a", "#bdbdbd")  # the year before, the year before that


def chart(
    series: list[FieldDay],
    saeson: int,
    indeks: str,
    min_cover: float,
    tidligere: dict[int, list[FieldDay]] | None = None,
) -> dict | None:
    """Points for the field's mean through the season; days seen less than min_cover are faint.
    Earlier seasons are grey lines on the same days of the year."""
    tidligere = {y: s for y, s in (tidligere or {}).items() if s}
    if not series and not tidligere:
        return None
    ix = _index(indeks)
    start, stop = date(saeson, 1, 1), date(saeson, 12, 31)
    span = (stop - start).days

    def x(d):
        return round(PAD_L + (W - PAD_L - PAD_R) * (same_day(d, saeson) - start).days / span, 1)

    def y(v):
        t = (min(max(v, ix.lo), ix.hi) - ix.lo) / (ix.hi - ix.lo)
        return round(PAD_T + (H - PAD_T - PAD_B) * (1 - t), 1)

    good = [f for f in series if f.daekning >= min_cover]
    pts = [
        {"x": x(f.dato), "y": y(f.middel), "svag": f.daekning < min_cover,
         "titel": f"{f.dato:%d.%m}: {f.middel:.2f}, {round(f.daekning * 100)} % set"}
        for f in series
    ]  # fmt: skip
    earlier = [
        {"aar": year, "farve": EARLIER_COLOURS[i % len(EARLIER_COLOURS)],
         "line": " ".join(f"{x(f.dato)},{y(f.middel)}" for f in s if f.daekning >= min_cover)}
        for i, (year, s) in enumerate(sorted(tidligere.items(), reverse=True))
    ]  # fmt: skip
    ticks = [{"x": x(date(saeson, m, 1)), "label": MONTHS[m - 1]} for m in range(1, 13)]
    ylabels = [
        {"y": y(v), "label": f"{v:.{0 if ix.hi - ix.lo > 5 else 1}f}".replace(".", ",")}
        for v in np.linspace(ix.lo, ix.hi, 3).round(2)
    ]
    return {
        "w": W, "h": H, "line": " ".join(f"{x(f.dato)},{y(f.middel)}" for f in good),
        "points": pts, "ticks": ticks, "ylabels": ylabels, "tidligere": earlier,
        "x0": PAD_L, "x1": W - PAD_R, "ybase": H - PAD_B,
    }  # fmt: skip
