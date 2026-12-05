"""Notes from a field walk (D7) and finding the area at a position (D8).

A note has a text, a date and maybe a point (from the phone) and a photo. The point links the note
to the season's area it lies in, and that area's field; a point outside every field is kept without
an area. Photos up to 10 MB are accepted and stored as JPEG at most 2000 px on the long side, turned
upright and without EXIF (so no GPS position or camera data is kept).
"""

import io
from dataclasses import dataclass
from datetime import date

from geoalchemy2.shape import from_shape, to_shape
from pyproj import Transformer
from shapely.geometry import Point
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister.models import SRID, Dyrkningsomraade, Mark, MarkVersion, Notat

MAX_PHOTO_BYTES = 10 * 1024 * 1024
MAX_PX = 2000
MAX_TEXT = 4000


class NoteError(ValueError):
    pass


_TO_UTM = Transformer.from_crs(4326, SRID, always_xy=True)
_TO_WGS = Transformer.from_crs(SRID, 4326, always_xy=True)


def point_from_wgs84(lat: float, lon: float) -> Point:
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise NoteError("Positionen er ugyldig.")
    return Point(*_TO_UTM.transform(lon, lat))


@dataclass
class Here:
    omraade_id: int
    mark_id: int
    marknr: str
    navn: str | None  # the area's name; None when the field is not split


def area_at(db: Session, saeson: int, point: Point) -> Here | None:
    """The season's area that holds the point (EPSG:25832), or None."""
    row = db.execute(
        select(Dyrkningsomraade.id, MarkVersion.mark_id, Mark.marknr, Dyrkningsomraade.navn)
        .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
        .join(Mark, Mark.id == MarkVersion.mark_id)
        .where(
            MarkVersion.saeson == saeson,
            func.ST_Covers(Dyrkningsomraade.geometri, from_shape(point, srid=SRID)),
        )
        .limit(1)
    ).first()
    return Here(*row) if row else None


def shrink_photo(data: bytes) -> bytes:
    """JPEG, upright, at most MAX_PX on the long side, no EXIF. Refuses files over 10 MB."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    if len(data) > MAX_PHOTO_BYTES:
        raise NoteError("Fotoet er større end 10 MB.")
    try:
        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img)
    except (UnidentifiedImageError, OSError) as e:
        raise NoteError("Filen er ikke et billede.") from e
    img.thumbnail((MAX_PX, MAX_PX))
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85, optimize=True)  # no exif= argument: nothing is copied
    return out.getvalue()


def add(
    db: Session,
    saeson: int,
    tekst: str,
    dato: date | None = None,
    lat: float | None = None,
    lon: float | None = None,
    foto: bytes | None = None,
    user_id: int | None = None,
) -> Notat:
    tekst = (tekst or "").strip()
    if not tekst and not foto:
        raise NoteError("Skriv noget eller tag et foto.")
    if len(tekst) > MAX_TEXT:
        raise NoteError(f"Notatet er længere end {MAX_TEXT} tegn.")
    note = Notat(saeson=saeson, dato=dato or date.today(), tekst=tekst, oprettet_af=user_id)
    if lat is not None and lon is not None:
        p = point_from_wgs84(lat, lon)
        note.punkt = from_shape(p, srid=SRID)
        here = area_at(db, saeson, p)
        if here:
            note.omraade_id, note.mark_id = here.omraade_id, here.mark_id
    if foto:
        note.foto = shrink_photo(foto)
    db.add(note)
    db.flush()
    return note


@dataclass
class NoteRow:
    id: int
    dato: date
    tekst: str
    sted: str  # "3b", "Mark 3" or "uden for markerne" / "uden position"
    mark_id: int | None
    har_foto: bool
    lat: float | None
    lon: float | None


def notes(db: Session, saeson: int, mark_id: int | None = None) -> list[NoteRow]:
    q = (
        select(
            Notat.id,
            Notat.dato,
            Notat.tekst,
            Notat.punkt,
            Notat.mark_id,
            Notat.foto.is_not(None),
            Mark.marknr,
            Dyrkningsomraade.navn,
        )
        .outerjoin(Mark, Mark.id == Notat.mark_id)
        .outerjoin(Dyrkningsomraade, Dyrkningsomraade.id == Notat.omraade_id)
        .where(Notat.saeson == saeson)
        .order_by(Notat.dato.desc(), Notat.id.desc())
    )
    if mark_id is not None:
        q = q.where(Notat.mark_id == mark_id)
    out = []
    for nid, d, tekst, punkt, mid, foto, marknr, navn in db.execute(q):
        lat = lon = None
        if punkt is not None:
            p = to_shape(punkt)
            lon, lat = _TO_WGS.transform(p.x, p.y)
        if marknr:
            sted = navn or f"Mark {marknr}"
        else:
            sted = "uden for markerne" if punkt is not None else "uden position"
        out.append(NoteRow(nid, d, tekst, sted, mid, bool(foto), lat, lon))
    return out


def geojson(db: Session, saeson: int) -> dict:
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "id": n.id,
                "geometry": {"type": "Point", "coordinates": [n.lon, n.lat]},
                "properties": {
                    "dato": n.dato.isoformat(),
                    "tekst": n.tekst,
                    "sted": n.sted,
                    "mark_id": n.mark_id,
                    "foto": f"/notater/{n.id}/foto" if n.har_foto else None,
                },
            }
            for n in notes(db, saeson)
            if n.lat is not None
        ],
    }


def delete(db: Session, note_id: int) -> None:
    note = db.get(Notat, note_id)
    if note is None:
        raise NoteError("Notatet findes ikke.")
    db.delete(note)
