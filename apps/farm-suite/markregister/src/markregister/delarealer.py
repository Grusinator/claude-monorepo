"""Sub-areas (delarealer): every field version is covered by one or more parts, without gaps or
overlaps. Crops, field work and harvest belong to parts, so strips can differ (T1.7).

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

from markregister.models import Afgroedevalg, Delareal, MarkVersion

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


def parts_of(db: Session, version: MarkVersion) -> list[Delareal]:
    return list(
        db.scalars(
            select(Delareal)
            .where(Delareal.mark_version_id == version.id)
            .order_by(Delareal.sortering)
        )
    )


def check_partition(boundary: BaseGeometry, geometries: list[BaseGeometry]) -> None:
    """Raise PartitionError if the parts leave gaps or overlap by more than 0.01 ha."""
    if not geometries:
        raise PartitionError("En mark skal have mindst ét delareal.")
    for i, g in enumerate(geometries, start=1):
        if g.is_empty or g.area < 1:
            raise PartitionError(f"Delareal {i} er tomt.")
    overlap = sum(
        geometries[i].intersection(geometries[j]).area
        for i in range(len(geometries))
        for j in range(i + 1, len(geometries))
    )
    if overlap > TOLERANCE_M2:
        raise PartitionError(f"Delarealerne overlapper med {overlap / 10_000:.2f} ha.")
    union = unary_union(geometries)
    outside = union.difference(boundary).area
    if outside > TOLERANCE_M2:
        raise PartitionError(f"Delarealerne går {outside / 10_000:.2f} ha uden for marken.")
    gap = boundary.difference(union).area
    if gap > TOLERANCE_M2:
        raise PartitionError(f"Delarealerne dækker ikke {gap / 10_000:.2f} ha af marken.")


def new_version(
    db: Session, mark_id: int, aar: int, boundary: BaseGeometry, part_name: str
) -> MarkVersion:
    """A field version with exactly one part covering the whole field."""
    geometry = ewkt(boundary)
    version = MarkVersion(mark_id=mark_id, aar=aar, geometri=geometry)
    db.add(version)
    db.flush()
    db.add(Delareal(mark_version_id=version.id, navn=part_name, geometri=geometry, sortering=0))
    db.flush()
    return version


def replace_parts(
    db: Session, version: MarkVersion, parts: list[tuple[str, BaseGeometry]]
) -> list[Delareal]:
    """Replace a field version's parts with new ones (used when splitting into strips).

    Parts with crops or other data must not disappear silently, so the call is refused if any
    existing part has a crop choice. (Field work and harvest will be checked the same way.)
    """
    boundary = to_shape(version.geometri)
    check_partition(boundary, [g for _, g in parts])
    names = [n for n, _ in parts]
    if len(set(names)) != len(names):
        raise PartitionError("To delarealer har samme navn.")
    old = parts_of(db, version)
    if old and db.scalar(
        select(Afgroedevalg.id).where(Afgroedevalg.delareal_id.in_([p.id for p in old])).limit(1)
    ):
        raise PartitionError(
            "Marken har allerede afgrøder registreret på sine delarealer. "
            "Ret opdelingen for næste år."
        )
    for p in old:
        db.delete(p)
    db.flush()
    created = []
    for i, (name, geom) in enumerate(parts):
        part = Delareal(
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
    """Change a field's outer boundary and keep its parts covering it exactly.

    One part: it simply follows the new boundary. Several parts: each is clipped to the new
    boundary, and land that is new to the field goes to the part it borders most.
    """
    new_boundary = as_multipolygon(new_boundary)
    change = BoundaryChange()
    parts = parts_of(db, version)
    version.geometri = ewkt(new_boundary)
    if len(parts) <= 1:
        for p in parts:
            p.geometri = ewkt(new_boundary)
        db.flush()
        return change

    shapes = {p.id: to_shape(p.geometri).intersection(new_boundary) for p in parts}
    vanished = [p for p in parts if shapes[p.id].area < 1]
    for p in vanished:
        has_crop = db.scalar(select(Afgroedevalg.id).where(Afgroedevalg.delareal_id == p.id))
        if has_crop:
            raise PartitionError(
                f"Delareal {p.navn} ville forsvinde med den nye grænse, "
                "men har en afgrøde registreret."
            )
    added = new_boundary.difference(unary_union(list(shapes.values())))
    remaining = [p for p in parts if p not in vanished]
    for piece in getattr(as_multipolygon(added), "geoms", []):
        if piece.area < 1:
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
            f"{piece.area / 10_000:.2f} ha nyt areal er lagt til delareal {best.navn}."
        )
    for p in vanished:
        change.warnings.append(f"Delareal {p.navn} ligger uden for den nye grænse og er fjernet.")
        db.delete(p)
    for p in remaining:
        before, after = to_shape(p.geometri).area, shapes[p.id].area
        p.geometri = ewkt(shapes[p.id])
        if before - after > TOLERANCE_M2:
            change.warnings.append(
                f"Delareal {p.navn} er beskåret med {(before - after) / 10_000:.2f} ha."
            )
    db.flush()
    check_partition(new_boundary, [shapes[p.id] for p in remaining])
    return change
