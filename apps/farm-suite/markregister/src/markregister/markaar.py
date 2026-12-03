"""Field years (markår): which fields the farm has in a season, chosen on a map.

The candidates are the fields reported in the single application (SGAV) for a source year, by any
farm: land can be let out and reported by the tenant. Selecting one adds it, with its sub-fields
(3-0, 3-1 …), to the season; deselecting removes it from the season again.
"""

from collections import defaultdict
from dataclasses import dataclass, field

import httpx
from pyproj import Transformer
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from markregister import ejendom, marker, omraader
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


def _selected(db: Session, farm: Bedrift, target: int, geom) -> bool:
    shared = db.scalar(
        text(
            "SELECT coalesce(max(ST_Area(ST_Intersection(mv.geometri, ST_GeomFromEWKT(:g)))), 0) "
            "FROM mark_version mv JOIN mark m ON m.id = mv.mark_id "
            "WHERE m.bedrift_id = :f AND mv.saeson = :y "
            "AND ST_Intersects(mv.geometri, ST_GeomFromEWKT(:g))"
        ),
        {"g": omraader.ewkt(geom), "f": farm.id, "y": target},
    )
    return shared >= ejendom.SAME_FIELD_SHARE * geom.area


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
                    # sub-fields of the same field (3-0, 3-1) are selected together
                    "gruppe": f"{r.cvr}|{r.aar}|{ejendom._main_number(r.marknr)}",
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
    tilfoejet: list[str] = field(default_factory=list)  # "mark 15 (15-0, 15-1)"
    fjernet: list[str] = field(default_factory=list)
    fejl: list[str] = field(default_factory=list)
    advarsler: list[str] = field(default_factory=list)


def _versions_under(db: Session, farm: Bedrift, target: int, geom) -> list[MarkVersion]:
    ids = db.scalars(
        text(
            "SELECT mv.id FROM mark_version mv JOIN mark m ON m.id = mv.mark_id "
            "WHERE m.bedrift_id = :f AND mv.saeson = :y "
            "AND ST_Area(ST_Intersection(mv.geometri, ST_GeomFromEWKT(:g))) >= :min"
        ),
        {
            "g": omraader.ewkt(geom),
            "f": farm.id,
            "y": target,
            "min": ejendom.SAME_FIELD_SHARE * geom.area,
        },
    ).all()
    return [db.get(MarkVersion, i) for i in ids]


def _remove(db: Session, farm: Bedrift, target: int, r: FaellesskemaMark, result: SaveResult):
    for version in _versions_under(db, farm, target, omraader.to_shape(r.geometri)):
        mark = db.get(Mark, version.mark_id)
        worked = db.scalar(
            select(AktivitetOmraade.aktivitet_id)
            .join(Dyrkningsomraade, Dyrkningsomraade.id == AktivitetOmraade.omraade_id)
            .where(Dyrkningsomraade.mark_version_id == version.id)
            .limit(1)
        )
        if worked:
            result.fejl.append(
                f"Mark {mark.marknr} har registreret markarbejde i {target} og fjernes ikke."
            )
            continue
        db.execute(
            delete(MarkVersion).where(MarkVersion.id == version.id)
        )  # areas and crops follow
        db.flush()
        db.expire_all()
        if not db.scalar(select(MarkVersion.id).where(MarkVersion.mark_id == mark.id)):
            db.execute(delete(Mark).where(Mark.id == mark.id))
        result.fjernet.append(f"mark {mark.marknr}")


def save(
    db: Session,
    target: int,
    add_ids: list[int],
    remove_ids: list[int],
    http: httpx.Client | None = None,
) -> SaveResult:
    """Apply the map's selection to the season: add the newly selected, remove the deselected."""
    farm = marker.default_farm(db)
    result = SaveResult()
    for rid in dict.fromkeys(remove_ids):
        r = db.get(FaellesskemaMark, rid)
        if r is not None:
            _remove(db, farm, target, r, result)
    chosen = [r for r in (db.get(FaellesskemaMark, i) for i in dict.fromkeys(add_ids)) if r]
    # Get every sub-field of the chosen fields, also those outside the map: one request per CVR.
    http = http or sgav.client()
    for cvr, aar in {(r.cvr, r.aar) for r in chosen if r.cvr and sgav.CVR_RE.match(r.cvr)}:
        try:
            ejendom._cache_fields(db, sgav.fields_by_cvr(cvr, aar, http))
        except sgav.SgavError:
            pass  # use what is cached
    groups: dict[tuple, list[FaellesskemaMark]] = defaultdict(list)
    wanted = {(r.cvr, r.aar, ejendom._main_number(r.marknr)) for r in chosen}
    for cvr, aar, main in wanted:
        for p in db.scalars(
            select(FaellesskemaMark).where(FaellesskemaMark.cvr == cvr, FaellesskemaMark.aar == aar)
        ):
            if ejendom._main_number(p.marknr) == main:
                groups[(cvr, aar, main)].append(p)
    summary = ejendom.ImportSummary()
    known = set(db.scalars(select(Afgroede.kode)))
    used: set[int] = set()
    for key in sorted(groups, key=lambda k: ejendom._sort_key(k[2])):
        row = ejendom._import_group(db, farm, target, groups[key], used, summary, known)
        label = f"mark {row.marknr} ({', '.join(row.dele)})"
        if row.status == "findes allerede":
            continue
        result.tilfoejet.append(label)
    result.advarsler = summary.advarsler
    db.flush()
    return result
