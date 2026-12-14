"""Field years (markår): which land the farm cultivates in a season, chosen on a map.

The candidates are the fields reported in the single application (SGAV) for a source year, by any
farm: land can be let out and reported by the tenant. Each reported field (also a strip such as
5-0a1) is chosen on its own and becomes a dyrkningsområde with that reported number, cut along the
season's markgrænser (PO 2026-12-13). Land that lies in no markgrænse gets a new one (touching
reported fields share it). Deselecting removes just the areas; the markgrænser stay.
"""

from dataclasses import dataclass, field

import httpx
from pyproj import Transformer
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from shapely.validation import make_valid
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from markregister import ejendom, marker, markform, omraader, striber
from markregister.adapters import sgav
from markregister.models import (
    Afgroede,
    AktivitetOmraade,
    Bedrift,
    Dyrkningsomraade,
    FaellesskemaMark,
    Mark,
    MarkVersion,
)

MIN_PIECE_M2 = 50.0
MAX_AREA_M2 = 25_000_000  # the map must be zoomed in to at most 5 x 5 km
SHARE = (
    ejendom.SAME_FIELD_SHARE
)  # a reported field is "in" the season when an area covers half of it
TO_UTM = Transformer.from_crs(4326, 25832, always_xy=True).transform


class FieldYearError(ValueError):
    pass


def seasons(db: Session) -> list[int]:
    return marker.years_with_fields(db)


def source_years() -> list[int]:
    """Years with published reported fields, newest first."""
    return list(range(sgav.latest_year(), sgav.FIRST_YEAR - 1, -1))


def new_year_choices(db: Session) -> list[int]:
    existing = set(seasons(db))
    return [y for y in range(sgav.latest_year() + 1, sgav.FIRST_YEAR - 1, -1) if y not in existing]


def default_source(target: int) -> int:
    """The target year's own reported fields if published, else the newest year before it."""
    return min(target, sgav.latest_year())


def _areas_under(db: Session, farm: Bedrift, target: int, geom) -> list[Dyrkningsomraade]:
    """The season's cultivation areas that cover at least half of a reported field."""
    ids = db.scalars(
        text(
            "SELECT d.id FROM dyrkningsomraade d "
            "JOIN mark_version mv ON mv.id = d.mark_version_id JOIN mark m ON m.id = mv.mark_id "
            "WHERE m.bedrift_id = :f AND mv.saeson = :y "
            "AND ST_Intersects(d.geometri, ST_GeomFromEWKT(:g)) "
            "AND ST_Area(ST_Intersection(d.geometri, ST_GeomFromEWKT(:g))) >= :min"
        ),
        {"g": omraader.ewkt(geom), "f": farm.id, "y": target, "min": SHARE * geom.area},
    ).all()
    return [db.get(Dyrkningsomraade, i) for i in ids]


def _selected(db: Session, farm: Bedrift, target: int, geom) -> bool:
    return bool(_areas_under(db, farm, target, geom))


def _geojson(db: Session, target: int, rows: list[FaellesskemaMark]) -> dict:
    farm = marker.default_farm(db)
    features = []
    for r in rows:
        g = omraader.to_shape(r.geometri)
        features.append(
            {
                "type": "Feature",
                "geometry": marker.to_wgs84_geojson(g),
                "properties": {
                    "id": r.id,
                    "marknr": r.marknr,
                    "afgroede": r.afgroede,
                    "areal_ha": round(g.area / 10_000, 2),
                    "cvr": r.cvr or None,
                    "hovednr": ejendom._main_number(r.marknr),
                    "valgt": _selected(db, farm, target, g),
                },
            }
        )
    return {"type": "FeatureCollection", "features": features}


def candidates_in_box(
    db: Session,
    target: int,
    source: int,
    wgs84_bounds: tuple[float, float, float, float],
    http: httpx.Client | None = None,
) -> dict:
    """Reported fields of the source year inside the map's view (west, south, east, north)."""
    w, s, e, n = wgs84_bounds
    (minx, miny), (maxx, maxy) = TO_UTM(w, s), TO_UTM(e, n)
    if (maxx - minx) * (maxy - miny) > MAX_AREA_M2:
        raise FieldYearError("Zoom ind for at se markerne.")
    bounds = (minx, miny, maxx, maxy)
    try:
        ejendom._cache_fields(db, sgav.fields_in_bbox(bounds, source, http or sgav.client()))
    except sgav.SgavError as e:
        raise FieldYearError(str(e)) from e
    from sqlalchemy import func

    rows = db.scalars(
        select(FaellesskemaMark).where(
            FaellesskemaMark.aar == source,
            func.ST_Intersects(FaellesskemaMark.geometri, func.ST_MakeEnvelope(*bounds, 25832)),
        )
    ).all()
    return _geojson(db, target, list(rows))


def candidates_for_cvr(
    db: Session, target: int, source: int, cvr: str, http: httpx.Client | None = None
) -> dict:
    """Every field reported under one CVR in the source year (the "select all from CVR" filter)."""
    cvr = "".join((cvr or "").split())
    if not sgav.CVR_RE.match(cvr):
        raise FieldYearError("Et CVR-nummer er 8 cifre.")
    try:
        ejendom._cache_fields(db, sgav.fields_by_cvr(cvr, source, http or sgav.client()))
    except sgav.SgavError as e:
        raise FieldYearError(str(e)) from e
    rows = db.scalars(
        select(FaellesskemaMark).where(FaellesskemaMark.aar == source, FaellesskemaMark.cvr == cvr)
    ).all()
    return _geojson(db, target, list(rows))


@dataclass
class SaveResult:
    tilfoejet: list[str] = field(default_factory=list)  # "5-0, 5-0a1 i mark 5"
    fjernet: list[str] = field(default_factory=list)
    sprunget_over: list[str] = field(default_factory=list)  # chosen, but already in the season
    fejl: list[str] = field(default_factory=list)
    advarsler: list[str] = field(default_factory=list)


def _has_work(db: Session, area_id: int) -> bool:
    return bool(
        db.scalar(
            select(AktivitetOmraade.aktivitet_id)
            .where(AktivitetOmraade.omraade_id == area_id)
            .limit(1)
        )
    )


def _drop_version(db: Session, version: MarkVersion) -> None:
    mark_id = version.mark_id
    db.execute(delete(MarkVersion).where(MarkVersion.id == version.id))  # areas and crops follow
    db.flush()
    db.expire_all()
    if not db.scalar(select(MarkVersion.id).where(MarkVersion.mark_id == mark_id)):
        db.execute(delete(Mark).where(Mark.id == mark_id))


def _remove(db: Session, farm: Bedrift, target: int, r: FaellesskemaMark, result: SaveResult):
    """Take the area(s) covering a deselected reported field out of the season (not the
    markgrænse)."""
    for area in _areas_under(db, farm, target, omraader.to_shape(r.geometri)):
        version = db.get(MarkVersion, area.mark_version_id)
        mark = db.get(Mark, version.mark_id)
        if _has_work(db, area.id):
            result.fejl.append(
                f"{area.navn} i markgrænse {mark.marknr} har registreret markarbejde "
                "og fjernes ikke."
            )
            continue
        name, marknr = area.navn, mark.marknr
        if len(omraader.parts_of(db, version)) == 1:  # its last area: not in the season at all
            _drop_version(db, version)
            result.fjernet.append(f"markgrænse {marknr}")
            continue
        db.execute(delete(Dyrkningsomraade).where(Dyrkningsomraade.id == area.id))
        db.flush()
        result.fjernet.append(f"{name} fra markgrænse {marknr}")


def _set_crop(db: Session, area: Dyrkningsomraade, p: FaellesskemaMark, known, result):
    if p.afgkode is None:
        return
    if p.afgkode not in known:
        result.advarsler.append(
            f"{p.marknr}: afgrødekode {p.afgkode} ({p.afgroede}) findes ikke i kodelisten."
        )
        return
    striber.set_crop(db, area, striber.CropInput(p.afgkode))


def _free_name(db: Session, version_id: int, name: str) -> str:
    taken = set(
        db.scalars(
            select(Dyrkningsomraade.navn).where(Dyrkningsomraade.mark_version_id == version_id)
        )
    )
    while name in taken:
        name += "'"
    return name[:50]


def _add_area(db, version: MarkVersion, p: FaellesskemaMark, piece, known, result) -> str:
    order = db.scalar(select(func.count()).where(Dyrkningsomraade.mark_version_id == version.id))
    area = Dyrkningsomraade(
        mark_version_id=version.id,
        navn=_free_name(db, version.id, p.marknr),
        indberetningsnr=p.marknr[:20],
        geometri=omraader.ewkt(omraader.as_multipolygon(piece)),
        sortering=order or 0,
    )
    db.add(area)
    db.flush()
    _set_crop(db, area, p, known, result)
    return area.navn


def _free_land(db: Session, version: MarkVersion):
    shape = omraader.to_shape(version.geometri)
    taken = [omraader.to_shape(a.geometri) for a in omraader.parts_of(db, version)]
    return shape.difference(unary_union(taken)) if taken else shape


def _grow(db: Session, target: int, main: str, shape) -> MarkVersion | None:
    """The season's markgrænse that has areas with this main number and touches the shape,
    grown to take it in."""
    for v in db.scalars(select(MarkVersion).where(MarkVersion.saeson == target)):
        own = omraader.to_shape(v.geometri)
        if own.distance(shape) >= markform.GAP_M:
            continue
        mains = {
            ejendom._main_number(a.indberetningsnr or a.navn) for a in omraader.parts_of(db, v)
        }
        mark = db.get(Mark, v.mark_id)
        if main in mains or main == mark.marknr:
            v.geometri = omraader.ewkt(markform.clean(markform.one_piece(own.union(shape))))
            db.flush()
            return v
    return None


def save(
    db: Session,
    target: int,
    add_ids: list[int],
    remove_ids: list[int],
    http: httpx.Client | None = None,
) -> SaveResult:
    """Apply the map's selection to the season: remove the deselected, add the newly selected."""
    farm = marker.default_farm(db)
    result = SaveResult()
    for rid in dict.fromkeys(remove_ids):
        r = db.get(FaellesskemaMark, rid)
        if r is not None:
            _remove(db, farm, target, r, result)
    chosen = []
    for rid in dict.fromkeys(add_ids):
        r = db.get(FaellesskemaMark, rid)
        if r is None:
            continue
        if _selected(db, farm, target, omraader.to_shape(r.geometri)):
            result.sprunget_over.append(f"{r.marknr} er allerede i markåret")
            continue
        chosen.append(r)
    chosen.sort(key=lambda r: ejendom._sort_key(r.marknr))
    known = set(db.scalars(select(Afgroede.kode)))
    outside: dict[tuple[str, int], BaseGeometry] = {}
    by_nr = {r.marknr: r for r in chosen}
    for r in chosen:
        g = make_valid(omraader.to_shape(r.geometri))
        versions = db.scalars(
            select(MarkVersion).where(
                MarkVersion.saeson == target,
                func.ST_Intersects(MarkVersion.geometri, func.ST_GeomFromEWKT(omraader.ewkt(g))),
            )
        ).all()
        placed = []
        for v in versions:
            piece = g.intersection(_free_land(db, v))
            if piece.area < MIN_PIECE_M2:
                continue
            mark = db.get(Mark, v.mark_id)
            placed.append(f"{_add_area(db, v, r, piece, known, result)} i markgrænse {mark.marknr}")
        all_bounds = [omraader.to_shape(v.geometri) for v in versions]
        rest = g.difference(unary_union(all_bounds)) if all_bounds else g
        for i, bit in enumerate(markform.pieces(rest)):
            if bit.area >= max(MIN_PIECE_M2, 0.05 * g.area):
                outside[(r.marknr, i)] = bit
        result.tilfoejet.extend(placed)
    # land in no markgrænse: touching reported fields with one main number share a new one
    by_main: dict[str, dict] = {}
    for key, bit in outside.items():
        by_main.setdefault(ejendom._main_number(key[0]), {})[key] = bit
    groups = [g for part in by_main.values() for g in markform.components(part)]
    for group in groups:
        shape = markform.one_piece(markform.close_gaps(unary_union([outside[n] for n in group])))
        first = by_nr[group[0][0]]
        main = ejendom._main_number(first.marknr)
        grown = _grow(db, target, main, shape)
        if grown is not None:  # it lies against a markgrænse with that number: it grows
            names = [
                _add_area(db, grown, by_nr[n[0]], outside[n], known, result)
                for n in group
                if outside[n].area >= MIN_PIECE_M2
            ]
            mark = db.get(Mark, grown.mark_id)
            result.tilfoejet.append(f"{', '.join(names)} i markgrænse {mark.marknr}")
            continue
        match = ejendom._best_match(db, farm, shape, set())
        mark = match[0] if match else None
        if mark is not None and db.scalar(
            select(MarkVersion.id).where(
                MarkVersion.mark_id == mark.id, MarkVersion.saeson == target
            )
        ):
            mark = None
        if mark is None:
            mark = Mark(
                bedrift_id=farm.id, marknr=ejendom._free_number(db, farm, main, target), aktiv=True
            )
            db.add(mark)
            db.flush()
        version = MarkVersion(
            mark_id=mark.id, saeson=target, geometri=omraader.ewkt(shape), markblok=first.markblok
        )
        db.add(version)
        db.flush()
        names = []
        for n in group:
            piece = outside[n].intersection(_free_land(db, version))
            if piece.area >= MIN_PIECE_M2:
                names.append(_add_area(db, version, by_nr[n[0]], piece, known, result))
        result.tilfoejet.append(f"{', '.join(names)} i markgrænse {mark.marknr}")
    db.flush()
    return result
