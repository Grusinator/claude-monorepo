"""Soil samples (V4): import the lab's file or type them in, place them on fields, sum up per field.

Danish soil analyses give Rt (reaktionstal, about pH + 0.5), Pt, Kt and Mgt (phosphorus, potassium
and magnesium figures, mg per 100 g soil) and often humus %. Labs export CSV with different
headings, ; or , as separator, decimal comma, and coordinates as UTM 32 (x/y) or latitude/longitude;
all are understood. A sample with a point is placed on the field it lies in; one without a point
needs the field chosen.
"""

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from pyproj import Transformer
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister.models import Jordproeve, Mark, MarkVersion

OLD_AFTER_YEARS = 5  # samples older than this should be taken again
VALUES = ("rt", "pt", "kt", "mgt", "humus_pct")
LABELS = {"rt": "Rt", "pt": "Pt", "kt": "Kt", "mgt": "Mgt", "humus_pct": "Humus %"}
LIMITS = {"rt": (3, 10), "pt": (0, 30), "kt": (0, 50), "mgt": (0, 50), "humus_pct": (0, 100)}
# headings the labs use (lower case, without spaces, dots and underscores)
ALIASES = {
    "proeve_nr": (
        "prøvenr", "prøvenummer", "proevenr", "nr", "prøve", "proeve", "sample", "punkt", "id",
    ),
    "dato": ("dato", "prøvedato", "udtaget", "udtagningsdato", "date"),
    "rt": ("rt", "reaktionstal", "ph"),
    "pt": ("pt", "fosfortal", "fosfor", "p"),
    "kt": ("kt", "kaliumtal", "kalium", "k"),
    "mgt": ("mgt", "magnesiumtal", "magnesium", "mg"),
    "humus_pct": ("humus", "humus%", "humuspct", "organiskstof", "om"),
    "x": ("x", "utmx", "easting", "øst", "oest", "east"),
    "y": ("y", "utmy", "northing", "nord", "north"),
    "lat": ("lat", "latitude", "bredde", "breddegrad"),
    "lon": ("lon", "lng", "long", "longitude", "længde", "laengde", "længdegrad"),
    "mark": ("mark", "marknr", "marknummer", "field"),
}  # fmt: skip


class SoilError(ValueError):
    pass


@dataclass
class Sample:
    proeve_nr: str | None = None
    dato: date | None = None
    x: float | None = None  # EPSG:25832
    y: float | None = None
    marknr: str | None = None
    values: dict = field(default_factory=dict)


def _key(heading: str) -> str:
    return re.sub(r"[\s._\-()]", "", heading.strip().lower())


def _number(text: str | None) -> Decimal | None:
    t = (text or "").strip().replace(" ", "")
    if not t or t in ("-", "–"):
        return None
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    try:
        return Decimal(t)
    except InvalidOperation as e:
        raise SoilError(f"'{text}' er ikke et tal.") from e


def _date(text: str | None) -> date | None:
    t = (text or "").strip()
    if not t:
        return None
    for fmt in ("%d-%m-%Y", "%d.%m.%Y", "%d/%m/%Y", "%Y-%m-%d", "%d-%m-%y", "%d.%m.%y"):
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            continue
    raise SoilError(f"'{text}' er ikke en dato (fx 15-03-2024).")


def _check(name: str, v: Decimal | None) -> Decimal | None:
    if v is None:
        return None
    low, high = LIMITS[name]
    if not low <= v <= high:
        raise SoilError(f"{LABELS[name]} {v} ligger uden for {low}–{high}.")
    return v


def parse_csv(content: bytes) -> list[Sample]:
    """The lab's CSV file as samples. Raises SoilError with the line number on a bad value."""
    for enc in ("utf-8-sig", "cp1252"):
        try:
            text = content.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    first = text.splitlines()[0] if text.strip() else ""
    delim = max((";", ",", "\t"), key=first.count)
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    rows = [r for r in reader if any(c.strip() for c in r)]
    if len(rows) < 2:
        raise SoilError("Filen har ingen prøver.")
    heads = [_key(h) for h in rows[0]]
    col = {}
    for name, aliases in ALIASES.items():
        for i, h in enumerate(heads):
            if h in aliases and i not in col.values():
                col[name] = i
                break
    if not any(v in col for v in VALUES):
        raise SoilError("Filen har ingen kolonner med Rt, Pt, Kt, Mgt eller humus.")
    to_utm = Transformer.from_crs(4326, 25832, always_xy=True)
    out = []
    for n, row in enumerate(rows[1:], start=2):

        def cell(name: str, row=row) -> str | None:
            i = col.get(name)
            return row[i] if i is not None and i < len(row) else None

        try:
            s = Sample(
                proeve_nr=(cell("proeve_nr") or "").strip() or None,
                dato=_date(cell("dato")),
                marknr=(cell("mark") or "").strip() or None,
                values={v: _check(v, _number(cell(v))) for v in VALUES if v in col},
            )
            x, y = _number(cell("x")), _number(cell("y"))
            lat, lon = _number(cell("lat")), _number(cell("lon"))
            if x is not None and y is not None:
                if abs(x) <= 180 and abs(y) <= 90:  # degrees in x/y columns
                    lon, lat, x, y = x, y, None, None
                else:
                    s.x, s.y = float(x), float(y)
            if lat is not None and lon is not None:
                s.x, s.y = to_utm.transform(float(lon), float(lat))
        except SoilError as e:
            raise SoilError(f"Linje {n}: {e}") from e
        if all(v is None for v in s.values.values()):
            continue
        out.append(s)
    if not out:
        raise SoilError("Filen har ingen prøver med værdier.")
    return out


def _field_at(db: Session, x: float, y: float, year: int | None) -> int | None:
    """The field the point lies in: in the sample's year if it existed then, else the latest."""
    point = func.ST_SetSRID(func.ST_MakePoint(x, y), 25832)
    q = (
        select(MarkVersion.mark_id)
        .where(func.ST_Contains(MarkVersion.geometri, point))
        .order_by((MarkVersion.saeson == (year or 0)).desc(), MarkVersion.saeson.desc())
        .limit(1)
    )
    return db.scalar(q)


def _field_by_number(db: Session, marknr: str | None) -> int | None:
    if not marknr:
        return None
    return db.scalar(select(Mark.id).where(Mark.marknr == marknr))


def import_samples(
    db: Session, samples: list[Sample], filnavn: str | None, bruger_id: int | None
) -> tuple[int, int]:
    """Store the samples; returns (stored, without a field). Samples without a field are kept and
    shown, so they can be placed by hand."""
    stored = without = 0
    for s in samples:
        mark_id = (
            _field_at(db, s.x, s.y, s.dato.year if s.dato else None)
            if s.x is not None
            else _field_by_number(db, s.marknr)
        )
        db.add(
            Jordproeve(
                mark_id=mark_id,
                proeve_nr=s.proeve_nr,
                dato=s.dato,
                punkt=f"SRID=25832;POINT({s.x:.2f} {s.y:.2f})" if s.x is not None else None,
                kilde="fil" if filnavn else "manuel",
                filnavn=(filnavn or "")[:200] or None,
                registreret_af=bruger_id,
                **{k: v for k, v in s.values.items() if v is not None},
            )
        )
        stored += 1
        without += mark_id is None
    db.flush()
    return stored, without


def add_manual(
    db: Session,
    mark_id: int,
    dato: date | None,
    values: dict,
    note: str | None,
    bruger_id: int | None,
) -> Jordproeve:
    if db.get(Mark, mark_id) is None:
        raise SoilError("Vælg en mark.")
    checked = {k: _check(k, _number(str(values.get(k) or ""))) for k in VALUES}
    if all(v is None for v in checked.values()):
        raise SoilError("Skriv mindst én værdi (Rt, Pt, Kt, Mgt eller humus).")
    row = Jordproeve(
        mark_id=mark_id, dato=dato, kilde="manuel", note=note, registreret_af=bruger_id,
        **{k: v for k, v in checked.items() if v is not None},
    )  # fmt: skip
    db.add(row)
    db.flush()
    return row


def delete(db: Session, sample_id: int) -> Jordproeve:
    row = db.get(Jordproeve, sample_id)
    if row is None:
        raise SoilError("Prøven findes ikke.")
    db.delete(row)
    db.flush()
    return row


@dataclass
class FieldSoil:
    mark_id: int
    marknr: str
    navn: str | None
    areal_ha: float
    antal: int
    seneste: date | None
    middel: dict  # value name -> mean (Decimal) over the latest sampling
    alder_aar: int | None
    gammel: bool  # older than OLD_AFTER_YEARS (or no date)


def per_field(db: Session, saeson: int, today: date | None = None) -> list[FieldSoil]:
    """Each field of the season with its latest sampling (samples of the latest date) averaged."""
    today = today or date.today()
    fields = db.execute(
        select(Mark.id, Mark.marknr, Mark.navn, MarkVersion.areal_ha)
        .join(MarkVersion, MarkVersion.mark_id == Mark.id)
        .where(MarkVersion.saeson == saeson)
        .order_by(Mark.marknr)
    ).all()
    out = []
    for mark_id, marknr, navn, areal in fields:
        samples = list(
            db.scalars(
                select(Jordproeve)
                .where(Jordproeve.mark_id == mark_id)
                .order_by(Jordproeve.dato.desc().nulls_last())
            )
        )
        latest = samples[0].dato if samples else None
        recent = [s for s in samples if s.dato == latest] if samples else []
        mean = {}
        for v in VALUES:
            vals = [Decimal(str(getattr(s, v))) for s in recent if getattr(s, v) is not None]
            if vals:
                mean[v] = (sum(vals) / len(vals)).quantize(Decimal("0.1"))
        age = (today - latest).days // 365 if latest else None
        out.append(
            FieldSoil(
                mark_id=mark_id,
                marknr=marknr,
                navn=navn,
                areal_ha=float(areal or 0),
                antal=len(samples),
                seneste=latest,
                middel=mean,
                alder_aar=age,
                gammel=bool(samples) and (age is None or age > OLD_AFTER_YEARS),
            )
        )
    return out


def unplaced(db: Session) -> list[Jordproeve]:
    return list(
        db.scalars(select(Jordproeve).where(Jordproeve.mark_id.is_(None)).order_by(Jordproeve.id))
    )


def points_geojson(db: Session) -> dict:
    """The samples with a point, for the map (WGS 84)."""
    to_wgs = Transformer.from_crs(25832, 4326, always_xy=True)
    feats = []
    rows = db.execute(
        select(Jordproeve, func.ST_X(Jordproeve.punkt), func.ST_Y(Jordproeve.punkt)).where(
            Jordproeve.punkt.is_not(None)
        )
    ).all()
    for s, x, y in rows:
        lon, lat = to_wgs.transform(x, y)
        props = {v: float(getattr(s, v)) for v in VALUES if getattr(s, v) is not None}
        props.update({"nr": s.proeve_nr, "dato": s.dato.isoformat() if s.dato else None})
        feats.append(
            {
                "type": "Feature",
                "id": s.id,
                "geometry": {"type": "Point", "coordinates": [lon, lat]},
                "properties": props,
            }
        )
    return {"type": "FeatureCollection", "features": feats}
