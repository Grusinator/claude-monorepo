"""What the season's planned work needs (P8): amounts per input, and seed per crop and variety.

Only planned, current passes count (not deleted, not replaced). Amounts are the totals stored on
each
pass (dose per ha times the pass's area), so a pass over part of an area counts with its own area.
Seed per crop and variety comes from the sowing's seed rate in kg/ha times the pass's area; sowings
with a rate in another unit are counted apart. The stock column is what is held now (done work
subtracted), so "mangler" is what must be bought or made before the work is done.
"""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister import goedning, inputs
from markregister.models import (
    Afgroede,
    Aktivitet,
    AktivitetInput,
    AktivitetOmraade,
    AktivitetSaaning,
    Input,
)


def _planned(q, saeson: int):
    return q.where(
        Aktivitet.saeson == saeson,
        Aktivitet.status == "planlagt",
        Aktivitet.slettet.is_(None),
        Aktivitet.erstattet.is_(None),
    )


@dataclass
class InputNeed:
    input_id: int
    navn: str
    enhed: str
    maengde: Decimal
    koersler: int
    beholdning: Decimal
    mangler: Decimal  # 0 when the stock covers it


@dataclass
class Group:
    type: str
    label: str
    rows: list[InputNeed]


def per_input(db: Session, saeson: int) -> list[Group]:
    q = _planned(
        select(
            Input.id,
            Input.type,
            Input.navn,
            Input.enhed,
            func.sum(AktivitetInput.maengde),
            func.count(func.distinct(Aktivitet.id)),
        )
        .join(AktivitetInput, AktivitetInput.input_id == Input.id)
        .join(Aktivitet, Aktivitet.id == AktivitetInput.aktivitet_id)
        .group_by(Input.id, Input.type, Input.navn, Input.enhed),
        saeson,
    )
    groups: dict[str, list[InputNeed]] = defaultdict(list)
    mixes = goedning.mixtures(db)
    found: dict[int, list] = {}
    for iid, type_, navn, enhed, total, n in db.execute(q):
        for pid, share in mixes.get(iid, [(iid, Decimal(1))]):  # P14: a mixture needs its parts
            row = found.setdefault(pid, [pid, type_, navn, enhed, Decimal(0), 0])
            if pid != iid:
                part = db.get(Input, pid)
                row[1:4] = part.type, part.navn, part.enhed
            row[4] += Decimal(str(total or 0)) * share
            row[5] += n
    for iid, type_, navn, enhed, total, n in found.values():
        total = total.quantize(Decimal("0.001"))
        held = goedning.on_stock(db, iid)
        groups[type_].append(
            InputNeed(
                iid, navn, enhed, total, n, held, max(total - max(held, Decimal(0)), Decimal(0))
            )
        )
    return [
        Group(t, inputs.TYPE_LABELS[t], sorted(groups[t], key=lambda r: r.navn.lower()))
        for t in inputs.TYPE_LABELS
        if t in groups
    ]


@dataclass
class SeedNeed:
    afgroede: str
    sort: str | None
    areal_ha: Decimal
    kg: Decimal | None  # None: no seed rate in kg/ha on any of the sowings
    uden_maengde: int  # sowings without a rate in kg/ha


def per_crop(db: Session, saeson: int) -> list[SeedNeed]:
    area = (
        select(AktivitetOmraade.aktivitet_id, func.sum(AktivitetOmraade.areal_ha).label("ha"))
        .group_by(AktivitetOmraade.aktivitet_id)
        .subquery()
    )
    q = _planned(
        select(
            Afgroede.navn,
            AktivitetSaaning.sort,
            AktivitetSaaning.udsaed_maengde,
            AktivitetSaaning.udsaed_enhed,
            area.c.ha,
        )
        .select_from(Aktivitet)
        .join(AktivitetSaaning, AktivitetSaaning.aktivitet_id == Aktivitet.id)
        .outerjoin(Afgroede, Afgroede.kode == AktivitetSaaning.afgroede_kode)
        .join(area, area.c.aktivitet_id == Aktivitet.id),
        saeson,
    ).where(Aktivitet.type == "saaning")
    out: dict[tuple, SeedNeed] = {}
    for crop, sort, rate, unit, ha in db.execute(q):
        key = (crop or "Afgrøde ikke valgt", (sort or "").strip() or None)
        row = out.setdefault(key, SeedNeed(*key, Decimal(0), None, 0))
        ha = Decimal(str(ha or 0))
        row.areal_ha += ha
        if rate is not None and (unit or "kg/ha") == "kg/ha":
            row.kg = (row.kg or Decimal(0)) + Decimal(str(rate)) * ha
        else:
            row.uden_maengde += 1
    return sorted(out.values(), key=lambda r: (r.afgroede.lower(), (r.sort or "").lower()))
