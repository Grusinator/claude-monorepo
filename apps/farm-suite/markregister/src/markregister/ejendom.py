"""The farm's property: CVR, fields from the single application (B6), cadastral parcels (B1).

Data from SGAV and Datafordeler is copied into our own tables (faellesskema_mark, jordstykke),
so the app works when the sources are down, and nothing is fetched again unless the user asks.
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field

import httpx
from shapely.geometry import Point
from shapely.ops import unary_union
from shapely.validation import make_valid
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from markregister import marker, omraader, striber
from markregister.adapters import datafordeler, sgav
from markregister.models import (
    Afgroede,
    Bedrift,
    FaellesskemaMark,
    Jordstykke,
    Mark,
    MarkVersion,
)

# A parcel is suggested as part of the property when a field covers this much of it.
PARCEL_MIN_OVERLAP_HA = 0.1
PARCEL_MIN_OVERLAP_SHARE = 0.2
# A reported field is the same field as an existing one when they share half the smaller area.
SAME_FIELD_SHARE = 0.5
TILE_M = 4_500


class PropertyError(ValueError):
    pass


# --- farm and CVR ---


def set_farm(db: Session, navn: str, cvr: str) -> tuple[dict, dict]:
    farm = marker.default_farm(db)
    navn = " ".join((navn or "").split())
    cvr = re.sub(r"\s", "", cvr or "")
    if not navn:
        raise PropertyError("Skriv bedriftens navn.")
    if len(navn) > 200:
        raise PropertyError("Navnet må højst være 200 tegn.")
    if cvr and not sgav.CVR_RE.match(cvr):
        raise PropertyError("Et CVR-nummer er 8 cifre.")
    before = {"navn": farm.navn, "cvr": farm.cvr}
    farm.navn, farm.cvr = navn, cvr or None
    db.flush()
    return before, {"navn": farm.navn, "cvr": farm.cvr}


@dataclass
class CvrCandidate:
    cvr: str
    aar: int
    marker: list[str]
    afgroeder: list[str]


def cvr_at(lon: float, lat: float, http: httpx.Client | None = None) -> list[CvrCandidate]:
    """Who reported the field at this point (WGS84)? Newest year that has data."""
    from pyproj import Transformer

    x, y = Transformer.from_crs(4326, 25832, always_xy=True).transform(lon, lat)
    year = sgav.latest_year()
    for y_try in (year, year - 1):
        try:
            found = sgav.fields_at_point(x, y, y_try, http)
        except sgav.SgavError:
            continue
        point = Point(x, y)
        hits = [f for f in found if f.cvr and f.geometry.buffer(1).contains(point)]
        by_cvr: dict[str, CvrCandidate] = {}
        for f in hits:
            c = by_cvr.setdefault(f.cvr, CvrCandidate(f.cvr, y_try, [], []))
            c.marker.append(f.marknr)
            if f.afgroede:
                c.afgroeder.append(f.afgroede)
        return list(by_cvr.values())
    raise PropertyError("Landbrugsstyrelsens kortserver svarer ikke lige nu. Prøv igen senere.")


# --- fields from the single application (B6) ---


def available_years() -> list[int]:
    return list(range(sgav.latest_year(), sgav.FIRST_YEAR - 1, -1))


def fetch_reported(
    db: Session, cvr: str, years: list[int], http: httpx.Client | None = None
) -> dict[int, int | str]:
    """Copy the farm's reported fields for these years into faellesskema_mark.

    Returns per year the number of fields, or the error.
    """
    result: dict[int, int | str] = {}
    http = http or sgav.client()
    for year in sorted(set(years), reverse=True):
        try:
            found = sgav.fields_by_cvr(cvr, year, http)
        except sgav.SgavError as e:
            result[year] = str(e)
            continue
        db.execute(
            delete(FaellesskemaMark).where(
                FaellesskemaMark.cvr == cvr, FaellesskemaMark.aar == year
            )
        )
        seen = set()
        for f in found:
            if not f.marknr or f.marknr in seen:
                continue
            seen.add(f.marknr)
            db.add(
                FaellesskemaMark(
                    cvr=cvr,
                    aar=year,
                    marknr=f.marknr[:20],
                    journalnr=f.journalnr,
                    afgkode=f.afgkode,
                    afgroede=f.afgroede,
                    imk_areal=f.imk_areal,
                    gb_anmeldt=f.gb_anmeldt,
                    markblok=f.markblok,
                    geometri=omraader.ewkt(f.geometry),
                )
            )
        db.flush()
        result[year] = len(seen)
    return result


@dataclass
class CachedYear:
    aar: int
    antal: int
    areal_ha: float
    hentet: object


def cached_years(db: Session, cvr: str) -> list[CachedYear]:
    rows = db.execute(
        select(
            FaellesskemaMark.aar,
            func.count(),
            func.sum(FaellesskemaMark.areal_ha),
            func.max(FaellesskemaMark.hentet),
        )
        .where(FaellesskemaMark.cvr == cvr)
        .group_by(FaellesskemaMark.aar)
        .order_by(FaellesskemaMark.aar.desc())
    ).all()
    return [CachedYear(a, n, float(ha or 0), h) for a, n, ha, h in rows]


@dataclass
class ImportRow:
    aar: int
    marknr: str  # the field's number in the register
    dele: list[str]  # the reported numbers, e.g. ["3-0", "3-1"]
    areal_ha: float
    afgroeder: list[str]
    status: str  # "ny mark", "samme mark som …", "findes allerede"


@dataclass
class ImportSummary:
    rows: list[ImportRow] = field(default_factory=list)
    marker_oprettet: int = 0
    saesoner_oprettet: int = 0
    sprunget_over: int = 0
    advarsler: list[str] = field(default_factory=list)


def _main_number(marknr: str) -> str:
    return marknr.split("-", 1)[0].strip() or marknr


def _sort_key(s: str):
    return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", s)]


def _best_match(db: Session, farm: Bedrift, geom, used: set[int]) -> tuple[Mark, float] | None:
    rows = db.execute(
        text(
            """
            SELECT mv.mark_id,
                   ST_Area(ST_Intersection(mv.geometri, ST_GeomFromEWKT(:g))) AS shared,
                   ST_Area(mv.geometri) AS area
            FROM mark_version mv JOIN mark m ON m.id = mv.mark_id
            WHERE m.bedrift_id = :farm AND ST_Intersects(mv.geometri, ST_GeomFromEWKT(:g))
            ORDER BY shared DESC
            """
        ),
        {"g": omraader.ewkt(geom), "farm": farm.id},
    ).all()
    for mark_id, shared, area in rows:
        if mark_id in used:
            continue
        if shared >= SAME_FIELD_SHARE * min(area, geom.area):
            return db.get(Mark, mark_id), shared
    return None


def _free_number(db: Session, farm: Bedrift, wanted: str, year: int) -> str:
    for candidate in (wanted, f"{wanted}-{year}"):
        if not db.scalar(
            select(Mark.id).where(Mark.bedrift_id == farm.id, Mark.marknr == candidate)
        ):
            return candidate[:20]
    raise PropertyError(f"Marknummer {wanted} er optaget.")


def import_reported(db: Session, cvr: str, years: list[int]) -> ImportSummary:
    """Turn the copied fields into fields, seasons and cultivation areas.

    Newest year first, so today's numbers and boundaries win. Reported fields with the same main
    number (3-0, 3-1) become one field with an area each. A reported field that covers at least half
    of an existing field is the same field in another season.
    """
    farm = marker.default_farm(db)
    summary = ImportSummary()
    known_codes = set(db.scalars(select(Afgroede.kode)))
    for year in sorted(set(years), reverse=True):
        reported = db.scalars(
            select(FaellesskemaMark).where(
                FaellesskemaMark.cvr == cvr, FaellesskemaMark.aar == year
            )
        ).all()
        groups: dict[str, list[FaellesskemaMark]] = defaultdict(list)
        for r in reported:
            groups[_main_number(r.marknr)].append(r)
        used: set[int] = set()
        for main in sorted(groups, key=_sort_key):
            parts = sorted(groups[main], key=lambda r: _sort_key(r.marknr))
            geoms = [make_valid(omraader.to_shape(p.geometri)) for p in parts]
            boundary = omraader.as_multipolygon(unary_union(geoms))
            row = ImportRow(
                aar=year,
                marknr=main,
                dele=[p.marknr for p in parts],
                areal_ha=round(boundary.area / 10_000, 2),
                afgroeder=[p.afgroede or str(p.afgkode) for p in parts],
                status="",
            )
            summary.rows.append(row)
            match = _best_match(db, farm, boundary, used)
            mark = match[0] if match else None
            if mark is not None:
                used.add(mark.id)
                row.marknr = mark.marknr
                if db.scalar(
                    select(MarkVersion.id).where(
                        MarkVersion.mark_id == mark.id, MarkVersion.saeson == year
                    )
                ):
                    row.status = "findes allerede"
                    summary.sprunget_over += 1
                    continue
                row.status = f"samme mark som {mark.marknr}"
            else:
                mark = Mark(
                    bedrift_id=farm.id, marknr=_free_number(db, farm, main, year), aktiv=True
                )
                db.add(mark)
                db.flush()
                used.add(mark.id)
                row.marknr = mark.marknr
                row.status = "ny mark"
                summary.marker_oprettet += 1
            version = omraader.new_version(db, mark.id, year, boundary, part_name=parts[0].marknr)
            version.markblok = parts[0].markblok
            summary.saesoner_oprettet += 1
            areas = omraader.parts_of(db, version)
            if len(parts) > 1:
                pieces, taken = [], None
                for p, g in zip(parts, geoms, strict=True):
                    piece = g if taken is None else g.difference(taken)
                    taken = g if taken is None else taken.union(g)
                    if piece.area >= 1:
                        pieces.append((p.marknr, piece))
                try:
                    areas = omraader.replace_parts(db, version, pieces)
                except omraader.PartitionError as e:
                    summary.advarsler.append(
                        f"{year} mark {main}: delene kunne ikke blive til områder ({e}); "
                        "marken er lagt ind som ét område."
                    )
            by_name = {a.navn: a for a in areas}
            if len(areas) == 1 and len(parts) > 1:
                # The parts could not become areas: one crop only if they all had the same.
                same = len({p.afgkode for p in parts}) == 1
                targets = [(areas[0], parts[0])] if same else []
            else:
                targets = [(by_name[p.marknr], p) for p in parts if p.marknr in by_name]
            for area, p in targets:
                if p.afgkode is None:
                    continue
                if p.afgkode not in known_codes:
                    summary.advarsler.append(
                        f"{year} mark {p.marknr}: afgrødekode {p.afgkode} ({p.afgroede}) "
                        "findes ikke i kodelisten og er ikke sat."
                    )
                    continue
                striber.set_crop(db, area, striber.CropInput(p.afgkode))
    db.flush()
    return summary


def preview_import(db: Session, cvr: str, years: list[int]) -> ImportSummary:
    """What import_reported would do, without saving anything."""
    nested = db.begin_nested()
    try:
        return import_reported(db, cvr, years)
    finally:
        nested.rollback()


# --- cadastral parcels (B1) ---


def _field_bounds(db: Session, farm: Bedrift) -> tuple[float, float, float, float] | None:
    row = db.execute(
        text(
            """
            SELECT ST_XMin(e), ST_YMin(e), ST_XMax(e), ST_YMax(e) FROM (
              SELECT ST_Extent(mv.geometri) AS e FROM mark_version mv
              JOIN mark m ON m.id = mv.mark_id WHERE m.bedrift_id = :farm
            ) s
            """
        ),
        {"farm": farm.id},
    ).one()
    return None if row[0] is None else tuple(float(v) for v in row)


def _tiles(bounds, margin=30.0):
    minx, miny, maxx, maxy = bounds
    minx, miny, maxx, maxy = minx - margin, miny - margin, maxx + margin, maxy + margin
    x = minx
    while x < maxx:
        y = miny
        while y < maxy:
            yield (x, y, min(x + TILE_M, maxx), min(y + TILE_M, maxy))
            y += TILE_M
        x += TILE_M


def _suggest(db: Session, farm: Bedrift, geom) -> bool:
    shared = db.scalar(
        text(
            """
            SELECT coalesce(max(ST_Area(ST_Intersection(mv.geometri, ST_GeomFromEWKT(:g)))), 0)
            FROM mark_version mv JOIN mark m ON m.id = mv.mark_id
            WHERE m.bedrift_id = :farm AND ST_Intersects(mv.geometri, ST_GeomFromEWKT(:g))
            """
        ),
        {"g": omraader.ewkt(geom), "farm": farm.id},
    )
    return (
        shared >= PARCEL_MIN_OVERLAP_HA * 10_000 and shared >= PARCEL_MIN_OVERLAP_SHARE * geom.area
    )


def _store_parcels(
    db: Session, farm: Bedrift, parcels, select_all: bool = False
) -> tuple[int, int]:
    new = 0
    for p in parcels:
        row = db.scalar(
            select(Jordstykke).where(
                Jordstykke.bedrift_id == farm.id,
                Jordstykke.ejerlavskode == p.ejerlavskode,
                Jordstykke.matrikelnummer == p.matrikelnummer,
            )
        )
        geometry = omraader.ewkt(p.geometry)
        if row is None:
            row = Jordstykke(
                bedrift_id=farm.id,
                ejerlavskode=p.ejerlavskode,
                matrikelnummer=p.matrikelnummer,
                geometri=geometry,
                valgt=select_all or _suggest(db, farm, p.geometry),
            )
            db.add(row)
            new += 1
        else:
            row.geometri = geometry
            row.hentet = func.now()
            if select_all:
                row.valgt = True
        row.bfe_nr, row.kommunekode = p.bfe_nr, p.kommunekode
        db.flush()
    return new, len(parcels)


def fetch_parcels(
    db: Session, api_key: str | None, http: httpx.Client | None = None
) -> tuple[int, int]:
    """Copy the parcels around the farm's fields. Returns (new, fetched)."""
    if not api_key:
        raise PropertyError("Der er ingen API-nøgle til Datafordeleren i .env.")
    farm = marker.default_farm(db)
    bounds = _field_bounds(db, farm)
    if bounds is None:
        raise PropertyError("Hent eller tegn markerne først. Matriklerne hentes omkring dem.")
    found: dict[tuple[int, str], datafordeler.Parcel] = {}
    try:
        for tile in _tiles(bounds):
            for p in datafordeler.parcels_in_bbox(tile, api_key, http):
                found[(p.ejerlavskode, p.matrikelnummer)] = p
    except datafordeler.DatafordelerError as e:
        raise PropertyError(f"Matriklerne kunne ikke hentes: {e}") from e
    return _store_parcels(db, farm, list(found.values()))


def add_parcel(
    db: Session, api_key: str | None, ejerlavskode: str, matrikelnummer: str, http=None
) -> Jordstykke:
    if not api_key:
        raise PropertyError("Der er ingen API-nøgle til Datafordeleren i .env.")
    if not (ejerlavskode or "").strip().isdigit():
        raise PropertyError("Ejerlavskoden er et tal, fx 781052.")
    nr = (matrikelnummer or "").strip().lower()
    try:
        found = datafordeler.parcel_by_number(int(ejerlavskode), nr, api_key, http)
    except ValueError as e:
        raise PropertyError(str(e)) from e
    except datafordeler.DatafordelerError as e:
        raise PropertyError(f"Matriklen kunne ikke hentes: {e}") from e
    if not found:
        raise PropertyError(f"Matrikel {nr} i ejerlav {ejerlavskode} findes ikke.")
    farm = marker.default_farm(db)
    _store_parcels(db, farm, found, select_all=True)
    return db.scalar(
        select(Jordstykke).where(
            Jordstykke.bedrift_id == farm.id,
            Jordstykke.ejerlavskode == int(ejerlavskode),
            Jordstykke.matrikelnummer == nr,
        )
    )


def parcels(db: Session) -> list[Jordstykke]:
    farm = marker.default_farm(db)
    return list(
        db.scalars(
            select(Jordstykke)
            .where(Jordstykke.bedrift_id == farm.id)
            .order_by(Jordstykke.valgt.desc(), Jordstykke.ejerlavskode, Jordstykke.matrikelnummer)
        )
    )


def parcels_touching_fields(db: Session) -> set[int]:
    """Ids of fetched parcels that a field overlaps (more than slivers of 10 m²)."""
    farm = marker.default_farm(db)
    return set(
        db.scalars(
            text(
                """
                SELECT DISTINCT j.id FROM jordstykke j
                JOIN mark_version mv ON ST_Intersects(mv.geometri, j.geometri)
                JOIN mark m ON m.id = mv.mark_id AND m.bedrift_id = :farm
                WHERE j.bedrift_id = :farm
                  AND ST_Area(ST_Intersection(mv.geometri, j.geometri)) > 10
                """
            ),
            {"farm": farm.id},
        )
    )


def set_selection(db: Session, selected_ids: set[int]) -> tuple[list[str], list[str]]:
    """Choose which fetched parcels belong to the property. Returns (added, removed) labels."""
    added, removed = [], []
    for p in parcels(db):
        want = p.id in selected_ids
        if want != p.valgt:
            (added if want else removed).append(f"{p.matrikelnummer} ({p.ejerlavskode})")
            p.valgt = want
    db.flush()
    return added, removed


def parcels_geojson(db: Session) -> dict:
    features = []
    for p in parcels(db):
        features.append(
            {
                "type": "Feature",
                "geometry": marker.to_wgs84_geojson(omraader.to_shape(p.geometri)),
                "properties": {
                    "id": p.id,
                    "matrikelnummer": p.matrikelnummer,
                    "ejerlavskode": p.ejerlavskode,
                    "areal_ha": float(p.areal_ha),
                    "valgt": p.valgt,
                },
            }
        )
    return {"type": "FeatureCollection", "features": features}
