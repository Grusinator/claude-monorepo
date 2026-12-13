"""Field blocks (markblokke): the cultivable land as Landbrugsstyrelsen draws it, before it is
divided into fields (PO 2026-12-13).

Fetched once per farm and year from the open map server (layer `Markblokke:Markblokke_<år>`, no
key) for the box around the farm's fields, and kept in `markblok`. Only the box is sent, never
names or numbers. The blocks cross owners, so a markgrænse made from one is clipped to the farm's
own land (markgraenser.from_block).
"""

from decimal import Decimal

import httpx
from shapely import unary_union
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from markregister import marker, omraader
from markregister.adapters import sgav
from markregister.models import Markblok, MarkVersion

MARGIN_M = 300
MIN_SHARE_M2 = 100
FIRST_YEAR = 2013


class BlockError(Exception):
    pass


def _box(db: Session, aar: int) -> tuple[float, float, float, float] | None:
    q = select(MarkVersion.geometri).where(MarkVersion.saeson == aar)
    shapes = [omraader.to_shape(g) for g in db.scalars(q)]
    if not shapes:
        shapes = [omraader.to_shape(g) for g in db.scalars(select(MarkVersion.geometri))]
    if not shapes:
        return None
    minx, miny, maxx, maxy = unary_union(shapes).bounds
    return (minx - MARGIN_M, miny - MARGIN_M, maxx + MARGIN_M, maxy + MARGIN_M)


def fetch(db: Session, aar: int, http: httpx.Client | None = None) -> int:
    """Fetch the blocks around the farm's fields for a year (the newest published layer up to
    that year) and replace the stored ones. Returns how many."""
    box = _box(db, aar)
    if box is None:
        return 0
    rows, last_error = None, None
    for year in range(aar, FIRST_YEAR - 1, -1):
        try:
            rows = sgav.layer_in_bbox(f"Markblokke:Markblokke_{year}", box, http)
            break
        except sgav.SgavError as e:
            last_error = e
    if rows is None:
        raise BlockError(str(last_error) if last_error else "Ingen markblokke fundet.")
    farm = marker.default_farm(db)
    db.execute(delete(Markblok).where(Markblok.aar == aar, Markblok.bedrift_id == farm.id))
    seen = set()
    for props, geom in rows:
        nr = str(props.get("MARKBLOKNR") or "").strip()
        if not nr or nr in seen:
            continue
        seen.add(nr)
        gb = props.get("GB_AREAL")
        db.add(
            Markblok(
                bedrift_id=farm.id,
                aar=aar,
                markbloknr=nr[:20],
                type=(str(props.get("MB_TYPE") or "").strip() or None),
                gb_areal_ha=Decimal(str(round(float(gb), 4))) if gb is not None else None,
                geometri=omraader.ewkt(omraader.as_multipolygon(geom)),
            )
        )
    db.flush()
    return len(seen)


def of_year(db: Session, aar: int, http: httpx.Client | None = None) -> list[Markblok]:
    """The stored blocks of a year; fetched the first time they are asked for."""
    q = select(Markblok).where(Markblok.aar == aar).order_by(Markblok.markbloknr)
    rows = list(db.scalars(q))
    if not rows:
        fetch(db, aar, http)
        rows = list(db.scalars(q))
    return rows


def geojson(db: Session, aar: int, http: httpx.Client | None = None) -> dict:
    blocks = of_year(db, aar, http)
    counts = dict(
        db.execute(
            select(Markblok.id, func.count(MarkVersion.id))
            .join(
                MarkVersion,
                func.ST_Intersects(MarkVersion.geometri, Markblok.geometri)
                & (
                    func.ST_Area(func.ST_Intersection(MarkVersion.geometri, Markblok.geometri))
                    > 100
                )
                & (MarkVersion.saeson == aar),
            )
            .where(Markblok.aar == aar)
            .group_by(Markblok.id)
        ).all()
    )
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "id": b.id,
                "properties": {
                    "markbloknr": b.markbloknr,
                    "type": b.type,
                    "gb_areal_ha": float(b.gb_areal_ha) if b.gb_areal_ha is not None else None,
                    "areal_ha": round(omraader.to_shape(b.geometri).area / 10_000, 2),
                    "marker": counts.get(b.id, 0),
                },
                "geometry": marker.to_wgs84_geojson(omraader.to_shape(b.geometri)),
            }
            for b in blocks
        ],
    }


def block_of(db: Session, version: MarkVersion) -> Markblok | None:
    """The block that holds most of the field."""
    return db.scalar(
        select(Markblok)
        .where(
            Markblok.aar == version.saeson, func.ST_Intersects(Markblok.geometri, version.geometri)
        )
        .order_by(func.ST_Area(func.ST_Intersection(Markblok.geometri, version.geometri)).desc())
        .limit(1)
    )
