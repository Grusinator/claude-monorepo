"""Markgrænser: the farm's own physical fields, bounded by ditches, hedges and roads (PO
2026-12-13). A markgrænse is a `Mark` (own number, alias `navn`) with a boundary per season
(`MarkVersion`); it changes slowly, and every year's boundary is kept. The season's dyrkningsområder
lie inside it (inddeling.py).

A markgrænse can be drawn, made from a field block (markblok) clipped to the farm's own land (the
blocks cross owners), taken from another year, adjusted, renamed or removed from a season.
"""

from dataclasses import dataclass, field

from shapely import unary_union
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister import inddeling, markblokke, marker, markform, omraader, plan, striber
from markregister.models import (
    Aktivitet,
    AktivitetOmraade,
    Dyrkningsomraade,
    Jordstykke,
    Mark,
    Markblok,
    MarkVersion,
)

OWN_LAND_MIN_M2 = 1_000.0


class BoundaryError(ValueError):
    pass


def _version(db: Session, mark_id: int, saeson: int) -> MarkVersion:
    v = db.scalar(
        select(MarkVersion).where(MarkVersion.mark_id == mark_id, MarkVersion.saeson == saeson)
    )
    if v is None:
        raise BoundaryError(f"Markgrænsen findes ikke i {saeson}.")
    return v


def own_land(db: Session, saeson: int, shape):
    """The part of a shape that is the farm's: its own parcels, and land it cultivates this
    season (rented land is not among the parcels). None when nothing is known."""
    farm = marker.default_farm(db)
    g = omraader.ewkt(shape)
    owned = [
        omraader.to_shape(x)
        for x in db.scalars(
            select(Jordstykke.geometri).where(
                Jordstykke.bedrift_id == farm.id,
                Jordstykke.valgt.is_(True),
                func.ST_Intersects(Jordstykke.geometri, func.ST_GeomFromEWKT(g)),
            )
        )
    ]
    owned += [
        omraader.to_shape(x)
        for x in db.scalars(
            select(Dyrkningsomraade.geometri)
            .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
            .where(
                MarkVersion.saeson == saeson,
                func.ST_Intersects(Dyrkningsomraade.geometri, func.ST_GeomFromEWKT(g)),
            )
        )
    ]
    if not owned:
        return None
    return shape.intersection(unary_union(owned))


def others(db: Session, saeson: int, skip_mark: int | None = None):
    rows = db.scalars(
        select(MarkVersion.geometri).where(
            MarkVersion.saeson == saeson, MarkVersion.mark_id != (skip_mark or -1)
        )
    )
    shapes = [omraader.to_shape(g) for g in rows]
    return unary_union(shapes) if shapes else None


def from_block(db: Session, saeson: int, block_id: int, marknr: str, navn: str | None):
    """A new markgrænse of a field block's land that is the farm's and in no other markgrænse."""
    block = db.get(Markblok, block_id)
    if block is None:
        raise BoundaryError("Markblokken findes ikke.")
    shape = omraader.to_shape(block.geometri)
    mine = own_land(db, saeson, shape)
    if mine is not None and mine.area >= OWN_LAND_MIN_M2:
        shape = mine
    taken = others(db, saeson)
    if taken is not None:
        shape = shape.difference(taken)
    pieces = markform.pieces(markform.close_gaps(shape))
    if not pieces:
        raise BoundaryError(f"Markblok {block.markbloknr} er allerede dækket af markgrænser.")
    try:
        version = marker.create_field(
            db, saeson, marknr, navn, omraader.as_multipolygon(pieces[0]), confirm_overlap=True
        )
    except marker.FieldError as e:
        raise BoundaryError(str(e)) from e
    version.markblok = block.markbloknr
    db.flush()
    note = (
        f"Blokken har {len(pieces) - 1} stykke(r) mere, der ikke hænger sammen med det største; "
        "opret dem for sig."
        if len(pieces) > 1
        else ""
    )
    return version, note


def take_from_year(db: Session, saeson: int, mark_id: int, fra: int) -> tuple[float, list[str]]:
    """The markgrænse as it was in another year."""
    old = _version(db, mark_id, fra)
    try:
        return marker.change_boundary(db, mark_id, saeson, omraader.to_shape(old.geometri))
    except marker.FieldError as e:
        raise BoundaryError(str(e)) from e


def remove(db: Session, saeson: int, mark_id: int) -> list[str]:
    """Take a markgrænse out of a season, with its dyrkningsområder (not if work is done)."""
    version = _version(db, mark_id, saeson)
    ids = [a.id for a in omraader.parts_of(db, version)]
    notes = []
    if ids:
        try:
            notes = inddeling.delete_areas(db, saeson, ids)
        except inddeling.DivisionError as e:
            raise BoundaryError(str(e)) from e
    db.delete(db.get(MarkVersion, version.id))
    db.flush()
    return notes


def history(db: Session, mark_id: int) -> list[tuple[int, float]]:
    """(season, hectares) for every year the markgrænse has a boundary, newest first."""
    return [
        (y, float(ha))
        for y, ha in db.execute(
            select(MarkVersion.saeson, MarkVersion.areal_ha)
            .where(MarkVersion.mark_id == mark_id)
            .order_by(MarkVersion.saeson.desc())
        )
    ]


def same_since(db: Session, version: MarkVersion) -> int:
    """The first season of the unbroken run of years with this same boundary."""
    year = version.saeson
    shape = omraader.to_shape(version.geometri)
    while True:
        prev = db.scalar(
            select(MarkVersion).where(
                MarkVersion.mark_id == version.mark_id, MarkVersion.saeson == year - 1
            )
        )
        if prev is None:
            return year
        p = omraader.to_shape(prev.geometri)
        if p.symmetric_difference(shape).area > omraader.TOLERANCE_M2:
            return year
        year -= 1


def geojson(db: Session, saeson: int) -> dict:
    rows = db.execute(
        select(MarkVersion, Mark)
        .join(Mark, Mark.id == MarkVersion.mark_id)
        .where(MarkVersion.saeson == saeson)
    ).all()
    counts = dict(
        db.execute(
            select(Dyrkningsomraade.mark_version_id, func.count())
            .where(Dyrkningsomraade.mark_version_id.in_([v.id for v, _ in rows] or [-1]))
            .group_by(Dyrkningsomraade.mark_version_id)
        ).all()
    )
    cultivated = dict(
        db.execute(
            select(Dyrkningsomraade.mark_version_id, func.sum(Dyrkningsomraade.areal_ha))
            .where(Dyrkningsomraade.mark_version_id.in_([v.id for v, _ in rows] or [-1]))
            .group_by(Dyrkningsomraade.mark_version_id)
        ).all()
    )
    years_of = {}
    for mid, y in db.execute(
        select(MarkVersion.mark_id, MarkVersion.saeson).where(
            MarkVersion.mark_id.in_([m.id for _, m in rows] or [-1])
        )
    ):
        years_of.setdefault(mid, []).append(y)
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "id": m.id,
                "properties": {
                    "marknr": m.marknr,
                    "navn": m.navn,
                    "kan_vandes": bool(m.kan_vandes),  # P16: set here, not on Afgrødeplan
                    "areal_ha": float(v.areal_ha),
                    "dyrket_ha": round(float(cultivated.get(v.id) or 0), 2),
                    "omraader": counts.get(v.id, 0),
                    "markblok": v.markblok,
                    "siden": same_since(db, v),
                    "aar": sorted((y for y in years_of.get(m.id, []) if y != saeson), reverse=True),
                },
                "geometry": marker.to_wgs84_geojson(omraader.to_shape(v.geometri)),
            }
            for v, m in rows
        ],
    }


# --- drawing a season's markgrænser anew from the field blocks (PO 2026-12-13) ---


@dataclass
class Redraw:
    graenser: list[str] = field(default_factory=list)  # "1 Bakken: 12.30 ha (1-0, 5-0c)"
    delt: list[str] = field(default_factory=list)  # areas cut by a new markgrænse
    fjernet: list[str] = field(default_factory=list)  # old season versions no longer used
    koersler_kopieret: int = 0


def _proposal(db: Session, saeson: int, land) -> list[tuple[str | None, object]]:
    """(field block, shape) per new markgrænse: each block's part of the farm's land (own parcels
    and the season's areas), split where ditches part it; land outside every block joins the
    markgrænse it touches, or becomes one of its own."""
    blocks = markblokke.of_year(db, saeson)
    farm = marker.default_farm(db)
    owned = [
        omraader.to_shape(g)
        for g in db.scalars(
            select(Jordstykke.geometri).where(
                Jordstykke.bedrift_id == farm.id, Jordstykke.valgt.is_(True)
            )
        )
    ]
    mine = unary_union([land, *owned])
    out: list[list] = []
    for b in blocks:
        shape = omraader.to_shape(b.geometri)
        if shape.intersection(land).area < omraader.TOLERANCE_M2:
            continue
        for piece in markform.pieces(markform.close_gaps(shape.intersection(mine))):
            if piece.intersection(land).area >= omraader.TOLERANCE_M2:
                out.append([b.markbloknr, piece])
    covered = unary_union([s for _, s in out]) if out else None
    rest = land.difference(covered) if covered is not None else land
    for bit in markform.pieces(rest):
        if bit.area < inddeling.MIN_PIECE_M2:
            continue
        near = [g for g in out if g[1].distance(bit) < markform.GAP_M]
        if near:
            best = max(near, key=lambda g: g[1].boundary.intersection(bit.buffer(0.5)).length)
            best[1] = markform.one_piece(markform.close_gaps(best[1].union(bit)))
        else:
            out.append([None, bit])
    # a sliver of one block can touch two others: keep shapes apart
    for i in range(len(out)):
        for j in range(i):
            out[i][1] = out[i][1].difference(out[j][1])
    return [(nr, markform.pieces(s)[0]) for nr, s in out if markform.pieces(s)]


def redraw(db: Session, saeson: int, save: bool = False) -> Redraw:
    """Make the season's markgrænser from the field blocks and move every area into the one it
    lies in (cut where it spans two). Fields keep their number, name and history where a new
    markgrænse covers most of them. Refused when the season has done work."""
    result = Redraw()
    versions = list(db.scalars(select(MarkVersion).where(MarkVersion.saeson == saeson)))
    areas = [a for v in versions for a in omraader.parts_of(db, v)]
    if not areas:
        raise BoundaryError(f"{saeson} har ingen dyrkningsområder.")
    done = db.scalar(
        select(Aktivitet.id)
        .join(AktivitetOmraade, AktivitetOmraade.aktivitet_id == Aktivitet.id)
        .where(
            AktivitetOmraade.omraade_id.in_([a.id for a in areas]),
            Aktivitet.status != "planlagt",
        )
        .limit(1)
    )
    if done:
        raise BoundaryError(f"{saeson} har udført arbejde; markgrænserne tegnes ikke om.")
    shape = {a.id: omraader.to_shape(a.geometri) for a in areas}
    land = unary_union(list(shape.values()))
    proposal = _proposal(db, saeson, land)

    # which old field each new markgrænse continues (largest overlaps first, each once)
    pairs = sorted(
        (
            (omraader.to_shape(v.geometri).intersection(g).area, i, v)
            for i, (_, g) in enumerate(proposal)
            for v in versions
        ),
        key=lambda t: -t[0],
    )
    owner: dict[int, MarkVersion] = {}
    used: set[int] = set()
    for overlap, i, v in pairs:
        if overlap < omraader.TOLERANCE_M2 or i in owner or v.id in used:
            continue
        owner[i] = v
        used.add(v.id)

    def main_of(i):
        names = [
            (a.indberetningsnr or a.navn).split("-", 1)[0]
            for a in areas
            if shape[a.id].intersection(proposal[i][1]).area > shape[a.id].area / 2
        ]
        return max(set(names), key=names.count) if names else "ny"

    farm = marker.default_farm(db)
    targets: list[MarkVersion | None] = []
    for i, (block_nr, g) in enumerate(proposal):
        v = owner.get(i)
        mark = db.get(Mark, v.mark_id) if v else None
        label = mark.marknr if mark else f"{main_of(i)} (ny)"
        inside = [
            a.navn for a in areas if shape[a.id].intersection(g).area >= inddeling.MIN_PIECE_M2
        ]
        result.graenser.append(
            f"{label}{' ' + mark.navn if mark and mark.navn else ''}: {g.area / 10_000:.2f} ha, "
            f"markblok {block_nr or '–'} ({', '.join(inside)})"
        )
        targets.append(v)
    for v in versions:
        if v.id not in used:
            result.fjernet.append(db.get(Mark, v.mark_id).marknr)
    for a in areas:
        hits = [
            (shape[a.id].intersection(g).area, i)
            for i, (_, g) in enumerate(proposal)
            if shape[a.id].intersects(g)
        ]
        hits = [h for h in hits if h[0] >= inddeling.MIN_PIECE_M2]
        if len(hits) > 1:
            result.delt.append(f"{a.navn} ({len(hits)} markgrænser)")
    if not save:
        return result

    # new or kept season versions
    for i, (block_nr, g) in enumerate(proposal):
        v = targets[i]
        if v is None:
            nr = main_of(i)
            if db.scalar(select(Mark.id).where(Mark.bedrift_id == farm.id, Mark.marknr == nr)):
                nr = markform.next_number(db, farm.id, nr)
            mark = Mark(bedrift_id=farm.id, marknr=nr, aktiv=True)
            db.add(mark)
            db.flush()
            v = MarkVersion(mark_id=mark.id, saeson=saeson, geometri=omraader.ewkt(g))
            db.add(v)
            db.flush()
            targets[i] = v
        v.geometri = omraader.ewkt(markform.clean(g))
        v.markblok = block_nr
    db.flush()
    passes = _distribute(db, areas, [(targets[i], g) for i, (_, g) in enumerate(proposal)])
    db.expire_all()
    for v in versions:
        if v.id not in used:
            left = omraader.parts_of(db, v)
            if left:  # nothing should be left; never lose an area silently
                raise BoundaryError(f"Markgrænse {v.mark_id} har stadig områder.")
            db.delete(db.get(MarkVersion, v.id))
    db.flush()
    result.koersler_kopieret = inddeling.settle_passes(db, saeson, passes)
    return result


def _distribute(db: Session, areas, targets: list) -> set[int]:
    """Move each area into the target (MarkVersion, shape) it lies in; an area that spans
    several is cut, and its planned work follows the pieces (done work stays on the retired
    area). Returns the passes on the areas, for inddeling.settle_passes."""
    shape = {a.id: omraader.to_shape(a.geometri) for a in areas}
    proposal = [(None, g) for _, g in targets]
    targets = [v for v, _ in targets]
    passes = set(
        db.scalars(
            select(AktivitetOmraade.aktivitet_id).where(
                AktivitetOmraade.omraade_id.in_([a.id for a in areas])
            )
        )
    )
    names = {a.id: a.navn for a in areas}
    for a in areas:  # names free while moving
        a.navn = f"~{a.id}"
    db.flush()
    for a in areas:
        hits = [
            (shape[a.id].intersection(g), i)
            for i, (_, g) in enumerate(proposal)
            if shape[a.id].intersects(g)
        ]
        hits = [(s, i) for s, i in hits if s.area >= inddeling.MIN_PIECE_M2]
        if not hits:
            a.navn = names[a.id]
            continue
        hits.sort(key=lambda h: -h[0].area)
        if len(hits) == 1 or hits[1][0].area < inddeling.MIN_PIECE_M2:
            s, i = hits[0]
            a.mark_version_id = targets[i].id
            a.geometri = omraader.ewkt(omraader.as_multipolygon(s))
            a.navn = inddeling._free_name(db, targets[i].id, names[a.id])
            db.flush()
            continue
        crop = plan._crop_of(db, a.id)
        made = []
        for s, i in hits:
            piece = Dyrkningsomraade(
                mark_version_id=targets[i].id,
                navn=inddeling._free_name(db, targets[i].id, names[a.id]),
                indberetningsnr=a.indberetningsnr,
                geometri=omraader.ewkt(omraader.as_multipolygon(s)),
                sortering=a.sortering,
                forgaenger_id=a.id,
            )
            db.add(piece)
            db.flush()
            made.append(piece)
        plan._retire(db, [a], made)
        if db.scalar(select(Dyrkningsomraade.id).where(Dyrkningsomraade.id == a.id)):
            a.navn = names[a.id]  # retired, kept for its history
        if crop:
            for piece in made:
                striber.set_crop(db, piece, crop)
        db.flush()
    db.expire_all()
    return passes


def tidy(db: Session, saeson: int, save: bool) -> list[str]:
    """Take the seams out of the season's markgrænser (markform.clean). Returns one line per
    markgrænse that changes; without `save` nothing is stored."""
    out = []
    for v in db.scalars(select(MarkVersion).where(MarkVersion.saeson == saeson)):
        old = omraader.to_shape(v.geometri)
        new = markform.clean(old)
        holes = sum(len(p.interiors) for p in omraader.as_multipolygon(old).geoms)
        holes_after = sum(len(p.interiors) for p in new.geoms)
        points, points_after = _points(old), _points(new)
        if (
            holes == holes_after
            and points == points_after
            and len(new.geoms) == len(omraader.as_multipolygon(old).geoms)
        ):
            continue
        mark = db.get(Mark, v.mark_id)
        out.append(
            f"{mark.marknr}{' ' + mark.navn if mark.navn else ''}: {holes} → {holes_after} huller, "
            f"{points} → {points_after} punkter, "
            f"{old.area / 10_000:.2f} → {new.area / 10_000:.2f} ha"
        )
        if save:
            omraader.set_boundary(db, v, new)
    db.flush()
    return out


def _points(g) -> int:
    return sum(
        len(p.exterior.coords) + sum(len(r.coords) for r in p.interiors)
        for p in omraader.as_multipolygon(g).geoms
    )


# --- split and join markgrænser (PO 2026-12-13) ---


@dataclass
class Division:
    graenser: list[tuple[str, object]] = field(default_factory=list)  # (marknr, shape)
    koersler_kopieret: int = 0


def _cut_areas_sown(db: Session, areas, pieces) -> None:
    """Areas that would be cut must not be sown (inddeling's rule)."""
    shape = {a.id: omraader.to_shape(a.geometri) for a in areas}
    cut = [
        a
        for a in areas
        if sum(shape[a.id].intersection(p).area >= inddeling.MIN_PIECE_M2 for p in pieces) > 1
    ]
    if cut:
        try:
            inddeling._not_sown(db, cut)
        except inddeling.DivisionError as e:
            raise BoundaryError(str(e)) from e


def split(db: Session, saeson: int, mark_id: int, lines: list, save: bool) -> Division:
    """Cut a markgrænse with drawn lines. The largest piece keeps the number, name and history;
    each other piece becomes a new markgrænse (number + b, c …). The areas follow; one that is
    crossed is cut (not when sown). Without `save` only the pieces are worked out."""
    version = _version(db, mark_id, saeson)
    mark = db.get(Mark, mark_id)
    try:
        pieces = omraader.split_geometries([omraader.to_shape(version.geometri)], lines)
    except omraader.PartitionError as e:
        raise BoundaryError(str(e)) from e
    pieces.sort(key=lambda p: -p.area)
    farm = marker.default_farm(db)
    taken = set(db.scalars(select(Mark.marknr).where(Mark.bedrift_id == farm.id)))
    numbers = [mark.marknr]
    for _ in pieces[1:]:
        nr = next(
            f"{mark.marknr[:19]}{c}"
            for c in "bcdefghijklmnopqrstuvwxyz"
            if f"{mark.marknr[:19]}{c}" not in taken
        )
        taken.add(nr)
        numbers.append(nr)
    result = Division(graenser=list(zip(numbers, pieces, strict=True)))
    areas = omraader.parts_of(db, version)
    _cut_areas_sown(db, areas, pieces)
    if not save:
        return result
    targets = [(version, pieces[0])]
    for nr, p in result.graenser[1:]:
        m = Mark(bedrift_id=farm.id, marknr=nr, aktiv=True)
        db.add(m)
        db.flush()
        v = MarkVersion(
            mark_id=m.id, saeson=saeson, geometri=omraader.ewkt(markform.clean(p)),
            markblok=version.markblok,
        )  # fmt: skip
        db.add(v)
        db.flush()
        targets.append((v, p))
    version.geometri = omraader.ewkt(markform.clean(pieces[0]))
    db.flush()
    passes = _distribute(db, areas, targets)
    db.flush()
    result.koersler_kopieret = inddeling.settle_passes(db, saeson, passes)
    return result


def join(db: Session, saeson: int, mark_ids: list[int]) -> Division:
    """Join touching markgrænser into one: the largest keeps its number, name and history, the
    others leave the season (their other years stay). Every area moves in unchanged."""
    versions = [_version(db, m, saeson) for m in dict.fromkeys(mark_ids)]
    if len(versions) < 2:
        raise BoundaryError("Vælg mindst to markgrænser.")
    shapes = {v.id: omraader.to_shape(v.geometri) for v in versions}
    if len(markform.components(shapes)) > 1:
        raise BoundaryError("Markgrænserne rører ikke hinanden.")
    versions.sort(key=lambda v: -shapes[v.id].area)
    keep = versions[0]
    union = markform.clean(markform.close_gaps(unary_union(list(shapes.values()))))
    areas = [a for v in versions for a in omraader.parts_of(db, v)]
    keep.geometri = omraader.ewkt(union)
    db.flush()
    passes = _distribute(db, areas, [(keep, union)])
    for v in versions[1:]:
        if omraader.parts_of(db, v):  # never lose an area silently
            raise BoundaryError(f"Markgrænse {db.get(Mark, v.mark_id).marknr} har stadig områder.")
        db.delete(db.get(MarkVersion, v.id))
    db.flush()
    mark = db.get(Mark, keep.mark_id)
    return Division(
        graenser=[(mark.marknr, union)],
        koersler_kopieret=inddeling.settle_passes(db, saeson, passes),
    )


# --- can it be irrigated (P16, PO 2026-12-14: moved here from Afgrødeplan) ---


class IrrigationError(ValueError):
    pass


def set_irrigable(db: Session, mark_id: int, kan: bool, saeson: int) -> Mark:
    """Water and equipment reach the markgrænse. It cannot be unset while an area of it is
    irrigated in the plan for `saeson` or later."""
    mark = db.get(Mark, mark_id)
    if mark is None:
        raise IrrigationError("Markgrænsen findes ikke.")
    if not kan:
        watered = db.scalars(
            select(Dyrkningsomraade.navn)
            .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
            .where(MarkVersion.mark_id == mark_id, MarkVersion.saeson >= saeson,
                   Dyrkningsomraade.vandes.is_(True))
        ).all()  # fmt: skip
        if watered:
            raise IrrigationError(
                f"Område {', '.join(watered)} vandes i planen."
                " Fjern vandingen på Afgrødeplan først."
            )
    mark.kan_vandes = kan
    db.flush()
    return mark
