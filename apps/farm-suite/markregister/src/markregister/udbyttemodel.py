"""The yield model (V12): a base figure times factors, each with its source, and a range.

    expected = base (crop, area) x soil x preceding crop x the field's own record

- base: Danmarks Statistik's average yield for the crop in the farm's area, the last 5 years (V6);
- soil: the regulation's yield norm for the field's JB column over the mean of its columns (V9);
- preceding crop: the regulation's higher yield norm when the preceding crop is not cereal (note 2);
- own record: the field's yields against the statistics (V6 index), drawn towards 1 when the years
  are few (n / (n + 2)), so one good year does not make a good field.
A factor without data is 1 and says so. The range is the base's year-to-year variation (±1 standard
deviation). New factors (N, variety, sowing date, weather) are added as more functions returning a
Factor: nothing else changes.
"""

import statistics
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import kvaelstof, udbytte
from markregister.models import Afgroede, Bedrift, Mark, MarkFakta, MarkVersion

YEARS = 5


@dataclass
class Factor:
    navn: str
    vaerdi: float
    kilde: str
    forklaring: str


@dataclass
class Estimate:
    afgroede_kode: int
    afgroede: str
    grundtal_t_ha: float | None
    faktorer: list = field(default_factory=list)
    forventet_t_ha: float | None = None
    lav_t_ha: float | None = None
    hoej_t_ha: float | None = None
    note: str | None = None


def _base(db: Session, kode: int, area: str, saeson: int) -> tuple[float, float, list] | None:
    """(mean t/ha, coefficient of variation, years) of the statistics' last YEARS years."""
    stats = udbytte.statistics(db, area)
    names = udbytte.CROPS_OF_CODE.get(kode, [])
    per_year = {}
    for (crop, year), t in stats.items():
        if crop in names and year < saeson:
            per_year[year] = float(t)
    years = sorted(per_year)[-YEARS:]
    if not years:
        return None
    ys = [per_year[y] for y in years]
    mean = statistics.mean(ys)
    cv = statistics.pstdev(ys) / mean if len(ys) > 1 and mean else 0.15
    return mean, cv, years


def soil_factor(saeson: int, kode: int, jb: int | None) -> Factor:
    period, _ = kvaelstof.period_for(saeson)
    row = kvaelstof.table(period).get(kode)
    col = kvaelstof.column(jb)
    source = f"Gødskningsbekendtgørelsen {period.replace('_', '/')}, bilag 1, tabel 1 (normudbytte)"
    if row is None or col is None or not row.get(f"udbytte_{col}"):
        why = "Jordtypen mangler." if col is None else "Tabellen har ikke normudbytte for afgrøden."
        return Factor("Jordtype", 1.0, source, why)
    ys = [float(row[f"udbytte_{c}"]) for c in kvaelstof.COLUMN_LABELS if row.get(f"udbytte_{c}")]
    value = float(row[f"udbytte_{col}"]) / statistics.mean(ys)
    return Factor(
        "Jordtype",
        round(value, 3),
        source,
        f"JB {jb}: {row[f'udbytte_{col}']} mod gennemsnit {statistics.mean(ys):.0f} for afgrøden.",
    )


def preceding_factor(
    db: Session, saeson: int, kode: int, jb: int | None, forfrugt: int | None
) -> Factor:
    period, _ = kvaelstof.period_for(saeson)
    row = kvaelstof.table(period).get(kode)
    col = kvaelstof.column(jb)
    source = f"Gødskningsbekendtgørelsen {period.replace('_', '/')}, bilag 1, tabel 1, note 2"
    if forfrugt is None:
        return Factor("Forfrugt", 1.0, source, "Forfrugten kendes ikke (hent Markdata).")
    group = db.scalar(select(Afgroede.gruppe).where(Afgroede.kode == forfrugt))
    alt = row.get(f"udbytte_ikke_korn_{col}") if row and col else None
    if group == "korn" or not alt:
        why = "Forfrugten er korn." if group == "korn" else "Ingen forskel i tabellen for afgrøden."
        return Factor("Forfrugt", 1.0, source, why)
    value = float(alt) / float(row[f"udbytte_{col}"])
    return Factor(
        "Forfrugt",
        round(value, 3),
        source,
        f"Forfrugten er ikke korn: {alt} i stedet for {row[f'udbytte_{col}']}.",
    )


def own_factor(db: Session, farm: Bedrift, mark_id: int, saeson: int) -> Factor:
    idx = [
        r.indeks
        for r in udbytte.history(db, farm)
        if r.mark_id == mark_id and r.aar < saeson and r.indeks
    ]
    if not idx:
        return Factor(
            "Markens egne år",
            1.0,
            "Udbytte (V6)",
            "Ingen egne år med statistik at sammenligne med.",
        )
    n = len(idx)
    mean = statistics.mean(idx) / 100
    value = 1 + (mean - 1) * n / (n + 2)
    return Factor(
        "Markens egne år",
        round(value, 3),
        "Udbytte (V6)",
        f"{n} år, indeks {statistics.mean(idx):.0f} i snit; trukket mod 100, fordi årene er få.",
    )


def estimate(db: Session, farm: Bedrift, version: MarkVersion, saeson: int, kode: int) -> Estimate:
    name = db.scalar(select(Afgroede.navn).where(Afgroede.kode == kode)) or str(kode)
    area = farm.statistik_omraade or udbytte.WHOLE_COUNTRY
    base = _base(db, kode, area, saeson)
    if base is None and area != udbytte.WHOLE_COUNTRY:  # the area lacks the crop: the country
        area = udbytte.WHOLE_COUNTRY
        base = _base(db, kode, area, saeson)
    if base is None:
        why = (
            "Ingen statistik for afgrøden: hent den herunder."
            if kode in udbytte.CROPS_OF_CODE
            else "Danmarks Statistik har ikke udbytter for afgrøden (fx græs og brak)."
        )
        return Estimate(kode, name, None, note=why)
    mean, cv, years = base
    facts = db.get(MarkFakta, version.id)
    jb = facts.dominerende_jb if facts else None
    prev = None
    if facts and facts.historik:
        last = next((h for h in facts.historik if h["aar"] == saeson - 1), None)
        prev = last["kode"] if last else None
    factors = [
        soil_factor(saeson, kode, jb),
        preceding_factor(db, saeson, kode, jb, prev),
        own_factor(db, farm, version.mark_id, saeson),
    ]
    value = mean
    for f in factors:
        value *= f.vaerdi
    base_factor = Factor(
        "Grundtal",
        round(mean, 2),
        f"Danmarks Statistik, {area}, {years[0]}–{years[-1]}",
        f"Gennemsnit af {len(years)} år; år-til-år-udsving ±{cv * 100:.0f} %.",
    )
    return Estimate(
        kode,
        name,
        round(mean, 2),
        [base_factor, *factors],
        round(value, 2),
        round(value * (1 - cv), 2),
        round(value * (1 + cv), 2),
    )


def per_field(db: Session, farm: Bedrift, saeson: int) -> list[tuple]:
    """(field number, area ha, Estimate or None) for the season's fields."""
    out = []
    for v, nr in db.execute(
        select(MarkVersion, Mark.marknr)
        .join(Mark, Mark.id == MarkVersion.mark_id)
        .where(MarkVersion.saeson == saeson)
        .order_by(Mark.marknr)
    ).all():
        crop = kvaelstof._main_crop(db, v.id)
        out.append(
            (nr, float(v.areal_ha or 0), estimate(db, farm, v, saeson, crop) if crop else None)
        )
    return out
