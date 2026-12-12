"""The season plan (P4): every area with its crop and planned passes, and the hectares per crop;
and copying passes from one area to others (P6).

Copied passes are new planned passes on the whole of the target areas. Doses per ha are kept and
totals follow the new area. From the season before, dates move one year (same ISO week and weekday)
and what was measured when the work was done (harvest, seed lot, notes) is left out.
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister import aktiviteter, plan
from markregister.models import (
    Afgroede,
    Afgroedevalg,
    Aktivitet,
    AktivitetInput,
    AktivitetOmraade,
    Dyrkningsomraade,
    Input,
    Mark,
    MarkVersion,
    Maskine,
)


@dataclass
class Pass:
    id: int
    dato: date
    label: str
    dato_til: date | None = None


@dataclass
class AreaRow:
    id: int
    mark_id: int
    marknr: str
    marknavn: str | None
    navn: str
    areal_ha: Decimal
    kode: int | None  # also the code reported in the single application
    afgroede: str | None
    sort: str | None
    efterafgroede: str | None
    gruppe: str | None
    planlagt: list[Pass] = field(default_factory=list)
    udfoert: int = 0

    @property
    def titel(self) -> str:
        return self.navn if self.navn.startswith(self.marknr) else f"{self.marknr} {self.navn}"


@dataclass
class CropTotal:
    afgroede: str
    sort: str | None
    gruppe: str | None
    omraader: int
    areal_ha: Decimal


def _natural(text: str) -> list:
    return [(0, int(t), "") if t.isdigit() else (1, 0, t) for t in re.findall(r"\d+|\D+", text)]


def _live(q):
    """Passes that count: not deleted, replaced by a correction, or cancelled."""
    return q.where(
        Aktivitet.slettet.is_(None),
        Aktivitet.erstattet.is_(None),
        Aktivitet.annulleret.is_(None),
    )


def areas(db: Session, saeson: int) -> list[AreaRow]:
    rows = [
        AreaRow(
            area.id,
            mark.id,
            mark.marknr,
            mark.navn,
            area.navn,
            Decimal(str(area.areal_ha or 0)),
            crop.hovedafgroede_kode if crop else None,
            name,
            crop.sort if crop else None,
            crop.efterafgroede if crop else None,
            group,
        )
        for area, mark, crop, name, group in db.execute(
            select(Dyrkningsomraade, Mark, Afgroedevalg, Afgroede.navn, Afgroede.gruppe)
            .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
            .join(Mark, Mark.id == MarkVersion.mark_id)
            .outerjoin(Afgroedevalg, Afgroedevalg.omraade_id == Dyrkningsomraade.id)
            .outerjoin(Afgroede, Afgroede.kode == Afgroedevalg.hovedafgroede_kode)
            .where(MarkVersion.saeson == saeson)
        )
    ]
    rows.sort(key=lambda r: (_natural(r.marknr), r.mark_id, _natural(r.navn)))
    by_id = {r.id: r for r in rows}
    passes = db.execute(
        _live(
            select(
                AktivitetOmraade.omraade_id,
                Aktivitet.id,
                Aktivitet.dato,
                Aktivitet.dato_til,
                Aktivitet.type,
                Aktivitet.status,
            )
            .join(Aktivitet, Aktivitet.id == AktivitetOmraade.aktivitet_id)
            .where(Aktivitet.saeson == saeson)
            .order_by(Aktivitet.dato, Aktivitet.id)
        )
    )
    for area_id, pass_id, day, end, type_, status in passes:
        row = by_id.get(area_id)
        if row is None:  # an area split or joined away
            continue
        if status == "planlagt":
            row.planlagt.append(Pass(pass_id, day, plan.PLAN_TYPES.get(type_, type_), end))
        else:
            row.udfoert += 1
    return rows


def totals(rows: list[AreaRow]) -> list[CropTotal]:
    """Hectares per crop and variety, largest first; areas without a crop last."""
    out: dict[tuple, CropTotal] = {}
    for r in rows:
        t = out.setdefault(
            (r.kode, r.sort),
            CropTotal(r.afgroede or "Ingen afgrøde", r.sort, r.gruppe, 0, Decimal(0)),
        )
        t.omraader += 1
        t.areal_ha += r.areal_ha
    return [
        t
        for (kode, _), t in sorted(
            out.items(), key=lambda kv: (kv[0][0] is None, -kv[1].areal_ha, kv[1].afgroede)
        )
    ]


# --- P6: copy passes to other areas ---


def a_year_on(day: date, years: int = 1) -> date:
    """The same ISO week and weekday `years` later (week 53 becomes 52 in a year without it)."""
    iso = day.isocalendar()
    try:
        return date.fromisocalendar(iso.year + years, iso.week, iso.weekday)
    except ValueError:
        return date.fromisocalendar(iso.year + years, 52, iso.weekday)


@dataclass
class Candidate:
    row: plan.PlanRow
    status: str
    ny_dato: date
    advarsler: list[str] = field(default_factory=list)  # not ticked beforehand when it has any


def _source_season(db: Session, saeson: int, from_area: int) -> int:
    source = db.scalar(
        select(MarkVersion.saeson)
        .join(Dyrkningsomraade, Dyrkningsomraade.mark_version_id == MarkVersion.id)
        .where(Dyrkningsomraade.id == from_area)
    )
    if source not in (saeson, saeson - 1):
        raise plan.PlanError(f"Vælg et område fra {saeson} eller {saeson - 1} at kopiere fra.")
    return source


def _passes(db: Session, saeson: int, from_area: int) -> tuple[int, list[Aktivitet]]:
    """This season: the planned passes. The season before: done and planned ones, except the rest of
    a partly driven pass (the done part already stands for the whole pass)."""
    source = _source_season(db, saeson, from_area)
    q = _live(
        select(Aktivitet)
        .join(AktivitetOmraade, AktivitetOmraade.aktivitet_id == Aktivitet.id)
        .where(AktivitetOmraade.omraade_id == from_area, Aktivitet.saeson == source)
        .order_by(Aktivitet.dato, Aktivitet.id)
    )
    if source == saeson:
        q = q.where(Aktivitet.status == "planlagt")
    else:
        q = q.where(Aktivitet.rest_af_id.is_(None))
    return source, list(db.scalars(q))


def _targets(
    db: Session, saeson: int, from_area: int, target_ids: list[int]
) -> list[Dyrkningsomraade]:
    if from_area in target_ids:
        raise plan.PlanError("Et område kan ikke kopieres til sig selv.")
    return plan._areas(db, saeson, target_ids)


def candidates(db: Session, saeson: int, from_area: int, target_ids: list[int]) -> list[Candidate]:
    """The passes that can be copied, with the new date and what the user should know first."""
    targets = _targets(db, saeson, from_area, target_ids)
    source, acts = _passes(db, saeson, from_area)
    by_id = {r.id: r for r in areas(db, saeson)}
    rows = [by_id[t.id] for t in targets]
    existing = set(
        db.execute(
            _live(
                select(AktivitetOmraade.omraade_id, Aktivitet.type, Aktivitet.dato)
                .join(Aktivitet, Aktivitet.id == AktivitetOmraade.aktivitet_id)
                .where(AktivitetOmraade.omraade_id.in_([t.id for t in targets]))
            )
        )
        .tuples()
        .all()
    )
    out = []
    for a in acts:
        c = Candidate(plan._row(db, a), a.status, a_year_on(a.dato, saeson - source))
        there = [r.titel for r in rows if (r.id, a.type, c.ny_dato) in existing]
        if there:
            c.advarsler.append(f"{', '.join(there)} har allerede den slags arbejde den dag.")
        if a.type == "saaning":
            code = (c.row.felter or {}).get("afgroede_kode")
            seeds = [db.get(Input, d["input_id"]) for d in c.row.doser or []]
            if any(i is not None and i.er_efterafgroede for i in seeds):
                code = None  # catch crop seed leaves the main crop alone
            other = [r for r in rows if code and r.kode and r.kode != code]
            if other:
                crop = db.get(Afgroede, code)
                c.advarsler.append(
                    f"Sår {crop.navn}. Det ændrer afgrøden på "
                    + ", ".join(f"{r.titel} ({r.afgroede})" for r in other)
                    + "."
                )
        out.append(c)
    return out


def _details(db: Session, a: Aktivitet, share: Decimal, new_season: bool) -> dict:
    """The details to copy. `share` is the new area over the old one, for amounts in total."""
    allowed = aktiviteter.DETAIL_FIELDS.get(a.type, ())
    d = {k: v for k, v in aktiviteter.detail_dict(db, a).items() if k in allowed and v is not None}
    if new_season:
        d.pop("parti", None)  # another lot next year
    if a.type == "hoest":
        if a.status == "udfoert":
            return {}  # a result, not a plan
        places = Decimal("0.001")
        if d.get("halm_baller") is not None:
            d["halm_baller"] = int(
                (Decimal(d["halm_baller"]) * share).to_integral_value(ROUND_HALF_UP)
            )
            if d.get("halm_t_balle") is not None:
                d.pop("halm_t", None)  # worked out again from the bales
        for key in ("maengde_t", "halm_t"):
            if d.get(key) is not None:
                d[key] = (Decimal(str(d[key])) * share).quantize(places, ROUND_HALF_UP)
    return d


def copy(
    db: Session,
    saeson: int,
    from_area: int,
    target_ids: list[int],
    pass_ids: list[int],
    bruger_id: int | None,
) -> list[Aktivitet]:
    """Copy the chosen passes as planned work: one pass per target field, as when planning."""
    targets = _targets(db, saeson, from_area, target_ids)
    source, acts = _passes(db, saeson, from_area)
    wanted = set(pass_ids)
    if not wanted:
        raise plan.PlanError("Vælg mindst én kørsel at kopiere.")
    if wanted - {a.id for a in acts}:
        raise plan.PlanError("En af kørslerne kan ikke kopieres længere. Opdatér siden.")
    mark_of = dict(
        db.execute(
            select(MarkVersion.id, MarkVersion.mark_id).where(
                MarkVersion.id.in_([t.mark_version_id for t in targets])
            )
        )
        .tuples()
        .all()
    )
    by_mark: dict[int, list[Dyrkningsomraade]] = defaultdict(list)
    for t in targets:
        by_mark[mark_of[t.mark_version_id]].append(t)
    created = []
    for a in (a for a in acts if a.id in wanted):
        new_day = a_year_on(a.dato, saeson - source)
        lines = []
        for line, item in db.execute(
            select(AktivitetInput, Input)
            .join(Input, Input.id == AktivitetInput.input_id)
            .where(AktivitetInput.aktivitet_id == a.id)
        ):
            if item.arkiveret:
                raise plan.PlanError(
                    f"{item.navn} er arkiveret. Fravælg kørslen, eller hent {item.navn} frem igen."
                )
            lines.append(aktiviteter.InputLine(item.id, dosis_pr_ha=Decimal(str(line.dosis_pr_ha))))
        machine = db.get(Maskine, a.redskab_id) if a.redskab_id else None
        old_ha = Decimal(
            str(
                db.scalar(
                    select(func.sum(AktivitetOmraade.areal_ha)).where(
                        AktivitetOmraade.aktivitet_id == a.id
                    )
                )
            )
        )
        for mark_id, group in by_mark.items():
            new_ha = sum((Decimal(str(t.areal_ha)) for t in group), Decimal(0))
            try:
                saved = aktiviteter.save(
                    db,
                    aktiviteter.ActivityForm(
                        type=a.type,
                        mark_id=mark_id,
                        saeson=saeson,
                        dato=new_day,
                        dato_til=new_day + (a.dato_til - a.dato) if a.dato_til else None,
                        omraader=[t.id for t in group],
                        redskab_id=machine.id if machine and machine.aktiv else None,
                        note=a.note if a.status == "planlagt" else None,
                        inputs=lines,
                        detaljer=_details(
                            db, a, new_ha / old_ha if old_ha else Decimal(1), source != saeson
                        ),
                        status="planlagt",
                    ),
                    bruger_id,
                )
            except aktiviteter.ActivityError as e:
                raise plan.PlanError(str(e)) from e
            created.append(saved.aktivitet)
    return created
