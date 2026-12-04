"""Out in the field (Drift): planned work carried out with a GPS track from the phone.

The covered surface is worked out from the track and the working width (the machine's, or one
given), clipped to the pass's areas, and becomes the surface of the done pass.
"""

from dataclasses import dataclass
from datetime import date

from shapely.ops import unary_union
from sqlalchemy.orm import Session

from markregister import aktiviteter, omraader, spor
from markregister.models import Aktivitet, Maskine


class FieldworkError(ValueError):
    pass


def machine_width(db: Session, redskab_id: int | None) -> float | None:
    if redskab_id:
        m = db.get(Maskine, redskab_id)
        if m is not None and m.arbejdsbredde_m:
            return float(m.arbejdsbredde_m)
    return None


def default_width(db: Session, a: Aktivitet) -> float | None:
    return machine_width(db, a.redskab_id)


@dataclass
class Preview:
    flade: object  # the covered surface within the pass's areas (EPSG:25832)
    areal_ha: float
    udenfor_ha: float  # covered outside the pass's areas
    planlagt_ha: float
    runs: spor.Runs
    bredde_m: float


def _planned(db: Session, activity_id: int) -> Aktivitet:
    a = db.get(Aktivitet, activity_id)
    if a is None or a.slettet is not None:
        raise FieldworkError("Opgaven findes ikke.")
    if a.status != "planlagt":
        raise FieldworkError("Opgaven er allerede udført.")
    return a


def preview(
    db: Session,
    activity_id: int,
    klient_uuid: str,
    width: float | None,
    redskab_id: int | None = None,
) -> Preview:
    """The width: given, else the chosen machine's, else the planned machine's (assumed fixed)."""
    a = _planned(db, activity_id)
    width = width or machine_width(db, redskab_id) or default_width(db, a)
    if not width:
        raise FieldworkError("Vælg en maskine med arbejdsbredde, eller angiv bredden (m).")
    try:
        track = spor.get(db, klient_uuid)
        cover, runs = spor.coverage(spor.fixes(db, track.id), float(width))
    except spor.TrackError as e:
        raise FieldworkError(str(e)) from e
    areas = aktiviteter._areas_of(db, a.id)
    whole = unary_union([omraader.to_shape(x.geometri) for x in areas])
    inside = cover.intersection(whole)
    return Preview(
        flade=inside,
        areal_ha=round(inside.area / 10_000, 2),
        udenfor_ha=round(cover.difference(whole).area / 10_000, 2),
        planlagt_ha=float(aktiviteter._area_ha(db, a.id)),
        runs=runs,
        bredde_m=float(width),
    )


def carry_out(
    db: Session,
    activity_id: int,
    klient_uuid: str,
    width: float | None,
    dato: date,
    note: str | None,
    bruger_id: int | None,
    redskab_id: int | None = None,
) -> tuple[Aktivitet, Preview]:
    """The planned pass becomes done work with the track's covered surface (and the machine
    driven with, when one was chosen in the field)."""
    a = _planned(db, activity_id)
    track = spor.get(db, klient_uuid)
    spor.finish(db, track)
    p = preview(db, activity_id, klient_uuid, width, redskab_id)
    if p.flade.is_empty or p.flade.area < aktiviteter.MIN_OVERLAP_M2:
        raise FieldworkError("Sporet ligger ikke i opgavens områder.")
    rev = aktiviteter.Revision(
        dato=dato,
        note=note if note is not None else a.note,
        flade=p.flade,
        kilde="spor",
        redskab_id=redskab_id or None,
    )
    try:
        aktiviteter.carry_out(db, a.id, rev, bruger_id)
    except aktiviteter.ActivityError as e:
        raise FieldworkError(str(e)) from e
    spor.link(db, a.id, track, p.bredde_m, p.runs)
    db.flush()
    return a, p


def hours(seconds: int | None) -> str:
    s = int(seconds or 0)
    return f"{s // 3600}:{s % 3600 // 60:02d}"
