"""A field is one connected piece (PO 2026-12-13).

Pieces closer than GAP_M count as touching and are joined into one (a drawing slip or the edges of
two reported strips that do not quite meet). Pieces further apart are separate fields: a ditch or a
track between two pieces is not closed. Slivers smaller than SLIVER_M2 are dropped.

Also here: splitting a field made of several pieces into one field per piece, and renaming a
field (marknr and its alias, `Mark.navn`).
"""

from shapely import unary_union
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import omraader
from markregister.models import (
    Mark,
)

GAP_M = 1.0
SLIVER_M2 = 5.0


class ShapeError(ValueError):
    pass


def pieces(geom: BaseGeometry) -> list[Polygon]:
    """The polygons of a geometry, slivers left out, largest first."""
    mp = omraader.as_multipolygon(geom)
    return sorted((p for p in mp.geoms if p.area >= SLIVER_M2), key=lambda p: -p.area)


def close_gaps(geom: BaseGeometry, gap: float = GAP_M) -> BaseGeometry:
    """Join pieces less than `gap` apart, without moving the outer edges."""
    half = gap / 2
    closed = geom.buffer(half, join_style="mitre").buffer(-half, join_style="mitre")
    # the closing may shave a few cm off corners: keep everything that was there
    out = unary_union([closed, geom])
    # pieces that meet in a point (a bow tie) open again after the closing: bridge them
    parts = list(omraader.as_multipolygon(out).geoms)
    bridges = [
        a.buffer(half).intersection(b.buffer(half))
        for i, a in enumerate(parts)
        for b in parts[i + 1 :]
        if a.distance(b) < gap
    ]
    return unary_union([out, *bridges]) if bridges else out


HOLE_M2 = 100.0  # a hole smaller than this inside a markgrænse is a seam, not a pond
THIN_M = 1.0  # a hole narrower than this (area / half its perimeter) is a seam too


def clean(geom: BaseGeometry) -> MultiPolygon:
    """A markgrænse without the seams left where strips were put together.

    Slivers between pieces less than GAP_M apart are closed, tiny or thin holes are filled,
    slivers are dropped and points closer than 5 cm are merged. Real holes (a pond, a copse)
    and real gaps (a track) stay."""
    if geom.is_empty:
        return omraader.as_multipolygon(geom)
    closed = omraader.as_multipolygon(close_gaps(geom.buffer(0)))
    out = []
    for p in closed.geoms:
        holes = [
            r
            for r in p.interiors
            if (h := Polygon(r)).area >= HOLE_M2 and h.area / (h.length / 2) >= THIN_M
        ]
        q = Polygon(p.exterior, holes).simplify(0.05, preserve_topology=True)
        if q.area >= SLIVER_M2:
            out.append(q)
    return omraader.as_multipolygon(unary_union(out)) if out else closed


def components(shapes: dict, gap: float = GAP_M) -> list[list]:
    """Keys of `shapes` grouped by touching (less than `gap` apart), largest group first."""
    keys = list(shapes)
    seen: set = set()
    groups = []
    for k in keys:
        if k in seen:
            continue
        group, todo = [], [k]
        seen.add(k)
        while todo:
            a = todo.pop()
            group.append(a)
            for b in keys:
                if b not in seen and shapes[a].distance(shapes[b]) < gap:
                    seen.add(b)
                    todo.append(b)
        groups.append([x for x in keys if x in group])
    return sorted(groups, key=lambda g: -sum(shapes[x].area for x in g))


def one_piece(geom: BaseGeometry) -> MultiPolygon:
    """The geometry as one connected piece, or ShapeError saying how many pieces it is."""
    parts = pieces(geom)
    if not parts:
        raise ShapeError("Marken skal være en flade (polygon).")
    if len(parts) > 1:
        parts = pieces(close_gaps(MultiPolygon(parts)))
    if len(parts) > 1:
        raise ShapeError(
            f"Marken består af {len(parts)} adskilte stykker. En mark skal hænge sammen: "
            "tegn hvert stykke som sin egen mark."
        )
    return MultiPolygon(parts)


def next_number(db: Session, bedrift_id: int, base: str) -> str:
    """base + b, c, d … : the first that is free on the farm."""
    taken = set(db.scalars(select(Mark.marknr).where(Mark.bedrift_id == bedrift_id)))
    for letter in "bcdefghijklmnopqrstuvwxyz":
        candidate = f"{base[:19]}{letter}"
        if candidate not in taken:
            return candidate
    raise ShapeError(f"Ingen ledige marknumre efter {base}.")


def rename(db: Session, mark_id: int, marknr: str, navn: str | None) -> Mark:
    mark = db.get(Mark, mark_id)
    if mark is None:
        raise ShapeError("Marken findes ikke.")
    marknr = (marknr or "").strip()
    if not marknr or len(marknr) > 20:
        raise ShapeError("Marknummeret skal være 1–20 tegn.")
    clash = db.scalar(
        select(Mark.id).where(
            Mark.bedrift_id == mark.bedrift_id, Mark.marknr == marknr, Mark.id != mark.id
        )
    )
    if clash:
        raise ShapeError(f"Marknummer {marknr} er allerede brugt.")
    mark.marknr, mark.navn = marknr, (navn or "").strip()[:200] or None
    db.flush()
    return mark
