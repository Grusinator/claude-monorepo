"""GPS tracks (spor): points in, the line, and the surface a pass covered.

A track is recorded on the phone in the cab (or imported later from a file or AgOpenGPS). The
phone sends its points in batches, numbered, so a batch sent twice (bad network) is stored once.
The covered surface is the line buffered by half the working width, with flat ends, without
points of poor accuracy and without the jumps across gaps in the recording. It is clipped to the
pass's areas and becomes the pass's surface (flade_kilde "spor").
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from functools import lru_cache

from pyproj import Transformer
from shapely.geometry import LineString, MultiLineString, Point
from shapely.ops import unary_union
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from markregister import omraader
from markregister.models import AktivitetSpor, Spor, SporPunkt

MAX_ACCURACY_M = 15  # points less accurate than this are left out of the surface
MAX_GAP_S = 60  # a longer pause in the recording breaks the line
MAX_JUMP_M = 60  # so does a jump (a bad fix or a drive with the GPS off)
MIN_MOVE_M = 0.3  # standing still: the point adds nothing
WORK_SPEED_KMT = (1.0, 25.0)  # moving at a working speed (for working time)
MAX_BATCH = 2000


class TrackError(ValueError):
    pass


@lru_cache
def _to_utm() -> Transformer:
    return Transformer.from_crs(4326, 25832, always_xy=True)


@dataclass
class Fix:
    nr: int
    tid: datetime
    x: float
    y: float
    hastighed_kmt: float | None = None
    noejagtighed_m: float | None = None


def _num(v, low: float, high: float) -> float | None:
    if v is None or v == "":
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if low <= f <= high else None


def add_points(
    db: Session,
    klient_uuid: str,
    punkter: list[dict],
    *,
    aktivitet_id: int | None = None,
    enhed: str | None = None,
    bruger_id: int | None = None,
) -> Spor:
    """Store a batch of points from the phone ({nr, t, lat, lon, v (km/h), dir, acc (m)}).
    The track is made on the first batch; points already stored are skipped."""
    klient_uuid = (klient_uuid or "").strip()
    if not 8 <= len(klient_uuid) <= 64:
        raise TrackError("Sporet mangler et id.")
    if len(punkter) > MAX_BATCH:
        raise TrackError(f"Højst {MAX_BATCH} punkter ad gangen.")
    track = db.scalar(select(Spor).where(Spor.klient_uuid == klient_uuid))
    if track is None:
        track = Spor(
            klient_uuid=klient_uuid,
            kilde="app",
            enhed=(enhed or "")[:100] or None,
            aktivitet_id=aktivitet_id,
            registreret_af=bruger_id,
        )
        db.add(track)
        db.flush()
    if track.afsluttet is not None:
        raise TrackError("Sporet er afsluttet.")
    rows = []
    for p in punkter:
        try:
            nr = int(p["nr"])
            tid = datetime.fromisoformat(str(p["t"]).replace("Z", "+00:00"))
            lat, lon = float(p["lat"]), float(p["lon"])
        except (KeyError, TypeError, ValueError) as e:
            raise TrackError("Et GPS-punkt kunne ikke læses.") from e
        if tid.tzinfo is None:
            raise TrackError("Et GPS-punkt mangler tidszone.")
        if not (-90 <= lat <= 90 and -180 <= lon <= 180) or nr < 0:
            raise TrackError("Et GPS-punkt ligger uden for kortet.")
        x, y = _to_utm().transform(lon, lat)
        rows.append(
            {
                "spor_id": track.id,
                "nr": nr,
                "tid": tid,
                "punkt": f"SRID=25832;POINT({x:.3f} {y:.3f})",
                "hastighed_kmt": _num(p.get("v"), 0, 400),
                "retning": _num(p.get("dir"), 0, 360),
                "noejagtighed_m": _num(p.get("acc"), 0, 100000),
            }
        )
    if rows:
        db.execute(insert(SporPunkt).values(rows).on_conflict_do_nothing())
        first, last = db.execute(
            select(func.min(SporPunkt.tid), func.max(SporPunkt.tid)).where(
                SporPunkt.spor_id == track.id
            )
        ).one()
        track.start, track.slut = first, last
    db.flush()
    return track


def fixes(db: Session, spor_id: int) -> list[Fix]:
    rows = db.execute(
        select(
            SporPunkt.nr,
            SporPunkt.tid,
            func.ST_X(SporPunkt.punkt),
            func.ST_Y(SporPunkt.punkt),
            SporPunkt.hastighed_kmt,
            SporPunkt.noejagtighed_m,
        )
        .where(SporPunkt.spor_id == spor_id)
        .order_by(SporPunkt.nr)
    ).all()
    return [
        Fix(
            nr,
            t,
            x,
            y,
            float(v) if v is not None else None,
            float(a) if a is not None else None,
        )
        for nr, t, x, y, v, a in rows
    ]


@dataclass
class Runs:
    lines: list[LineString]
    used: int  # points used
    km: float
    koerselstid_s: int  # first to last point
    arbejdstid_s: int  # time moving at a working speed, within the runs


def runs(points: list[Fix], max_accuracy: float = MAX_ACCURACY_M) -> Runs:
    """The track as continuous runs: poor points left out, broken at pauses and jumps."""
    good = [p for p in points if p.noejagtighed_m is None or p.noejagtighed_m <= max_accuracy]
    lines, current, work_s, used = [], [], 0.0, 0
    for p in good:
        if current:
            last = current[-1]
            dt = (p.tid - last.tid).total_seconds()
            dist = Point(last.x, last.y).distance(Point(p.x, p.y))
            if dt > MAX_GAP_S or dt < 0 or dist > MAX_JUMP_M:
                if len(current) > 1:
                    lines.append(LineString([(q.x, q.y) for q in current]))
                current = [p]
                used += 1
                continue
            if dist < MIN_MOVE_M:
                continue
            speed = p.hastighed_kmt if p.hastighed_kmt is not None else dist / dt * 3.6 if dt else 0
            if WORK_SPEED_KMT[0] <= speed <= WORK_SPEED_KMT[1]:
                work_s += dt
        current.append(p)
        used += 1
    if len(current) > 1:
        lines.append(LineString([(q.x, q.y) for q in current]))
    total = (points[-1].tid - points[0].tid).total_seconds() if len(points) > 1 else 0
    return Runs(
        lines=lines,
        used=used,
        km=sum(line.length for line in lines) / 1000,
        koerselstid_s=int(total),
        arbejdstid_s=int(work_s),
    )


def finish(db: Session, track: Spor) -> Runs:
    """No more points: the line is stored (for the map)."""
    r = runs(fixes(db, track.id), max_accuracy=float("inf"))
    if r.lines:
        track.linje = f"SRID=25832;{MultiLineString(r.lines).wkt}"
    if track.afsluttet is None:
        track.afsluttet = datetime.now().astimezone()
    db.flush()
    return r


def coverage(points: list[Fix], width_m: float):
    """(surface, runs): the runs buffered by half the width, flat at the ends."""
    if not 0.1 <= width_m <= 60:
        raise TrackError("Arbejdsbredden skal være mellem 0,1 og 60 m.")
    r = runs(points)
    if not r.lines:
        raise TrackError("Sporet har for få brugbare punkter (for unøjagtige eller for få).")
    shapes = [line.buffer(width_m / 2, cap_style="flat", join_style="round") for line in r.lines]
    return unary_union(shapes), r


def get(db: Session, klient_uuid: str) -> Spor:
    track = db.scalar(select(Spor).where(Spor.klient_uuid == klient_uuid))
    if track is None:
        raise TrackError("Sporet findes ikke.")
    return track


def discard(db: Session, track: Spor) -> None:
    """A recording that should not be used. A track behind done work is kept."""
    if db.scalar(select(AktivitetSpor.aktivitet_id).where(AktivitetSpor.spor_id == track.id)):
        raise TrackError("Sporet er brugt på en kørsel og kan ikke kasseres.")
    db.delete(track)
    db.flush()


def link(db: Session, aktivitet_id: int, track: Spor, width_m: float, r: Runs) -> AktivitetSpor:
    row = AktivitetSpor(
        aktivitet_id=aktivitet_id,
        spor_id=track.id,
        arbejdsbredde_m=Decimal(str(round(width_m, 2))),
        km=Decimal(str(round(r.km, 2))),
        koerselstid_s=r.koerselstid_s,
        arbejdstid_s=r.arbejdstid_s,
        punkter_brugt=r.used,
    )
    db.add(row)
    db.flush()
    return row


def line_of(db: Session, aktivitet_id: int):
    """The track line behind a pass (EPSG:25832), or None."""
    value = db.scalar(
        select(Spor.linje)
        .join(AktivitetSpor, AktivitetSpor.spor_id == Spor.id)
        .where(AktivitetSpor.aktivitet_id == aktivitet_id)
    )
    return omraader.to_shape(value) if value is not None else None
