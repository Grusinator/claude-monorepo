"""Hydrants for irrigation (PO 2026-12-13): a name, a note and a point the farmer sets on the map
or where they stand. Shown on the Hydranter page and as a layer on the map under Kort og liste."""

from geoalchemy2.shape import from_shape, to_shape
from pyproj import Transformer
from shapely.geometry import Point
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister.models import SRID, Hydrant

TO_UTM = Transformer.from_crs(4326, SRID, always_xy=True)
TO_WGS = Transformer.from_crs(SRID, 4326, always_xy=True)
# Denmark with a margin: a point outside is a slip of the finger or a GPS without a fix.
BOUNDS = (7.5, 54.4, 15.5, 58.0)


class HydrantError(ValueError):
    pass


def _point(lon, lat):
    try:
        lon, lat = float(lon), float(lat)
    except (TypeError, ValueError) as e:
        raise HydrantError("Sæt hydranten på kortet.") from e
    if not (BOUNDS[0] <= lon <= BOUNDS[2] and BOUNDS[1] <= lat <= BOUNDS[3]):
        raise HydrantError("Hydranten skal ligge i Danmark.")
    return from_shape(Point(*TO_UTM.transform(lon, lat)), srid=SRID)


def _texts(navn, note) -> tuple[str, str | None]:
    navn = (navn or "").strip()
    if not navn:
        raise HydrantError("Giv hydranten et navn.")
    if len(navn) > 60:
        raise HydrantError("Navnet må højst være 60 tegn.")
    note = (note or "").strip() or None
    if note and len(note) > 500:
        raise HydrantError("Noten må højst være 500 tegn.")
    return navn, note


def all_(db: Session) -> list[Hydrant]:
    return list(db.scalars(select(Hydrant).order_by(Hydrant.navn, Hydrant.id)))


def _get(db: Session, hydrant_id: int) -> Hydrant:
    h = db.get(Hydrant, hydrant_id)
    if h is None:
        raise HydrantError("Hydranten findes ikke.")
    return h


def create(db: Session, navn, note, lon, lat) -> Hydrant:
    navn, note = _texts(navn, note)
    h = Hydrant(navn=navn, note=note, punkt=_point(lon, lat))
    db.add(h)
    db.flush()
    return h


def update(db: Session, hydrant_id: int, navn, note, lon=None, lat=None) -> Hydrant:
    """Name and note; the point too when lon and lat are given (moved on the map)."""
    h = _get(db, hydrant_id)
    h.navn, h.note = _texts(navn, note)
    if lon is not None or lat is not None:
        h.punkt = _point(lon, lat)
    db.flush()
    return h


def delete(db: Session, hydrant_id: int) -> str:
    h = _get(db, hydrant_id)
    navn = h.navn
    db.delete(h)
    db.flush()
    return navn


def lon_lat(h: Hydrant) -> tuple[float, float]:
    p = to_shape(h.punkt)
    return TO_WGS.transform(p.x, p.y)


def geojson(db: Session) -> dict:
    """The hydrants for the map (WGS 84)."""
    feats = []
    for h in all_(db):
        lon, lat = lon_lat(h)
        feats.append({
            "type": "Feature",
            "id": h.id,
            "geometry": {"type": "Point", "coordinates": [round(lon, 7), round(lat, 7)]},
            "properties": {"id": h.id, "navn": h.navn, "note": h.note},
        })  # fmt: skip
    return {"type": "FeatureCollection", "features": feats}
