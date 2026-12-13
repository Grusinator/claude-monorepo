"""Dyrkningsområder: the season's pieces of the field boundaries (PO 2026-12-13).

Areas lie inside one markgrænse each and never overlap; land they do not cover is not cultivated
that season. Any area can be split, deleted or renamed, and areas that touch can be joined, even
with different reported numbers, but never across markgrænser. Until an area is sown its layout is
free: planned work follows the new areas (when joining, every pass is kept); done work keeps
pointing to the old areas, which are retired.
"""

from collections import defaultdict

from shapely import unary_union
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from markregister import markform, omraader, plan, saesonplan, striber
from markregister.models import (
    Afgroedevalg,
    Aktivitet,
    AktivitetOmraade,
    Dyrkningsomraade,
    Mark,
    MarkVersion,
)

MIN_PIECE_M2 = 50.0


class DivisionError(ValueError):
    pass


def _version(db: Session, mark_id: int, saeson: int) -> MarkVersion:
    v = db.scalar(
        select(MarkVersion).where(MarkVersion.mark_id == mark_id, MarkVersion.saeson == saeson)
    )
    if v is None:
        raise DivisionError(f"Markgrænsen findes ikke i {saeson}.")
    return v


def _areas(db: Session, saeson: int, ids: list[int]) -> list[Dyrkningsomraade]:
    try:
        return plan._areas(db, saeson, ids)
    except plan.PlanError as e:
        raise DivisionError(str(e)) from e


def _not_sown(db: Session, areas) -> None:
    sown = plan._sown(db, [a.id for a in areas])
    if sown:
        raise DivisionError(plan.LOCKED.format(sown))


def _free_name(db: Session, version_id: int, name: str, skip=frozenset()) -> str:
    taken = {
        n
        for i, n in db.execute(
            select(Dyrkningsomraade.id, Dyrkningsomraade.navn).where(
                Dyrkningsomraade.mark_version_id == version_id
            )
        )
        if i not in skip
    }
    while name in taken:
        name += "'"
    return name[:50]


# --- split ---


def split(db: Session, saeson: int, area_ids: list[int], lines: list, save: bool):
    """Cut the chosen areas along drawn lines (each area by the lines that cross it). Returns
    (name, shape) of the chosen areas after the cut."""
    areas = _areas(db, saeson, area_ids)
    result, cut = [], []
    for a in areas:
        shape = omraader.to_shape(a.geometri)
        mine = [ln for ln in lines if ln.intersects(shape)]
        pieces = []
        if mine:
            try:
                pieces = plan.preview_split(db, saeson, a.id, mine)
            except plan.PlanError:
                pieces = []
        if len(pieces) > 1:
            cut.append((a, mine))
            result.extend(pieces)
        else:
            result.append((a.navn, shape))
    if not cut:
        raise DivisionError("Linjen deler ingen af de valgte områder. Tegn den fra kant til kant.")
    if save:
        _not_sown(db, [a for a, _ in cut])
        for a, mine in cut:
            nr = a.indberetningsnr
            for piece in plan.split_area(db, saeson, a.id, mine):
                piece.indberetningsnr = nr
        db.flush()
    return result


# --- join ---


def join(db: Session, saeson: int, area_ids: list[int]) -> Dyrkningsomraade:
    """Join touching areas of one markgrænse into one new area (the largest's name, number and
    crop). Every planned pass on them is kept."""
    areas = _areas(db, saeson, area_ids)
    if len(areas) < 2:
        raise DivisionError("Vælg mindst to dyrkningsområder.")
    if len({a.mark_version_id for a in areas}) > 1:
        raise DivisionError(
            "Områderne ligger i forskellige markgrænser. Ret markgrænsen, hvis de hører sammen."
        )
    _not_sown(db, areas)
    version = db.get(MarkVersion, areas[0].mark_version_id)
    union = unary_union([omraader.to_shape(a.geometri) for a in areas])
    try:
        merged = markform.one_piece(markform.close_gaps(union))
    except markform.ShapeError as e:
        raise DivisionError("Områderne rører ikke hinanden.") from e
    merged = merged.intersection(omraader.to_shape(version.geometri))
    chosen = {a.id for a in areas}
    others = [
        omraader.to_shape(a.geometri) for a in omraader.parts_of(db, version) if a.id not in chosen
    ]
    if others:
        merged = merged.difference(unary_union(others))
    largest = max(areas, key=lambda a: float(a.areal_ha))
    crop = plan._crop_of(db, largest.id)
    name = largest.navn
    joined = Dyrkningsomraade(
        mark_version_id=version.id,
        navn=f"{name[:48]}~~",
        indberetningsnr=largest.indberetningsnr,
        geometri=omraader.ewkt(omraader.as_multipolygon(merged)),
        sortering=largest.sortering,
        forgaenger_id=largest.id,
    )
    db.add(joined)
    db.flush()
    plan._retire(db, areas, [joined])
    joined.navn = name
    db.flush()
    if crop:
        striber.set_crop(db, joined, crop)
    db.refresh(joined)
    return joined


# --- delete ---


def delete_areas(db: Session, saeson: int, area_ids: list[int]) -> list[str]:
    """Take areas out of the season. The markgrænse stays; the land is then not cultivated.
    Planned passes only on these areas are deleted; passes that also cover other areas stay."""
    areas = _areas(db, saeson, area_ids)
    ids = [a.id for a in areas]
    links = db.execute(
        select(
            AktivitetOmraade.aktivitet_id,
            AktivitetOmraade.omraade_id,
            Aktivitet.status,
            Aktivitet.slettet,
        )
        .join(Aktivitet, Aktivitet.id == AktivitetOmraade.aktivitet_id)
        .where(AktivitetOmraade.omraade_id.in_(ids))
    ).all()
    done = {o for _, o, status, slettet in links if status != "planlagt" and slettet is None}
    if done:
        name = next(a.navn for a in areas if a.id in done)
        raise DivisionError(f"{name} har udført arbejde og kan ikke slettes.")
    gone = 0
    already = {a for a, _, _, slettet in links if slettet is not None}
    for aid in sorted({a for a, _, _, _ in links}):
        db.execute(
            delete(AktivitetOmraade).where(
                AktivitetOmraade.aktivitet_id == aid, AktivitetOmraade.omraade_id.in_(ids)
            )
        )
        rest = list(
            db.scalars(
                select(AktivitetOmraade.omraade_id).where(AktivitetOmraade.aktivitet_id == aid)
            )
        )
        if aid in already:  # deleted before: only the link had to go
            continue
        if rest:  # it also covers other areas: keep it, without these
            act = db.get(Aktivitet, aid)
            keep = unary_union(
                [omraader.to_shape(db.get(Dyrkningsomraade, o).geometri) for o in rest]
            )
            act.geometri = omraader.ewkt(
                omraader.as_multipolygon(omraader.to_shape(act.geometri).intersection(keep))
            )
        else:
            plan.delete_planned(db, aid)
            gone += 1
    db.execute(delete(Afgroedevalg).where(Afgroedevalg.omraade_id.in_(ids)))
    db.execute(delete(Dyrkningsomraade).where(Dyrkningsomraade.id.in_(ids)))
    db.flush()
    db.expire_all()
    if not gone:
        return []
    return [f"{gone} planlagt{'e' if gone > 1 else ''} kørsel{'er' if gone > 1 else ''} slettet."]


# --- draw a new area, rename ---


def new_area(db: Session, saeson: int, geom, navn: str | None) -> Dyrkningsomraade:
    """A drawn area: clipped to the markgrænse it lies most in, minus the areas already there."""
    g = omraader.ewkt(geom)
    version = db.scalar(
        select(MarkVersion)
        .where(MarkVersion.saeson == saeson)
        .where(func.ST_Intersects(MarkVersion.geometri, func.ST_GeomFromEWKT(g)))
        .order_by(
            func.ST_Area(func.ST_Intersection(MarkVersion.geometri, func.ST_GeomFromEWKT(g))).desc()
        )
        .limit(1)
    )
    if version is None:
        raise DivisionError("Tegn området inden for en markgrænse.")
    shape = geom.intersection(omraader.to_shape(version.geometri))
    others = [omraader.to_shape(a.geometri) for a in omraader.parts_of(db, version)]
    if others:
        shape = shape.difference(unary_union(others))
    pieces = markform.pieces(shape)
    if not pieces or pieces[0].area < MIN_PIECE_M2:
        raise DivisionError("Der er ingen fri jord i markgrænsen, hvor du har tegnet.")
    mark = db.get(Mark, version.mark_id)
    name = (navn or "").strip() or f"{mark.marknr}-{len(others) + 1}"
    area = Dyrkningsomraade(
        mark_version_id=version.id,
        navn=_free_name(db, version.id, name),
        geometri=omraader.ewkt(pieces[0]),
        sortering=len(others),
    )
    db.add(area)
    db.flush()
    db.refresh(area)
    return area


def fill_boundary(db: Session, saeson: int, mark_id: int, navn: str | None) -> Dyrkningsomraade:
    """A new area on the free land of a markgrænse: the whole markgrænse when it has no areas."""
    version = _version(db, mark_id, saeson)
    return new_area(db, saeson, omraader.to_shape(version.geometri), navn)


def reshape(db: Session, saeson: int, area_id: int, geom) -> Dyrkningsomraade:
    """A redrawn area: kept inside its markgrænse and off the other areas. Planned passes follow
    (a pass on whole areas gets the new surface); an area with done work is not changed."""
    (area,) = _areas(db, saeson, [area_id])
    links = db.execute(
        select(AktivitetOmraade, Aktivitet)
        .join(Aktivitet, Aktivitet.id == AktivitetOmraade.aktivitet_id)
        .where(AktivitetOmraade.omraade_id == area.id, Aktivitet.slettet.is_(None))
    ).all()
    if any(a.status != "planlagt" for _, a in links):
        raise DivisionError(f"{area.navn} har udført arbejde, så grænsen kan ikke rettes.")
    version = db.get(MarkVersion, area.mark_version_id)
    shape = geom.intersection(omraader.to_shape(version.geometri))
    others = [
        omraader.to_shape(a.geometri) for a in omraader.parts_of(db, version) if a.id != area.id
    ]
    if others:
        shape = shape.difference(unary_union(others))
    pieces = markform.pieces(shape)
    if not pieces or pieces[0].area < MIN_PIECE_M2:
        raise DivisionError("Området skal ligge i markgrænsen, uden for de andre områder.")
    new = omraader.as_multipolygon(unary_union(pieces))
    area.geometri = omraader.ewkt(new)
    db.flush()
    for link, act in links:
        if act.flade_kilde == "omraader":
            ids = db.scalars(
                select(AktivitetOmraade.omraade_id).where(AktivitetOmraade.aktivitet_id == act.id)
            ).all()
            act.geometri = omraader.ewkt(
                omraader.as_multipolygon(
                    unary_union(
                        [omraader.to_shape(db.get(Dyrkningsomraade, o).geometri) for o in ids]
                    )
                )
            )
        surface = omraader.to_shape(act.geometri).intersection(new)
        link.areal_ha = round(surface.area / 10_000, 4)
    db.flush()
    db.refresh(area)
    return area


def rename(db: Session, saeson: int, area_id: int, navn: str, nr: str | None) -> Dyrkningsomraade:
    (area,) = _areas(db, saeson, [area_id])
    navn = (navn or "").strip()[:50]
    if not navn:
        raise DivisionError("Skriv et navn.")
    if navn != area.navn and _free_name(db, area.mark_version_id, navn) != navn:
        raise DivisionError(f"Der er allerede et område, der hedder {navn}, i markgrænsen.")
    area.navn = navn
    area.indberetningsnr = (nr or "").strip()[:20] or None
    db.flush()
    return area


# --- areas that moved to other markgrænser ---


def settle_passes(db: Session, saeson: int, pass_ids) -> int:
    """After areas moved to other markgrænser: a planned pass whose areas now lie in several
    markgrænser keeps the largest group and is copied to the others. Returns copies made."""
    copies = 0
    for pid in sorted(set(pass_ids)):
        act = db.get(Aktivitet, pid)
        if act is None or act.status != "planlagt" or act.slettet is not None:
            continue
        rows = db.execute(
            select(Dyrkningsomraade, MarkVersion.mark_id)
            .join(AktivitetOmraade, AktivitetOmraade.omraade_id == Dyrkningsomraade.id)
            .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
            .where(AktivitetOmraade.aktivitet_id == pid)
        ).all()
        groups: dict[int, list[Dyrkningsomraade]] = defaultdict(list)
        for area, mark_id in rows:
            groups[mark_id].append(area)
        if not groups:
            continue
        keep = max(groups, key=lambda m: sum(float(a.areal_ha) for a in groups[m]))
        db.execute(update(Aktivitet).where(Aktivitet.id == pid).values(mark_id=keep))
        for mark_id, group in groups.items():
            if mark_id == keep:
                continue
            ids = [a.id for a in group]
            copies += len(saesonplan.copy(db, saeson, groups[keep][0].id, ids, [pid], None))
            db.execute(
                delete(AktivitetOmraade).where(
                    AktivitetOmraade.aktivitet_id == pid, AktivitetOmraade.omraade_id.in_(ids)
                )
            )
        if len(groups) > 1:
            keep_shape = unary_union([omraader.to_shape(a.geometri) for a in groups[keep]])
            act.geometri = omraader.ewkt(
                omraader.as_multipolygon(omraader.to_shape(act.geometri).intersection(keep_shape))
            )
        db.flush()
    return copies
