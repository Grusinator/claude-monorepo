"""U9a: layers on the overview map (PO 2026-12-09).

- N retention and the 2027 discharge limits from SGAV round the farm's fields, white to blue on a
  fixed scale, each polygon with its value as text.
- The season's driven tracks (GPS from Drift).
- Live positions: recordings under way in Drift, their newest point and who is driving.
The hillshade is a tile layer (`adapters.datafordeler.hillshade_tile`)."""

from datetime import UTC, datetime, timedelta

from pyproj import Transformer
from shapely.geometry import mapping
from shapely.ops import transform
from sqlalchemy import extract, func, select
from sqlalchemy.orm import Session

from markregister import kortfarver, omraader
from markregister.adapters import sgav
from markregister.models import Bruger, MarkVersion, Spor, SporPunkt

MARGIN_M = 500  # the layers reach this far round the fields
REGULATION = {  # name -> (SGAV layer, value, lo, hi, unit, text)
    "retention": (sgav.RETENTION_LAYER, "RetTot", 0, 100, "%", "{:.0f} %"),
    "udledning": (sgav.LIMIT_LAYER, "Udledgr", 0, 150, "kg N/ha", "{:.0f} kg N/ha"),
}
QUIET_AFTER = timedelta(minutes=2)  # a live position older than this is shown grey
LIVE_FOR = timedelta(hours=12)  # an unfinished recording older than this is forgotten


class LayerError(RuntimeError):
    pass


def _to_wgs(geom):
    t = Transformer.from_crs(25832, 4326, always_xy=True).transform
    return mapping(transform(t, geom))


def _bounds(db: Session) -> tuple[float, float, float, float] | None:
    row = db.execute(
        select(
            func.ST_XMin(func.ST_Extent(MarkVersion.geometri)),
            func.ST_YMin(func.ST_Extent(MarkVersion.geometri)),
            func.ST_XMax(func.ST_Extent(MarkVersion.geometri)),
            func.ST_YMax(func.ST_Extent(MarkVersion.geometri)),
        )
    ).one()
    if row[0] is None:
        return None
    minx, miny, maxx, maxy = row
    return (minx - MARGIN_M, miny - MARGIN_M, maxx + MARGIN_M, maxy + MARGIN_M)


def regulation(db: Session, name: str, http=None) -> dict:
    if name not in REGULATION:
        raise LayerError(f"Ukendt lag: {name}")
    layer, key, lo, hi, unit, fmt = REGULATION[name]
    out = {"type": "FeatureCollection", "enhed": unit, "lo": lo, "hi": hi, "features": []}
    box = _bounds(db)
    if box is None:
        return out
    try:
        features = sgav.layer_in_bbox(layer, box, http)
    except sgav.SgavError as e:
        raise LayerError(f"Laget kunne ikke hentes: {e}") from e
    for props, geom in features:
        v = props.get(key)
        p = (
            kortfarver.NO_DATA
            if v is None
            else {"farve": kortfarver.blue((float(v) - lo) / (hi - lo)), "tekst": fmt.format(v)}
        )
        out["features"].append({"type": "Feature", "geometry": _to_wgs(geom), "properties": p})
    out["skala"] = [
        {"farve": kortfarver.blue(i / 4), "tekst": f"{lo + (hi - lo) * i / 4:g} {unit}"}
        for i in range(5)
    ]
    return out


def tracks(db: Session, saeson: int) -> dict:
    """The season's driven tracks: finished recordings with a line."""
    rows = db.execute(
        select(Spor.id, Spor.start, Spor.linje).where(
            Spor.linje.is_not(None), extract("year", Spor.start) == saeson
        )
    ).all()
    feats = [
        {
            "type": "Feature",
            "geometry": _to_wgs(omraader.to_shape(line)),
            "properties": {"dato": start.date().isoformat() if start else None},
        }
        for _, start, line in rows
    ]
    return {"type": "FeatureCollection", "features": feats}


def live(db: Session, now: datetime | None = None) -> list[dict]:
    """Recordings under way: their newest point, who drives, and whether it has gone quiet."""
    now = now or datetime.now(UTC)
    newest = (
        select(SporPunkt.spor_id, func.max(SporPunkt.nr).label("nr"))
        .group_by(SporPunkt.spor_id)
        .subquery()
    )
    rows = db.execute(
        select(
            Bruger.navn,
            SporPunkt.tid,
            func.ST_X(func.ST_Transform(SporPunkt.punkt, 4326)),
            func.ST_Y(func.ST_Transform(SporPunkt.punkt, 4326)),
        )
        .select_from(Spor)
        .join(newest, newest.c.spor_id == Spor.id)
        .join(SporPunkt, (SporPunkt.spor_id == Spor.id) & (SporPunkt.nr == newest.c.nr))
        .outerjoin(Bruger, Bruger.id == Spor.registreret_af)
        .where(Spor.afsluttet.is_(None), SporPunkt.tid > now - LIVE_FOR)
        .order_by(SporPunkt.tid.desc())
    ).all()
    return [
        {
            "navn": name or "ukendt",
            "tid": t.astimezone(UTC).isoformat(),
            "lon": lon,
            "lat": lat,
            "gammel": now - t > QUIET_AFTER,
        }
        for name, t, lon, lat in rows
    ]


# --- hollows ("bluespots"): where water would stand, from the terrain model (PO 2026-12-09) ---

HOLLOW_CACHE: dict = {}  # bbox -> (time, bounds, png); the terrain changes rarely
HOLLOW_KEEP = timedelta(hours=24)
HOLLOW_MAX_M = 1.0  # the colour scale: 0-1 m of water


def _hollows(db: Session):
    import io

    import numpy as np
    from PIL import Image

    from markregister import terraen

    box = _bounds(db)
    if box is None:
        return None
    hit = HOLLOW_CACHE.get(box)
    if hit and datetime.now(UTC) - hit[0] < HOLLOW_KEEP:
        return hit
    try:
        dem, cell = terraen.fetch_dem(box)
    except terraen.TerrainError as e:
        raise LayerError(f"Lavningerne kunne ikke beregnes: {e}") from e
    depth = terraen.fill(dem) - dem
    h, w = dem.shape
    wet = np.isfinite(depth) & (depth > terraen.HOLLOW_M)
    t = np.clip(np.nan_to_num(depth) / HOLLOW_MAX_M, 0, 1)
    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    for i, (lo, hi) in enumerate(zip(kortfarver.WHITE, kortfarver.BLUE, strict=True)):
        rgba[..., i] = np.round(lo + t * (hi - lo)).astype(np.uint8)
    rgba[..., 3] = np.where(wet, 210, 0)
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, "PNG")
    minx, miny = box[0], box[1]
    to_wgs = Transformer.from_crs(25832, 4326, always_xy=True).transform
    corners = [to_wgs(x, y) for x in (minx, minx + w * cell) for y in (miny, miny + h * cell)]
    lons, lats = zip(*corners, strict=True)
    bounds = [[min(lats), min(lons)], [max(lats), max(lons)]]
    hit = (datetime.now(UTC), bounds, buf.getvalue())
    HOLLOW_CACHE[box] = hit
    return hit


def hollows(db: Session) -> dict | None:
    """The hollows round the fields as one picture: deeper than terraen.HOLLOW_M, white to blue."""
    hit = _hollows(db)
    if hit is None:
        return None
    return {
        "bounds": hit[1],
        "billede": "/kort/lavninger.png",
        "enhed": "m",
        "lo": 0,
        "hi": 1,
        "skala": [
            {
                "farve": kortfarver.blue(i / 4),
                "tekst": f"{HOLLOW_MAX_M * i / 4:g} m".replace(".", ","),
            }
            for i in range(5)
        ],
    }


def hollows_png(db: Session) -> bytes | None:
    hit = _hollows(db)
    return hit[2] if hit else None
