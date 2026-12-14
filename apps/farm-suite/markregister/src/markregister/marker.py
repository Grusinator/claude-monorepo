"""Fields: import from files, and listing per year.

The geo file adapter gives features in EPSG:25832; this module turns them into Mark, MarkVersion
and Dyrkningsomraade. A new field version always gets exactly one sub-area covering the whole field
(T1.7); splitting into strips comes later.
"""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from shapely import wkt as shapely_wkt
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from markregister import markform, omraader
from markregister.adapters.geofil import GeoFile
from markregister.models import Bedrift, Dyrkningsomraade, Mark, MarkImport, MarkVersion

IMPORT_TTL = timedelta(days=1)
MARKNR_CANDIDATES = ("marknr", "mark_nr", "marknummer", "mark", "field_id", "fieldno", "nr")
NAVN_CANDIDATES = ("marknavn", "navn", "name", "mark_navn")
OVERWRITE, SKIP = "overskriv", "spring_over"


def default_year(today: date | None = None) -> int:
    """From August on, people plan next season."""
    today = today or date.today()
    return today.year + (1 if today.month >= 8 else 0)


def default_farm(db: Session) -> Bedrift:
    farm = db.scalar(select(Bedrift).order_by(Bedrift.id))
    if farm is None:
        farm = Bedrift(navn="Min bedrift")
        db.add(farm)
        db.flush()
    return farm


def guess_field(fields: list[str], candidates: tuple[str, ...]) -> str | None:
    lowered = {f.lower(): f for f in fields}
    for c in candidates:
        if c in lowered:
            return lowered[c]
    return None


def ewkt(geometry) -> str:
    return f"SRID=25832;{geometry.wkt}"


# --- pending imports ---


def start_import(db: Session, bruger_id: int, geofile: GeoFile) -> MarkImport:
    db.execute(delete(MarkImport).where(MarkImport.oprettet < datetime.now(UTC) - IMPORT_TTL))
    imp = MarkImport(
        bruger_id=bruger_id,
        filnavn=geofile.filename[:255],
        koordinatsystem=geofile.crs_name[:200],
        felter=geofile.fields,
        features=[
            {
                "index": f.index,
                "properties": f.properties,
                "wkt": f.geometry.wkt if f.geometry is not None else None,
                "warnings": f.warnings,
                "error": f.error,
            }
            for f in geofile.features
        ],
    )
    db.add(imp)
    db.flush()
    return imp


def get_import(db: Session, import_id: int, bruger_id: int) -> MarkImport | None:
    imp = db.get(MarkImport, import_id)
    if imp is None or imp.bruger_id != bruger_id:
        return None
    if imp.oprettet < datetime.now(UTC) - IMPORT_TTL:
        return None
    return imp


@dataclass
class Row:
    index: int
    marknr: str | None
    navn: str | None
    areal_ha: float | None
    warnings: list[str] = field(default_factory=list)
    error: str | None = None
    exists: bool = False  # a version of this field already exists for the year

    @property
    def importable(self) -> bool:
        return self.error is None


def preview(
    db: Session, imp: MarkImport, saeson: int, marknr_felt: str | None, navn_felt: str | None
) -> list[Row]:
    farm = db.scalar(select(Bedrift).order_by(Bedrift.id))
    existing: set[str] = set()
    if farm is not None:
        existing = set(
            db.scalars(
                select(Mark.marknr)
                .join(MarkVersion)
                .where(Mark.bedrift_id == farm.id, MarkVersion.saeson == saeson)
            )
        )
    rows = []
    for f in imp.features:
        props = f["properties"]
        raw_nr = props.get(marknr_felt) if marknr_felt else None
        marknr = str(raw_nr).strip() if raw_nr not in (None, "") else None
        navn = props.get(navn_felt) if navn_felt else None
        geom = shapely_wkt.loads(f["wkt"]) if f["wkt"] else None
        row = Row(
            index=f["index"],
            marknr=marknr,
            navn=str(navn) if navn not in (None, "") else None,
            areal_ha=round(geom.area / 10_000, 2) if geom is not None else None,
            warnings=list(f["warnings"]),
            error=f["error"],
        )
        if row.error is None and marknr is None:
            row.error = (
                "mangler marknummer" if marknr_felt else "vælg hvilket felt der er marknummeret"
            )
        if marknr and len(marknr) > 20:
            row.error = "marknummeret er længere end 20 tegn"
        row.exists = marknr in existing
        rows.append(row)
    counts: dict[str, int] = {}
    for r in rows:
        if r.marknr:
            counts[r.marknr] = counts.get(r.marknr, 0) + 1
    for r in rows:
        if r.marknr and counts[r.marknr] > 1 and r.error is None:
            r.error = f"marknummer {r.marknr} står {counts[r.marknr]} gange i filen"
    return rows


@dataclass
class Summary:
    created: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)  # human-readable reasons


def confirm(
    db: Session,
    imp: MarkImport,
    saeson: int,
    marknr_felt: str | None,
    navn_felt: str | None,
    on_conflict: str,
) -> Summary:
    if on_conflict not in (OVERWRITE, SKIP):
        raise ValueError(on_conflict)
    farm = default_farm(db)
    wkt_by_index = {f["index"]: f["wkt"] for f in imp.features}
    summary = Summary()
    for row in preview(db, imp, saeson, marknr_felt, navn_felt):
        label = f"Række {row.index}" + (f" (mark {row.marknr})" if row.marknr else "")
        if not row.importable:
            summary.skipped.append(f"{label}: {row.error}")
            continue
        shape = shapely_wkt.loads(wkt_by_index[row.index])
        geometry = ewkt(shape)
        mark = db.scalar(select(Mark).where(Mark.bedrift_id == farm.id, Mark.marknr == row.marknr))
        if mark is None:
            mark = Mark(bedrift_id=farm.id, marknr=row.marknr, navn=row.navn, aktiv=True)
            db.add(mark)
            db.flush()
        elif row.navn and not mark.navn:
            mark.navn = row.navn
        version = db.scalar(
            select(MarkVersion).where(MarkVersion.mark_id == mark.id, MarkVersion.saeson == saeson)
        )
        if version is None:
            omraader.new_version(db, mark.id, saeson, shape, part_name=row.marknr)
            summary.created.append(row.marknr)
            continue
        if on_conflict == SKIP:
            summary.skipped.append(f"{label}: findes allerede i {saeson}, sprunget over")
            continue
        parts = db.scalars(
            select(Dyrkningsomraade).where(Dyrkningsomraade.mark_version_id == version.id)
        ).all()
        if len(parts) > 1:
            summary.skipped.append(
                f"{label}: er delt i {len(parts)} områder i sæson {saeson}; "
                "ret grænsen på kortet i stedet"
            )
            continue
        version.geometri = geometry
        for part in parts:
            part.geometri = geometry
        summary.updated.append(row.marknr)
    db.delete(imp)
    db.flush()
    return summary


# --- listing ---


@dataclass
class StripRow:
    id: int
    navn: str
    areal_ha: float
    afgroede: str | None
    gruppe: str | None


@dataclass
class FieldRow:
    mark_id: int
    marknr: str
    navn: str | None
    areal_ha: float
    striber: list[StripRow]

    @property
    def omraader(self) -> int:
        return len(self.striber)


def fields_for_year(db: Session, saeson: int) -> list[FieldRow]:
    from markregister.models import Afgroede, Afgroedevalg

    rows = db.execute(
        select(
            Mark.id,
            Mark.marknr,
            Mark.navn,
            MarkVersion.areal_ha,
            Dyrkningsomraade.id,
            Dyrkningsomraade.navn,
            Dyrkningsomraade.areal_ha,
            Afgroede.navn,
            Afgroede.gruppe,
        )
        .join(MarkVersion, MarkVersion.mark_id == Mark.id)
        .join(Dyrkningsomraade, Dyrkningsomraade.mark_version_id == MarkVersion.id)
        .outerjoin(Afgroedevalg, Afgroedevalg.omraade_id == Dyrkningsomraade.id)
        .outerjoin(Afgroede, Afgroede.kode == Afgroedevalg.hovedafgroede_kode)
        .where(MarkVersion.saeson == saeson, Mark.aktiv.is_(True))
        .order_by(Dyrkningsomraade.sortering)
    ).all()
    by_field: dict[int, FieldRow] = {}
    for r in rows:
        f = by_field.setdefault(r[0], FieldRow(r[0], r[1], r[2], float(r[3]), []))
        f.striber.append(StripRow(r[4], r[5], float(r[6]), r[7], r[8]))
    return sorted(by_field.values(), key=lambda r: _natural_key(r.marknr))


def _natural_key(marknr: str):
    """Sort 2, 10, 10-1, 10a like a person would."""
    import re

    return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", marknr)]


def years_with_fields(db: Session) -> list[int]:
    return sorted(set(db.scalars(select(MarkVersion.saeson).distinct())), reverse=True)


# --- drawing and editing on the map (T1.4) ---

OVERLAP_WARN_FRACTION = 0.01  # warn when a new field overlaps others by more than 1 % of its area


class FieldError(ValueError):
    pass


@dataclass
class Overlap:
    marknr: str
    areal_ha: float
    procent: float


class OverlapWarning(Exception):
    def __init__(self, overlaps: list[Overlap]):
        super().__init__("overlap")
        self.overlaps = overlaps


def from_wgs84(geojson_geometry: dict):
    """A GeoJSON geometry from the browser (WGS 84) as a valid MultiPolygon in EPSG:25832."""
    from pyproj import Transformer
    from shapely.geometry import shape
    from shapely.ops import transform

    try:
        geom = shape(geojson_geometry)
    except Exception as e:  # malformed GeoJSON
        raise FieldError("Geometrien kan ikke læses.") from e
    to_utm = Transformer.from_crs(4326, 25832, always_xy=True).transform
    try:  # PO 2026-12-13: a field is one connected piece
        return markform.one_piece(transform(to_utm, geom))
    except markform.ShapeError as e:
        raise FieldError(str(e)) from e


def overlaps_with(
    db: Session, saeson: int, geom, exclude_mark_id: int | None = None
) -> list[Overlap]:
    g = func.ST_GeomFromEWKT(ewkt(geom))
    rows = db.execute(
        select(Mark.marknr, func.ST_Area(func.ST_Intersection(MarkVersion.geometri, g)))
        .join(MarkVersion)
        .where(
            MarkVersion.saeson == saeson,
            Mark.aktiv.is_(True),
            func.ST_Intersects(MarkVersion.geometri, g),
            Mark.id != (exclude_mark_id or -1),
        )
    ).all()
    return [
        Overlap(nr, round(a / 10_000, 2), round(100 * a / geom.area, 1)) for nr, a in rows if a > 0
    ]


def create_field(
    db: Session, saeson: int, marknr: str, navn: str | None, geom, confirm_overlap: bool = False
) -> MarkVersion:
    marknr = (marknr or "").strip()
    if not marknr:
        raise FieldError("Skriv et marknummer.")
    if len(marknr) > 20:
        raise FieldError("Marknummeret må højst være 20 tegn.")
    farm = default_farm(db)
    mark = db.scalar(select(Mark).where(Mark.bedrift_id == farm.id, Mark.marknr == marknr))
    if mark is not None and db.scalar(
        select(MarkVersion.id).where(MarkVersion.mark_id == mark.id, MarkVersion.saeson == saeson)
    ):
        raise FieldError(f"Mark {marknr} findes allerede i {saeson}.")
    overlap = overlaps_with(db, saeson, geom)
    if not confirm_overlap and sum(o.areal_ha for o in overlap) * 10_000 > (
        OVERLAP_WARN_FRACTION * geom.area
    ):
        raise OverlapWarning(overlap)
    if mark is None:
        mark = Mark(
            bedrift_id=farm.id, marknr=marknr, navn=(navn or "").strip() or None, aktiv=True
        )
        db.add(mark)
        db.flush()
    return omraader.new_version(db, mark.id, saeson, geom, part_name=marknr)


def change_boundary(db: Session, mark_id: int, saeson: int, geom) -> tuple[float, list[str]]:
    """New outer boundary for a field in a year. Returns the old area and warnings."""
    version = db.scalar(
        select(MarkVersion).where(MarkVersion.mark_id == mark_id, MarkVersion.saeson == saeson)
    )
    if version is None:
        raise FieldError(f"Marken findes ikke i {saeson}.")
    old_ha = float(version.areal_ha)
    geom, notes = fit_boundary(db, saeson, mark_id, geom)
    try:
        change = omraader.set_boundary(db, version, geom)
    except omraader.PartitionError as e:
        raise FieldError(str(e)) from e
    return old_ha, notes + change.warnings


def fit_boundary(db: Session, saeson: int, mark_id: int | None, geom):
    """A markgrænse as it may be stored (PO 2026-12-13): off the other markgrænser of the season
    (that land is cut away, with a note) and in one connected piece (else FieldError)."""
    from shapely import unary_union

    notes = []
    rows = db.execute(
        select(Mark.marknr, MarkVersion.geometri)
        .join(Mark, Mark.id == MarkVersion.mark_id)
        .where(MarkVersion.saeson == saeson, MarkVersion.mark_id != (mark_id or -1))
    ).all()
    taken = []
    for nr, g in rows:
        other = omraader.to_shape(g)
        overlap = geom.intersection(other).area
        if overlap > omraader.TOLERANCE_M2:
            taken.append(other)
            notes.append(f"{overlap / 10_000:.2f} ha i markgrænse {nr} er skåret fra.")
    if taken:
        geom = geom.difference(unary_union(taken))
    try:
        return markform.one_piece(markform.clean(geom)), notes
    except markform.ShapeError as e:
        raise FieldError(
            str(e)
            .replace("Marken består", "Grænsen består")
            .replace("tegn hvert stykke som sin egen mark", "del den, eller ret den til ét stykke")
        ) from e


# --- strips on the map (T1.9) ---


def line_from_wgs84(geojson_geometry: dict):
    from pyproj import Transformer
    from shapely.geometry import LineString, shape
    from shapely.ops import transform

    try:
        geom = shape(geojson_geometry)
    except Exception as e:
        raise FieldError("Linjen kan ikke læses.") from e
    if not isinstance(geom, LineString):
        raise FieldError("Delelinjen skal være en linje.")
    return transform(Transformer.from_crs(4326, 25832, always_xy=True).transform, geom)


def to_wgs84_geojson(geom) -> dict:
    from pyproj import Transformer
    from shapely.geometry import mapping
    from shapely.ops import transform

    return mapping(transform(Transformer.from_crs(25832, 4326, always_xy=True).transform, geom))


def version_of(db: Session, mark_id: int, saeson: int) -> tuple[Mark, MarkVersion]:
    mark = db.get(Mark, mark_id)
    version = db.scalar(
        select(MarkVersion).where(MarkVersion.mark_id == mark_id, MarkVersion.saeson == saeson)
    )
    if mark is None or version is None:
        raise FieldError(f"Marken findes ikke i {saeson}.")
    return mark, version


def parts_geojson(db: Session, saeson: int) -> dict:
    """The year's strips as GeoJSON (WGS 84), with their crop and crop group."""
    import json

    from markregister.models import Afgroede, Afgroedevalg

    rows = db.execute(
        select(
            Dyrkningsomraade.id,
            Dyrkningsomraade.navn,
            Dyrkningsomraade.areal_ha,
            Mark.id,
            Mark.marknr,
            func.ST_AsGeoJSON(func.ST_Transform(Dyrkningsomraade.geometri, 4326), 7),
            func.count().over(partition_by=Dyrkningsomraade.mark_version_id),
            Afgroede.kode,
            Afgroede.navn,
            Afgroede.gruppe,
            Dyrkningsomraade.indberetningsnr,
            Mark.navn,
        )
        .join(MarkVersion, Dyrkningsomraade.mark_version_id == MarkVersion.id)
        .join(Mark, MarkVersion.mark_id == Mark.id)
        .outerjoin(Afgroedevalg, Afgroedevalg.omraade_id == Dyrkningsomraade.id)
        .outerjoin(Afgroede, Afgroede.kode == Afgroedevalg.hovedafgroede_kode)
        .where(MarkVersion.saeson == saeson, Mark.aktiv.is_(True))
    ).all()
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "id": r[0],
                "geometry": json.loads(r[5]),
                "properties": {
                    "navn": r[1],
                    "areal_ha": float(r[2]),
                    "mark_id": r[3],
                    "marknr": r[4],
                    "antal_i_mark": r[6],
                    "afgroede_kode": r[7],
                    "afgroede": r[8],
                    "gruppe": r[9],
                    "indberetningsnr": r[10],
                    "markgraense": r[11],
                },
            }
            for r in rows
        ],
    }


# --- next year from this year (T1.5, T1.11) ---


@dataclass
class YearCopy:
    created: list[str] = field(default_factory=list)
    already_there: list[str] = field(default_factory=list)


def copy_year(db: Session, fra: int, til: int, keep_strips: bool = True) -> YearCopy:
    """Give every active field of year `fra` a version in year `til` with the same boundary.

    Strips are copied too (names, boundaries, order) unless keep_strips is False, then each field
    gets one strip covering it. Crops are not copied: they are planned per year. Running it again
    changes nothing for fields that already have a version in `til`. Old and new year share no
    rows, so editing one never changes the other.
    """
    if til == fra:
        raise FieldError("Vælg en anden sæson end den, der kopieres fra.")
    result = YearCopy()
    sources = db.execute(
        select(Mark, MarkVersion)
        .join(MarkVersion)
        .where(MarkVersion.saeson == fra, Mark.aktiv.is_(True))
    ).all()
    for mark, old in sources:
        if db.scalar(
            select(MarkVersion.id).where(MarkVersion.mark_id == mark.id, MarkVersion.saeson == til)
        ):
            result.already_there.append(mark.marknr)
            continue
        new = MarkVersion(mark_id=mark.id, saeson=til, geometri=old.geometri, markblok=old.markblok)
        db.add(new)
        db.flush()
        old_parts = db.scalars(
            select(Dyrkningsomraade)
            .where(Dyrkningsomraade.mark_version_id == old.id)
            .order_by(Dyrkningsomraade.sortering)
        ).all()
        if keep_strips and old_parts:
            for p in old_parts:
                db.add(
                    Dyrkningsomraade(
                        mark_version_id=new.id,
                        navn=p.navn,
                        indberetningsnr=p.indberetningsnr,
                        geometri=p.geometri,
                        sortering=p.sortering,
                    )
                )
        else:
            db.add(
                Dyrkningsomraade(
                    mark_version_id=new.id, navn=mark.marknr, geometri=old.geometri, sortering=0
                )
            )
        db.flush()
        result.created.append(mark.marknr)
    result.created.sort(key=_natural_key)
    result.already_there.sort(key=_natural_key)
    return result
