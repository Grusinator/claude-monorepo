"""Nitrogen norms and the N budget per field (V9, start of V15).

The norms are gødskningsbekendtgørelsen's Bilag 1, Tabel 1 for the plan period (August to July,
i.e. the season = harvest year 2027 uses 2026/27), read from the official PDF into
data/kvaelstofnormer_<period>.csv (scripts/udtraek_kvaelstofnormer.py). A field's norm depends on
its crop, its soil (JB, from Markdata) and irrigation; the preceding crop's value (forfrugtsværdi,
from the crop history) is deducted when the table says so.

From 2027 the binding limit is the farm's emission quota (V10); the norm stays the economically
optimal amount and the basis of the N budget. The yield correction (column 17/18) is not used yet.
"""

import csv
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister import antagelser, goedning
from markregister.models import (
    Afgroede,
    Afgroedevalg,
    Aktivitet,
    AktivitetInput,
    AktivitetOmraade,
    Dyrkningsomraade,
    Input,
    Mark,
    MarkFakta,
    MarkVersion,
)

DATA = Path(__file__).parent / "data"
PERIODS = {2027: "2026_27"}  # season (harvest year) -> plan period file
COLUMN_LABELS = {
    "uvandet_grovsand": "uvandet grovsand (JB 1+3)",
    "uvandet_finsand": "uvandet finsand (JB 2+4, 10+12)",
    "vandet_sand": "vandet sandjord (JB 1-4)",
    "sandblandet_ler": "sandblandet lerjord (JB 5-6)",
    "ler": "lerjord (JB 7-9)",
    "humus": "humusjord (JB 11)",
}


@lru_cache
def table(period: str) -> dict[int, dict]:
    with open(DATA / f"kvaelstofnormer_{period}.csv", encoding="utf-8") as f:
        lines = [ln for ln in f if not ln.startswith("#")]
    return {int(r["kode"]): r for r in csv.DictReader(lines)}


def period_for(saeson: int) -> tuple[str, bool]:
    """(plan period, exact): the season's own norms, or the newest there are (exact False)."""
    if saeson in PERIODS:
        return PERIODS[saeson], True
    return PERIODS[max(PERIODS)], False


def column(jb: int | None, vandet: bool = False) -> str | None:
    if jb is None:
        return None
    if vandet and 1 <= jb <= 4:
        return "vandet_sand"
    if jb in (1, 3):
        return "uvandet_grovsand"
    if jb in (2, 4, 10, 12):
        return "uvandet_finsand"
    if jb in (5, 6):
        return "sandblandet_ler"
    if jb in (7, 8, 9):
        return "ler"
    if jb == 11:
        return "humus"
    return None


@dataclass
class Norm:
    afgroede_kode: int
    afgroede: str
    kolonne: str | None
    norm_kg_ha: Decimal | None
    forfrugt_kode: int | None
    forfrugt_kg_ha: Decimal  # deducted
    kvote_kg_ha: Decimal | None
    periode: str
    eksakt: bool  # the season's own plan period
    note: str | None = None
    fosfor_kg_ha: Decimal | None = None  # the crop's phosphorus norm (column 19)


def norm(
    saeson: int, kode: int, jb: int | None, forfrugt: int | None = None, vandet: bool = False
) -> Norm:
    period, exact = period_for(saeson)
    t = table(period)
    row = t.get(kode)
    col = column(jb, vandet)
    if row is None:
        return Norm(
            kode,
            str(kode),
            col,
            None,
            forfrugt,
            Decimal(0),
            None,
            period,
            exact,
            "Afgrøden har ingen norm i tabel 1 (fx grøntsager: tabel 2).",
        )
    if col is None:
        return Norm(
            kode,
            row["navn"],
            None,
            None,
            forfrugt,
            Decimal(0),
            None,
            period,
            exact,
            "Jordtypen (JB) mangler: hent Markdata eller ret den i hånden.",
        )
    value = Decimal(row[f"norm_{col}"])
    deduct = Decimal(0)
    if forfrugt is not None and row["indregn_forfrugt"] == "True" and forfrugt in t:
        deduct = Decimal(t[forfrugt]["forfrugtsvaerdi"])
    return Norm(
        kode,
        row["navn"],
        col,
        value,
        forfrugt,
        deduct,
        max(Decimal(0), value - deduct),
        period,
        exact,
        fosfor_kg_ha=Decimal(row["fosfor"]) if row.get("fosfor") else None,
    )


@dataclass
class FieldN:
    version_id: int
    marknr: str
    navn: str | None
    areal_ha: Decimal
    jb: int | None
    norm: Norm | None
    kvote_kg: Decimal | None
    tilfoert_kg: Decimal  # planned and done N, effective (manure at its utilisation)
    tilfoert_kg_ha: Decimal
    balance_kg: Decimal | None  # quota - applied (negative: over)
    fosfor_tilfoert_kg_ha: Decimal = Decimal(0)
    kalium_tilfoert_kg_ha: Decimal = Decimal(0)
    jordproeve: dict | None = None  # the latest sampling's mean Rt, Pt, Kt, Mgt and its date


def _main_crop(db: Session, version_id: int) -> int | None:
    """The crop on most of the field's area this season."""
    return db.scalar(
        select(Afgroedevalg.hovedafgroede_kode)
        .join(Dyrkningsomraade, Dyrkningsomraade.id == Afgroedevalg.omraade_id)
        .where(Dyrkningsomraade.mark_version_id == version_id)
        .group_by(Afgroedevalg.hovedafgroede_kode)
        .order_by(func.sum(Dyrkningsomraade.areal_ha).desc())
        .limit(1)
    )


def _applied(db: Session, mark_id: int, saeson: int, nutrient: str = "n") -> Decimal:
    """kg of a nutrient on the field from the season's fertiliser passes (planned and done);
    N from manure counts with its utilisation, P and K in full."""
    rows = db.execute(
        select(
            AktivitetInput.dosis_pr_ha, AktivitetInput.input_id, func.sum(AktivitetOmraade.areal_ha)
        )
        .join(Aktivitet, Aktivitet.id == AktivitetInput.aktivitet_id)
        .join(AktivitetOmraade, AktivitetOmraade.aktivitet_id == Aktivitet.id)
        .where(
            Aktivitet.mark_id == mark_id,
            Aktivitet.saeson == saeson,
            Aktivitet.slettet.is_(None),
            Aktivitet.erstattet.is_(None),
            Aktivitet.annulleret.is_(None),
        )
        .group_by(AktivitetInput.id, AktivitetInput.dosis_pr_ha, AktivitetInput.input_id)
    ).all()
    total = Decimal(0)
    a = antagelser.of(db)
    for dose, input_id, ha in rows:
        item = db.get(Input, input_id)
        n = goedning.per_unit(item).get(nutrient) or Decimal(0)
        kg = Decimal(str(dose)) * n * Decimal(str(ha))
        if nutrient == "n" and item.type == "husdyrgoedning":
            kg = kg * goedning.utilisation(item, a) / 100  # P15: the kind's requirement
        total += kg
    return total.quantize(Decimal("0.1"))


def per_field(db: Session, saeson: int, vandet: bool = False) -> list[FieldN]:
    out = []
    rows = db.execute(
        select(MarkVersion, Mark.marknr, Mark.navn)
        .join(Mark, Mark.id == MarkVersion.mark_id)
        .where(MarkVersion.saeson == saeson)
        .order_by(Mark.marknr)
    ).all()
    from markregister import jordproever

    soils = {s.mark_id: s for s in jordproever.per_field(db, saeson)}
    for v, nr, navn in rows:
        facts = db.get(MarkFakta, v.id)
        jb = facts.dominerende_jb if facts else None
        prev = None
        if facts and facts.historik:
            last = next((h for h in facts.historik if h["aar"] == saeson - 1), None)
            prev = last["kode"] if last else None
        crop = _main_crop(db, v.id)
        n = norm(saeson, crop, jb, prev, vandet) if crop is not None else None
        ha = Decimal(str(v.areal_ha or 0))
        applied = _applied(db, v.mark_id, saeson)
        quota = (
            (n.kvote_kg_ha * ha).quantize(Decimal("0.1"))
            if n and n.kvote_kg_ha is not None
            else None
        )
        out.append(
            FieldN(
                v.id,
                nr,
                navn,
                ha,
                jb,
                n,
                quota,
                applied,
                _per_ha(applied, ha),
                (quota - applied) if quota is not None else None,
                _per_ha(_applied(db, v.mark_id, saeson, "p"), ha),
                _per_ha(_applied(db, v.mark_id, saeson, "k"), ha),
                _soil(soils.get(v.mark_id)),
            )
        )
    return out


def _per_ha(kg: Decimal, ha: Decimal) -> Decimal:
    return (kg / ha).quantize(Decimal("0.1")) if ha else Decimal(0)


def _soil(s) -> dict | None:
    if s is None or not s.antal:
        return None
    return {k: float(x) for k, x in s.middel.items()} | {"dato": s.seneste}


def crop_name(db: Session, kode: int | None) -> str | None:
    return db.scalar(select(Afgroede.navn).where(Afgroede.kode == kode)) if kode else None
