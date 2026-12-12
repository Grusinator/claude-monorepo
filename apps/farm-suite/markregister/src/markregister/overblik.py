"""Season summary (O3): per crop and variety the area, the harvest and t per ha, and the passes.

The area is the season's cultivated areas with that crop. A harvest pass that covers areas with
different crops is shared out by the hectares it covered on each. Passes are counted once per crop
they touched: done ones, and planned ones apart.
"""

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import antagelser, hoest
from markregister.aktiviteter import TYPE_LABELS
from markregister.models import (
    Afgroede,
    Afgroedevalg,
    Aktivitet,
    AktivitetHoest,
    AktivitetOmraade,
    Dyrkningsomraade,
    MarkVersion,
)

NONE = (None, "Ingen afgrøde", None, None)


def _q(x: Decimal, places: str = "0.01") -> Decimal:
    return x.quantize(Decimal(places), ROUND_HALF_UP)


@dataclass
class CropRow:
    kode: int | None
    afgroede: str
    sort: str | None
    gruppe: str | None
    areal_ha: Decimal = Decimal(0)
    hoestet_t: Decimal = Decimal(0)
    hoestet_ha: Decimal = Decimal(0)  # hectares the harvest passes covered
    ved_standard_t: Decimal = Decimal(0)
    standard_vand: Decimal | None = None
    vand_kendt: bool = True  # every harvest pass had a water %
    udfoert: dict = field(default_factory=dict)  # type -> count
    planlagt: dict = field(default_factory=dict)

    @property
    def navn(self) -> str:
        return f"{self.afgroede}, {self.sort}" if self.sort else self.afgroede

    @property
    def t_ha(self) -> Decimal | None:
        if not self.hoestet_t or not self.hoestet_ha:
            return None
        return _q(self.hoestet_t / self.hoestet_ha, "0.1")

    @property
    def standard_t_ha(self) -> Decimal | None:
        if not self.vand_kendt or self.standard_vand is None or not self.hoestet_ha:
            return None
        return _q(self.ved_standard_t / self.hoestet_ha, "0.1")

    @property
    def koersler(self) -> list[tuple[str, int, int]]:
        """(label, done, planned) per kind of work, in the usual order."""
        return [
            (label, self.udfoert.get(t, 0), self.planlagt.get(t, 0))
            for t, label in TYPE_LABELS.items()
            if self.udfoert.get(t) or self.planlagt.get(t)
        ]


def _area_crops(db: Session, ids=None) -> dict[int, tuple]:
    q = (
        select(
            Dyrkningsomraade.id,
            Afgroede.kode,
            Afgroede.navn,
            Afgroedevalg.sort,
            Afgroede.gruppe,
        )
        .join(Afgroedevalg, Afgroedevalg.omraade_id == Dyrkningsomraade.id)
        .join(Afgroede, Afgroede.kode == Afgroedevalg.hovedafgroede_kode)
    )
    if ids is not None:
        q = q.where(Dyrkningsomraade.id.in_(ids))
    return {r[0]: tuple(r[1:]) for r in db.execute(q)}


def season(db: Session, saeson: int) -> list[CropRow]:
    rows: dict[tuple, CropRow] = {}
    standards = antagelser.of(db).STANDARD_WATER

    def row(key) -> CropRow:
        if key not in rows:
            kode, navn, sort, gruppe = key
            std = standards.get(gruppe)
            rows[key] = CropRow(kode, navn, sort, gruppe, standard_vand=std)
        return rows[key]

    areas = db.execute(
        select(Dyrkningsomraade.id, Dyrkningsomraade.areal_ha)
        .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
        .where(MarkVersion.saeson == saeson, Dyrkningsomraade.dyrket.is_(True))
    ).all()
    crops = _area_crops(db, ids=[a for a, _ in areas])
    for area_id, ha in areas:
        row(crops.get(area_id, NONE)).areal_ha += Decimal(str(ha or 0))

    passes = db.execute(
        select(Aktivitet.id, Aktivitet.type, Aktivitet.status, AktivitetOmraade.omraade_id,
               AktivitetOmraade.areal_ha)
        .join(AktivitetOmraade, AktivitetOmraade.aktivitet_id == Aktivitet.id)
        .where(
            Aktivitet.saeson == saeson,
            Aktivitet.erstattet.is_(None),
            Aktivitet.annulleret.is_(None),
            Aktivitet.slettet.is_(None),
        )
    ).all()  # fmt: skip
    pass_crops = _area_crops(db, ids={p.omraade_id for p in passes})
    by_pass: dict[int, list] = {}
    for p in passes:
        by_pass.setdefault(p.id, []).append(p)
    harvests = {
        h.aktivitet_id: h
        for h in db.scalars(select(AktivitetHoest).where(AktivitetHoest.aktivitet_id.in_(by_pass)))
    }
    for pass_id, parts in by_pass.items():
        kind, status = parts[0].type, parts[0].status
        share: dict[tuple, Decimal] = {}
        for p in parts:
            key = pass_crops.get(p.omraade_id, NONE)
            share[key] = share.get(key, Decimal(0)) + Decimal(str(p.areal_ha or 0))
        for key in share:
            counts = row(key).udfoert if status == "udfoert" else row(key).planlagt
            counts[kind] = counts.get(kind, 0) + 1
        h = harvests.get(pass_id)
        if status != "udfoert" or kind != "hoest" or h is None or h.maengde_t is None:
            continue
        total_ha = sum(share.values())
        if not total_ha:
            continue
        for key, ha in share.items():
            r = row(key)
            t = Decimal(str(h.maengde_t)) * ha / total_ha
            r.hoestet_t += t
            r.hoestet_ha += ha
            std = hoest.at_standard(t, h.vand_pct, r.standard_vand)
            if std is None:
                r.vand_kendt = False
            else:
                r.ved_standard_t += std
    out = [r for r in rows.values() if r.areal_ha or r.udfoert or r.planlagt]
    for r in out:
        r.areal_ha, r.hoestet_t = _q(r.areal_ha), _q(r.hoestet_t, "0.1")
    return sorted(out, key=lambda r: (r.kode is None, r.afgroede, r.sort or ""))
