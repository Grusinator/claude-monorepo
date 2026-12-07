"""Out in the field (Drift): planned work carried out with a GPS track from the phone.

The covered surface is worked out from the track and the working width (the machine's, or one
given), clipped to the pass's areas, and becomes the surface of the done pass. When the track
covered only part of the planned surface, the rest becomes a new planned pass with the same work
(`rest_af_id` points to the done one), so "I dag" can show "x ha tilbage".
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from shapely.ops import unary_union
from sqlalchemy.orm import Session

from markregister import aktiviteter, omraader, spor
from markregister.models import Aktivitet, AktivitetInput, Maskine

# The rest left by a partly done pass is planned again only when it is worth driving out for.
MIN_REST_M2 = 1000  # 0.1 ha
MIN_REST_SHARE = 0.05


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
    rest_ha: float = 0.0  # left as a new planned pass (only set when carried out)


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
    planned_surface = omraader.to_shape(a.geometri)
    planned_on, planned_note, planned_tool = a.dato, a.note, a.redskab_id
    planned_end = a.dato_til
    area_ids = [x.id for x in aktiviteter._areas_of(db, a.id)]
    inputs = [
        aktiviteter.InputLine(ln.input_id, dosis_pr_ha=Decimal(str(ln.dosis_pr_ha)))
        for ln in db.query(AktivitetInput).filter(AktivitetInput.aktivitet_id == a.id)
    ]
    details = aktiviteter.detail_dict(db, a)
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
    rest = planned_surface.difference(p.flade).buffer(-0.5).buffer(0.5)  # no slivers along edges
    if rest.area >= MIN_REST_M2 and rest.area >= MIN_REST_SHARE * planned_surface.area:
        rest_day = max(planned_on, date.today())
        saved = aktiviteter.save(
            db,
            aktiviteter.ActivityForm(
                type=a.type,
                mark_id=a.mark_id,
                saeson=a.saeson,
                dato=rest_day,
                dato_til=planned_end if planned_end and planned_end >= rest_day else None,
                omraader=area_ids,
                flade=rest,
                redskab_id=planned_tool,
                note=planned_note,
                detaljer=details,
                inputs=inputs,
                status="planlagt",
            ),
            bruger_id,
        )
        saved.aktivitet.rest_af_id = a.id
        p.rest_ha = round(rest.area / 10_000, 2)
        db.flush()
    return a, p


def hours(seconds: int | None) -> str:
    s = int(seconds or 0)
    return f"{s // 3600}:{s % 3600 // 60:02d}"
