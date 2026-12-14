"""Cultivation areas (dyrkningsområder): the season's pieces of a field boundary (markgrænse).
They lie inside the boundary without overlapping; since PO 2026-12-13 they may leave gaps (land
that is not cultivated), so any area can be deleted. Crops, field work and harvest belong to
the areas, so strips can differ (T1.7).

All geometry work happens in EPSG:25832 (metres), where areas are true.
"""

from dataclasses import dataclass, field

from geoalchemy2.shape import to_shape as _to_shape
from shapely import make_valid, unary_union
from shapely import wkt as shapely_wkt
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister.models import Afgroedevalg, AktivitetOmraade, Dyrkningsomraade, MarkVersion

TOLERANCE_M2 = 100.0  # 0.01 ha: allowed gap or overlap from drawing and rounding


class PartitionError(ValueError):
    pass


def ewkt(geom: BaseGeometry) -> str:
    return f"SRID=25832;{as_multipolygon(geom).wkt}"


def to_shape(value) -> BaseGeometry:
    """Shapely geometry from a column value: loaded from the DB, or an EWKT string just set."""
    if isinstance(value, str):
        return shapely_wkt.loads(value.split(";", 1)[1] if value.startswith("SRID=") else value)
    return _to_shape(value)


def as_multipolygon(geom: BaseGeometry) -> MultiPolygon:
    if not geom.is_valid:
        geom = make_valid(geom)
    if isinstance(geom, Polygon):
        return MultiPolygon([geom])
    if isinstance(geom, MultiPolygon):
        return geom
    polys = [g for g in getattr(geom, "geoms", []) if isinstance(g, (Polygon, MultiPolygon))]
    parts = []
    for p in polys:
        parts.extend(p.geoms if isinstance(p, MultiPolygon) else [p])
    return MultiPolygon(parts)


def parts_of(db: Session, version: MarkVersion) -> list[Dyrkningsomraade]:
    return list(
        db.scalars(
            select(Dyrkningsomraade)
            .where(Dyrkningsomraade.mark_version_id == version.id)
            .order_by(Dyrkningsomraade.sortering)
        )
    )


def check_partition(
    boundary: BaseGeometry, geometries: list[BaseGeometry], whole: bool = True
) -> None:
    """Raise PartitionError if the parts overlap or go outside the boundary by more than 0.01 ha
    (and, with `whole`, if they leave a gap)."""
    if not geometries:
        raise PartitionError("En mark skal have mindst ét dyrkningsområde.")
    for i, g in enumerate(geometries, start=1):
        if g.is_empty or g.area < 1:
            raise PartitionError(f"Dyrkningsomraade {i} er tomt.")
    overlap = sum(
        geometries[i].intersection(geometries[j]).area
        for i in range(len(geometries))
        for j in range(i + 1, len(geometries))
    )
    if overlap > TOLERANCE_M2:
        raise PartitionError(f"Områderne overlapper med {overlap / 10_000:.2f} ha.")
    union = unary_union(geometries)
    outside = union.difference(boundary).area
    if outside > TOLERANCE_M2:
        raise PartitionError(f"Områderne går {outside / 10_000:.2f} ha uden for marken.")
    gap = boundary.difference(union).area
    if whole and gap > TOLERANCE_M2:
        raise PartitionError(f"Områderne dækker ikke {gap / 10_000:.2f} ha af marken.")


def new_version(
    db: Session, mark_id: int, saeson: int, boundary: BaseGeometry, part_name: str
) -> MarkVersion:
    """A field version with exactly one part covering the whole field."""
    from markregister.markform import clean  # markform builds on this module

    geometry = ewkt(clean(boundary))
    version = MarkVersion(mark_id=mark_id, saeson=saeson, geometri=geometry)
    db.add(version)
    db.flush()
    db.add(
        Dyrkningsomraade(mark_version_id=version.id, navn=part_name, geometri=geometry, sortering=0)
    )
    db.flush()
    return version


def has_records(db: Session, part_ids: list[int]) -> str | None:
    """What is registered on these strips ('afgrøder', 'markarbejde'), or None if nothing.

    Strips with records must not be deleted (split, merged or cut away), or history is lost.
    Harvest (T5.1) will be checked the same way.
    """
    if not part_ids:
        return None
    if db.scalar(
        select(AktivitetOmraade.aktivitet_id)
        .where(AktivitetOmraade.omraade_id.in_(part_ids))
        .limit(1)
    ):
        return "markarbejde"
    if db.scalar(select(Afgroedevalg.id).where(Afgroedevalg.omraade_id.in_(part_ids)).limit(1)):
        return "afgrøder"
    return None


def replace_parts(
    db: Session, version: MarkVersion, parts: list[tuple[str, BaseGeometry]]
) -> list[Dyrkningsomraade]:
    """Replace a field version's parts with new ones (used when splitting into strips).

    Parts with crops or other data must not disappear silently, so the call is refused if any
    existing part has a crop choice. (Field work and harvest will be checked the same way.)
    """
    boundary = to_shape(version.geometri)
    check_partition(boundary, [g for _, g in parts])
    names = [n for n, _ in parts]
    if len(set(names)) != len(names):
        raise PartitionError("To omraader har samme navn.")
    old = parts_of(db, version)
    in_use = has_records(db, [p.id for p in old])
    if in_use:
        raise PartitionError(
            f"Marken har allerede {in_use} registreret på sine striber. "
            "Ret opdelingen for næste sæson."
        )
    for p in old:
        db.delete(p)
    db.flush()
    created = []
    for i, (name, geom) in enumerate(parts):
        part = Dyrkningsomraade(
            mark_version_id=version.id,
            navn=name,
            geometri=ewkt(geom.intersection(boundary)),
            sortering=i,
        )
        db.add(part)
        created.append(part)
    db.flush()
    return created


@dataclass
class BoundaryChange:
    warnings: list[str] = field(default_factory=list)


def set_boundary(db: Session, version: MarkVersion, new_boundary: BaseGeometry) -> BoundaryChange:
    """Change a field boundary (markgrænse) for a season; its areas stay inside it.

    One area that covered the whole boundary follows it. Otherwise each area is clipped to the
    new boundary, and land that is new to the boundary goes to the area it borders most. Land the
    areas left uncultivated before (gaps, PO 2026-12-13) stays so.
    """
    from markregister.markform import clean  # markform builds on this module

    new_boundary = clean(new_boundary)
    change = BoundaryChange()
    parts = parts_of(db, version)
    old_boundary = to_shape(version.geometri)
    version.geometri = ewkt(new_boundary)
    whole = len(parts) == 1 and (
        old_boundary.difference(to_shape(parts[0].geometri)).area <= TOLERANCE_M2
    )
    if whole or not parts:
        for p in parts:
            p.geometri = ewkt(new_boundary)
        db.flush()
        return change

    shapes = {p.id: to_shape(p.geometri).intersection(new_boundary) for p in parts}
    vanished = [p for p in parts if shapes[p.id].area < 1]
    for p in vanished:
        in_use = has_records(db, [p.id])
        if in_use:
            raise PartitionError(
                f"Dyrkningsomraade {p.navn} ville forsvinde med den nye grænse, "
                f"men har {in_use} registreret."
            )
    added = new_boundary.difference(old_boundary)
    remaining = [p for p in parts if p not in vanished]
    for piece in getattr(as_multipolygon(added), "geoms", []):
        if piece.area < 1 or not remaining:
            continue
        best = max(
            remaining,
            key=lambda p: (
                shapes[p.id].boundary.intersection(piece.boundary).length,
                shapes[p.id].area,
            ),
        )
        shapes[best.id] = shapes[best.id].union(piece)
        change.warnings.append(
            f"{piece.area / 10_000:.2f} ha nyt areal er lagt til område {best.navn}."
        )
    for p in vanished:
        change.warnings.append(
            f"Dyrkningsomraade {p.navn} ligger uden for den nye grænse og er fjernet."
        )
        db.delete(p)
    for p in remaining:
        before, after = to_shape(p.geometri).area, shapes[p.id].area
        p.geometri = ewkt(shapes[p.id])
        if before - after > TOLERANCE_M2:
            change.warnings.append(
                f"Dyrkningsomraade {p.navn} er beskåret med {(before - after) / 10_000:.2f} ha."
            )
    db.flush()
    check_partition(new_boundary, [shapes[p.id] for p in remaining], whole=False)
    return change


# --- splitting with drawn lines and merging (T1.9) ---

EXTEND_M = 2.0  # a line snapped exactly to the edge must still cross it
MIN_PIECE_M2 = 50.0  # smaller pieces are almost always a drawing slip


def _extend(line):
    """Lengthen both ends of a line by EXTEND_M along its first and last segment."""
    from shapely.geometry import LineString

    coords = list(line.coords)
    if len(coords) < 2:
        return line

    def push(a, b):  # move b away from a by EXTEND_M
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = (dx * dx + dy * dy) ** 0.5 or 1.0
        return (b[0] + dx / length * EXTEND_M, b[1] + dy / length * EXTEND_M)

    coords[0] = push(coords[1], coords[0])
    coords[-1] = push(coords[-2], coords[-1])
    return LineString(coords)


def split_geometries(geoms: list[BaseGeometry], lines: list) -> list[BaseGeometry]:
    """Cut polygons with lines (EPSG:25832). Each line must cut at least one polygon in two."""
    from shapely.geometry import LineString
    from shapely.ops import split

    pieces = [p for g in geoms for p in as_multipolygon(g).geoms]
    if not lines:
        raise PartitionError("Tegn mindst én delelinje.")
    for n, raw in enumerate(lines, start=1):
        if not isinstance(raw, LineString) or raw.length < 1:
            raise PartitionError(f"Delelinje {n} er ikke en linje.")
        line = _extend(raw)
        result, cut = [], False
        for poly in pieces:
            parts = [g for g in split(poly, line).geoms if g.area > 0.01]
            cut = cut or len(parts) > 1
            result.extend(parts)
        if not cut:
            raise PartitionError(
                f"Delelinje {n} krydser ikke marken helt. Tegn den fra kant til kant."
            )
        pieces = result
    small = [p for p in pieces if p.area < MIN_PIECE_M2]
    if small:
        raise PartitionError(
            f"Delingen giver et stykke på kun {small[0].area:.0f} m². Tegn linjen igen."
        )
    return pieces


def name_pieces(
    marknr: str, pieces: list[BaseGeometry], direction_line
) -> list[tuple[str, BaseGeometry]]:
    """Name strips 3a, 3b, ... in order across the (first) dividing line."""
    import string

    if len(pieces) == 1:
        return [(marknr, pieces[0])]
    (x1, y1), (x2, y2) = direction_line.coords[0], direction_line.coords[-1]
    nx, ny = -(y2 - y1), x2 - x1  # normal to the line
    if nx < 0 or (nx == 0 and ny < 0):  # a stable order: west->east, then south->north
        nx, ny = -nx, -ny
    ordered = sorted(pieces, key=lambda p: p.centroid.x * nx + p.centroid.y * ny)
    letters = list(string.ascii_lowercase)
    names = letters + [a + b for a in letters for b in letters]
    return [(f"{marknr}{names[i]}", p) for i, p in enumerate(ordered)]


def preview_split(
    db: Session, version: MarkVersion, marknr: str, lines: list
) -> list[tuple[str, BaseGeometry]]:
    """The strips a split would give, without saving anything."""
    current = [to_shape(p.geometri) for p in parts_of(db, version)]
    pieces = split_geometries(current, lines)
    named = name_pieces(marknr, pieces, lines[0])
    check_partition(to_shape(version.geometri), [g for _, g in named])
    return named


def split_field(
    db: Session, version: MarkVersion, marknr: str, lines: list
) -> list[Dyrkningsomraade]:
    return replace_parts(db, version, preview_split(db, version, marknr, lines))


def merge_parts(
    db: Session, version: MarkVersion, marknr: str, part_ids: list[int]
) -> list[Dyrkningsomraade]:
    """Merge two or more neighbouring strips into one, and rename all strips in order."""
    parts = parts_of(db, version)
    chosen = [p for p in parts if p.id in set(part_ids)]
    if len(chosen) < 2 or len(chosen) != len(set(part_ids)):
        raise PartitionError("Vælg mindst to områder i samme mark.")
    shapes = {p.id: to_shape(p.geometri) for p in parts}
    merged = unary_union([shapes[p.id] for p in chosen])
    if not isinstance(merged, Polygon):
        merged_mp = as_multipolygon(merged)
        if len(merged_mp.geoms) > 1:
            raise PartitionError("Områderne grænser ikke op til hinanden og kan ikke flettes.")
        merged = merged_mp.geoms[0]
    rest = [shapes[p.id] for p in parts if p not in chosen]
    pieces = [merged, *rest]
    if len(pieces) == 1:
        named = [(marknr, merged)]
    else:
        # keep the across-the-field order: sort along the line between the two outermost centroids
        from shapely.geometry import LineString

        cs = sorted(pieces, key=lambda g: (g.centroid.x, g.centroid.y))
        axis = LineString([cs[0].centroid, cs[-1].centroid])
        perpendicular = LineString(
            [
                (0, 0),
                (-(axis.coords[1][1] - axis.coords[0][1]), axis.coords[1][0] - axis.coords[0][0]),
            ]
        )
        named = name_pieces(marknr, pieces, perpendicular)
    return replace_parts(db, version, named)
