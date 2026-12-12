"""Field years (markår): which fields the farm has in a season, chosen on a map.

The candidates are the fields reported in the single application (SGAV) for a source year, by any
farm: land can be let out and reported by the tenant. Each reported field (also a strip such as
5-0a1) is chosen on its own. Chosen strips with the same main number (5-0, 5-0a1, 5-3 …) become
cultivation areas of one field. Deselecting removes just that area from the season.
"""

from collections import defaultdict
from dataclasses import dataclass, field

import httpx
from pyproj import Transformer
from shapely.ops import unary_union
from shapely.validation import make_valid
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from markregister import ejendom, marker, omraader, striber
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
    """Take the area(s) covering a deselected reported field out of the season."""
    for area in _areas_under(db, farm, target, omraader.to_shape(r.geometri)):
        version = db.get(MarkVersion, area.mark_version_id)
        mark = db.get(Mark, version.mark_id)
        if _has_work(db, area.id):
            result.fejl.append(
                f"{area.navn} i mark {mark.marknr} har registreret markarbejde og fjernes ikke."
            )
            continue
        others = [a for a in omraader.parts_of(db, version) if a.id != area.id]
        name, marknr = area.navn, mark.marknr
        if not others:
            _drop_version(db, version)
            result.fjernet.append(f"mark {marknr}")
            continue
        db.execute(delete(Dyrkningsomraade).where(Dyrkningsomraade.id == area.id))
        db.flush()
        rest = unary_union([omraader.to_shape(a.geometri) for a in others])
        version.geometri = omraader.ewkt(rest)
        db.flush()
        result.fjernet.append(f"{name} fra mark {marknr}")


def _season_version(db: Session, farm: Bedrift, target: int, main: str) -> MarkVersion | None:
    """The season's field that already has strips with this main number (5-0, 5-0a1 …)."""
    vid = db.scalar(
        text(
            "SELECT mv.id FROM mark_version mv JOIN mark m ON m.id = mv.mark_id "
            "JOIN dyrkningsomraade d ON d.mark_version_id = mv.id "
            "WHERE m.bedrift_id = :f AND mv.saeson = :y AND split_part(d.navn, '-', 1) = :main "
            "AND d.navn LIKE '%-%' LIMIT 1"
        ),
        {"f": farm.id, "y": target, "main": main},
    )
    return db.get(MarkVersion, vid) if vid else None


def _mark_for(db: Session, farm: Bedrift, main: str, geom) -> Mark | None:
    """The same field in another season: strips with this main number there, or the same ground."""
    mid = db.scalar(
        text(
            "SELECT mv.mark_id FROM mark_version mv JOIN mark m ON m.id = mv.mark_id "
            "JOIN dyrkningsomraade d ON d.mark_version_id = mv.id "
            "WHERE m.bedrift_id = :f AND split_part(d.navn, '-', 1) = :main "
            "AND d.navn LIKE '%-%' AND ST_Intersects(mv.geometri, ST_GeomFromEWKT(:g)) "
            "ORDER BY mv.saeson DESC LIMIT 1"
        ),
        {"f": farm.id, "main": main, "g": omraader.ewkt(geom)},
    )
    if mid:
        return db.get(Mark, mid)
    match = ejendom._best_match(db, farm, geom, set())
    return match[0] if match else None


def _set_crops(db: Session, target: int, areas, parts, known: set[int], result: SaveResult):
    by_name = {a.navn: a for a in areas}
    for p in parts:
        area = by_name.get(p.marknr)
        if area is None or p.afgkode is None:
            continue
        if p.afgkode not in known:
            result.advarsler.append(
                f"{p.marknr}: afgrødekode {p.afgkode} ({p.afgroede}) findes ikke i kodelisten."
            )
            continue
        striber.set_crop(db, area, striber.CropInput(p.afgkode))


def _add_group(
    db: Session,
    farm: Bedrift,
    target: int,
    main: str,
    parts: list[FaellesskemaMark],
    known: set[int],
    result: SaveResult,
) -> None:
    """Chosen strips with one main number into the season, as areas of one field."""
    parts = sorted(parts, key=lambda p: ejendom._sort_key(p.marknr))
    geoms = {p.marknr: make_valid(omraader.to_shape(p.geometri)) for p in parts}
    version = _season_version(db, farm, target, main)
    if version is not None:  # the field is in the season already: add the new strips to it
        mark = db.get(Mark, version.mark_id)
        existing = omraader.parts_of(db, version)
        taken = unary_union([omraader.to_shape(a.geometri) for a in existing])
        names = {a.navn for a in existing}
        added = []
        for p in parts:
            piece = geoms[p.marknr].difference(taken)
            if p.marknr in names or piece.area < 1:
                result.sprunget_over.append(f"{p.marknr} ligger allerede i mark {mark.marknr}")
                continue
            area = Dyrkningsomraade(
                mark_version_id=version.id,
                navn=p.marknr,
                geometri=omraader.ewkt(piece),
                sortering=len(existing) + len(added),
            )
            db.add(area)
            added.append(area)
            taken = taken.union(piece)
        if not added:
            return
        version.geometri = omraader.ewkt(taken)
        db.flush()
        _set_crops(db, target, added, parts, known, result)
        result.tilfoejet.append(f"{', '.join(a.navn for a in added)} i mark {mark.marknr}")
        return
    boundary = omraader.as_multipolygon(unary_union(list(geoms.values())))
    mark = _mark_for(db, farm, main, boundary)
    if mark is not None and db.scalar(
        select(MarkVersion.id).where(MarkVersion.mark_id == mark.id, MarkVersion.saeson == target)
    ):
        mark = None  # that field has another shape this season: make a new one
    if mark is None:
        mark = Mark(
            bedrift_id=farm.id, marknr=ejendom._free_number(db, farm, main, target), aktiv=True
        )
        db.add(mark)
        db.flush()
    version = omraader.new_version(db, mark.id, target, boundary, part_name=parts[0].marknr)
    version.markblok = parts[0].markblok
    areas = omraader.parts_of(db, version)
    if len(parts) > 1:
        pieces, taken = [], None
        for p in parts:
            g = geoms[p.marknr]
            piece = g if taken is None else g.difference(taken)
            taken = g if taken is None else taken.union(g)
            if piece.area >= 1:
                pieces.append((p.marknr, piece))
        try:
            areas = omraader.replace_parts(db, version, pieces)
        except omraader.PartitionError as e:
            result.advarsler.append(f"Mark {mark.marknr}: lagt ind som ét område ({e}).")
    _set_crops(db, target, areas, parts, known, result)
    result.tilfoejet.append(f"{', '.join(p.marknr for p in parts)} i mark {mark.marknr}")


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
    groups: dict[tuple, list[FaellesskemaMark]] = defaultdict(list)
    for rid in dict.fromkeys(add_ids):
        r = db.get(FaellesskemaMark, rid)
        if r is None:
            continue
        if _selected(db, farm, target, omraader.to_shape(r.geometri)):
            result.sprunget_over.append(f"{r.marknr} er allerede i markåret")
            continue
        groups[(r.cvr, ejendom._main_number(r.marknr))].append(r)
    known = set(db.scalars(select(Afgroede.kode)))
    for (_, main), parts in sorted(groups.items(), key=lambda kv: ejendom._sort_key(kv[0][1])):
        _add_group(db, farm, target, main, parts, known, result)
    db.flush()
    return result
