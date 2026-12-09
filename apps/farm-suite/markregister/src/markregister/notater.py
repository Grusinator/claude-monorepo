"""Notes from a field walk (D7) and finding the area at a position (D8).

A note has a text, a date and maybe a topic, a point (from the phone) and up to five photos. The
point links the note to the season's area it lies in, and that area's field; a point outside every
field is kept without an area. Photos up to 10 MB are accepted and stored as JPEG
at most 2000 px on the long side, turned upright and without EXIF
(so no GPS position or camera data is kept).

Notes from the camera (D9) wait on the phone until there is a connection (static/notekoe.js) and
come through `receive`, which may get the same note more than once.
"""

import io
from dataclasses import dataclass, field
from datetime import date
from uuid import UUID

from geoalchemy2.shape import from_shape, to_shape
from pyproj import Transformer
from shapely.geometry import Point
from sqlalchemy import delete as delete_
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister.models import (
    SRID,
    Dyrkningsomraade,
    Mark,
    MarkVersion,
    Notat,
    NotatArtsbud,
    NotatFoto,
)

MAX_PHOTO_BYTES = 10 * 1024 * 1024
MAX_PX = 2000
MAX_TEXT = 4000
MAX_PHOTOS = 5
TOPICS = {
    "ukrudt": "Ukrudt",
    "sygdom": "Sygdom",
    "skadedyr": "Skadedyr",
    "vand": "Vand",
    "andet": "Andet",
}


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


def _text(tekst: str | None) -> str:
    tekst = (tekst or "").strip()
    if len(tekst) > MAX_TEXT:
        raise NoteError(f"Notatet er længere end {MAX_TEXT} tegn.")
    return tekst


def _topic(emne: str | None) -> str | None:
    if emne and emne not in TOPICS:
        raise NoteError("Ukendt mærke.")
    return emne or None


def add(
    db: Session,
    saeson: int,
    tekst: str,
    dato: date | None = None,
    lat: float | None = None,
    lon: float | None = None,
    foto: bytes | None = None,
    user_id: int | None = None,
    emne: str | None = None,
) -> Notat:
    tekst = _text(tekst)
    if not tekst and not foto:
        raise NoteError("Skriv noget eller tag et foto.")
    note = Notat(
        saeson=saeson,
        dato=dato or date.today(),
        tekst=tekst,
        emne=_topic(emne),
        oprettet_af=user_id,
    )
    if lat is not None and lon is not None:
        p = point_from_wgs84(lat, lon)
        note.punkt = from_shape(p, srid=SRID)
        here = area_at(db, saeson, p)
        if here:
            note.omraade_id, note.mark_id = here.omraade_id, here.mark_id
    if foto:
        note.fotos.append(NotatFoto(billede=shrink_photo(foto)))
    db.add(note)
    db.flush()
    return note


def receive(
    db: Session,
    uid: UUID,
    fotos: list[tuple[UUID, bytes]],
    saeson: int,
    dato: date,
    lat: float | None = None,
    lon: float | None = None,
    tekst: str = "",
    emne: str | None = None,
    user_id: int | None = None,
) -> tuple[Notat, bool]:
    """A note from the phone's queue; returns it and whether it is new. A note that is already
    here gets what it lacks (text, topic, photos); nothing in it is replaced."""
    if not fotos:
        raise NoteError("Notatet har intet billede.")
    tekst, emne = _text(tekst), _topic(emne)
    note = db.scalar(select(Notat).where(Notat.klient_uuid == uid))
    new = note is None
    if note is None:
        note = Notat(saeson=saeson, dato=dato, tekst="", klient_uuid=uid, oprettet_af=user_id)
        if lat is not None and lon is not None:
            p = point_from_wgs84(lat, lon)
            note.punkt = from_shape(p, srid=SRID)
            here = area_at(db, saeson, p)
            if here:
                note.omraade_id, note.mark_id = here.omraade_id, here.mark_id
    note.tekst = note.tekst or tekst
    note.emne = note.emne or emne
    have = {f.klient_uuid for f in note.fotos}
    missing = [(u, data) for u, data in fotos if u not in have]
    if len(have) + len(missing) > MAX_PHOTOS:
        raise NoteError(f"Et notat kan have højst {MAX_PHOTOS} billeder.")
    note.fotos.extend(NotatFoto(klient_uuid=u, billede=shrink_photo(d)) for u, d in missing)
    db.add(note)
    db.flush()
    return note, new


def change(db: Session, note_id: int, tekst: str, emne: str | None) -> tuple[dict, dict]:
    """New text and topic; returns both as they were and as they are, for the audit log."""
    note = db.get(Notat, note_id)
    if note is None:
        raise NoteError("Notatet findes ikke.")
    before = {"tekst": note.tekst, "emne": note.emne}
    tekst = _text(tekst)
    if not tekst and not note.fotos:
        raise NoteError("Skriv noget. Notatet har intet billede.")
    note.tekst, note.emne = tekst, _topic(emne)
    return before, {"tekst": note.tekst, "emne": note.emne}


@dataclass
class NoteRow:
    id: int
    dato: date
    tekst: str
    sted: str  # "3b", "Mark 3" or "uden for markerne" / "uden position"
    mark_id: int | None
    emne: str | None
    fotos: list[int]  # ids
    lat: float | None
    lon: float | None
    artsbud: list = field(default_factory=list)  # Pl@ntNet's guesses (D10)

    @property
    def har_foto(self) -> bool:
        return bool(self.fotos)


def notes(db: Session, saeson: int, mark_id: int | None = None) -> list[NoteRow]:
    photos: dict[int, list[int]] = {}
    for nid, fid in db.execute(
        select(NotatFoto.notat_id, NotatFoto.id)
        .join(Notat, Notat.id == NotatFoto.notat_id)
        .where(Notat.saeson == saeson)
        .order_by(NotatFoto.id)
    ):
        photos.setdefault(nid, []).append(fid)
    q = (
        select(
            Notat.id,
            Notat.dato,
            Notat.tekst,
            Notat.punkt,
            Notat.mark_id,
            Notat.emne,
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
    guesses: dict[int, list[NotatArtsbud]] = {}
    for g in db.scalars(
        select(NotatArtsbud)
        .join(Notat, Notat.id == NotatArtsbud.notat_id)
        .where(Notat.saeson == saeson)
        .order_by(NotatArtsbud.nr)
    ):
        guesses.setdefault(g.notat_id, []).append(g)
    out = []
    for nid, d, tekst, punkt, mid, emne, marknr, navn in db.execute(q):
        lat = lon = None
        if punkt is not None:
            p = to_shape(punkt)
            lon, lat = _TO_WGS.transform(p.x, p.y)
        if marknr:
            sted = navn or f"Mark {marknr}"
        else:
            sted = "uden for markerne" if punkt is not None else "uden position"
        row = NoteRow(nid, d, tekst, sted, mid, emne, photos.get(nid, []), lat, lon)
        row.artsbud = guesses.get(nid, [])
        out.append(row)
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


def ask_plant(db: Session, note_id: int, api_key: str, http=None) -> int | None:
    """Ask Pl@ntNet about the note's photos (D10) and keep its best guesses in place of any older
    ones. Returns how many identifications are left today. On an error nothing changes."""
    from markregister.adapters import plantnet

    note = db.get(Notat, note_id)
    if note is None:
        raise NoteError("Notatet findes ikke.")
    if not note.fotos:
        raise NoteError("Notatet har ingen fotos at spørge om.")
    guesses, left = plantnet.identify([f.billede for f in note.fotos], api_key, http)
    db.execute(delete_(NotatArtsbud).where(NotatArtsbud.notat_id == note_id))
    for nr, g in enumerate(guesses, 1):
        db.add(
            NotatArtsbud(notat_id=note_id, nr=nr, latin=g.latin, dansk=g.dansk, procent=g.procent)
        )
    db.flush()
    db.expire(note, ["artsbud"])
    return left
