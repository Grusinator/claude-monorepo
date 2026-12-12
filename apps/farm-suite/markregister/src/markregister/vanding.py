"""Irrigation need (V24): a daily water balance of each field's root zone through the season.

The deficit D (mm below field capacity) starts at 0 on 1 April and changes each day by

    D = clamp(D + Kc x ET_ref - rain - irrigation, 0, TAW)

where ET_ref is DMI's Makkink reference evaporation and rain DMI's precipitation, both from the
10 km grid cell the field lies in (fields far apart get their own cell), Kc the crop coefficient
for the crop and date, and TAW the plant-available water of the root zone (soil column x root
depth). Rain above field capacity drains away. Irrigate when D passes the threshold (half of TAW).
Ahead, DMI's forecast rain is used for its days, then no rain, with the evaporation of the last
week. Every figure is an assumption (antagelser.py), much like Markvand but simpler: no
interception, no early root growth, no capillary rise.

Grid values are stored in vejr_doegn under station_id "g10_<N>_<E>" (shared by all farms).
"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister import antagelser as A
from markregister import kvaelstof, vejr
from markregister.adapters import dmi
from markregister.models import Afgroede, Mark, MarkFakta, MarkVersion, Vanding, VejrDoegn

ET = "pot_evaporation_makkink"
RAIN = "acc_precip"
HORIZON = 10  # days ahead to look for the threshold


class WaterError(ValueError):
    pass


def window(saeson: int) -> tuple[date, date]:
    (m1, d1), (m2, d2) = A.WATER_SEASON
    return date(saeson, m1, d1), date(saeson, m2, d2)


def store_key(cell: str) -> str:
    """'10km_626_53' -> 'g10_626_53' (vejr_doegn.station_id holds 10 characters)."""
    return "g10_" + cell.removeprefix("10km_")


def cells(db: Session, saeson: int) -> dict[int, str]:
    """field id -> DMI 10 km grid cell of the field's middle."""
    rows = db.execute(
        select(
            MarkVersion.mark_id,
            func.ST_X(func.ST_Transform(func.ST_Centroid(MarkVersion.geometri), 25832)),
            func.ST_Y(func.ST_Transform(func.ST_Centroid(MarkVersion.geometri), 25832)),
        ).where(MarkVersion.saeson == saeson)
    ).all()
    return {m: f"10km_{int(y // 10000)}_{int(x // 10000)}" for m, x, y in rows}


def refresh(db: Session, saeson: int, http=None, today: date | None = None) -> int:
    """Fetch the season's missing grid days up to yesterday for every field's cell."""
    start, stop = window(saeson)
    end = min(stop, (today or date.today()) - timedelta(days=1))
    if start > end:
        raise WaterError(f"Sæsonen {saeson} er ikke begyndt endnu.")
    found = sorted(set(cells(db, saeson).values()))
    if not found:
        raise WaterError("Der er ingen marker i sæsonen.")
    stored = 0
    for cell in found:
        key = store_key(cell)
        for parameter in (ET, RAIN):
            last = db.scalar(
                select(func.max(VejrDoegn.dato)).where(
                    VejrDoegn.station_id == key,
                    VejrDoegn.parameter == parameter,
                    VejrDoegn.dato.between(start, end),
                )
            )
            first = last + timedelta(days=1) if last else start
            if first > end:
                continue
            try:
                values = dmi.grid_daily_values(cell, parameter, first, end, http=http)
            except dmi.DmiError as e:
                raise vejr.WeatherError(f"DMI svarede ikke ({e}). Prøv igen senere.") from e
            stored += vejr._store(db, key, parameter, values)
    db.flush()
    return stored


# --- the balance ---


def profile(group: str | None, name: str | None) -> str:
    """The crop's water profile (antagelser.KC / ROOT_DM)."""
    n = (name or "").lower()
    if "majs" in n:
        return "majs"
    if group == "korn":
        return "vintersaed" if n.startswith("vinter") else "vaarsaed"
    if group == "olie":
        return "raps" if n.startswith("vinter") else "vaarsaed"
    if group in ("baelgsaed", "graes", "kartofler", "roer"):
        return group
    return "andet"


def kc(prof: str, day: date) -> float:
    points = [(date(day.year, m, d), c) for m, d, c in A.KC.get(prof, A.KC["andet"])]
    if day <= points[0][0]:
        return points[0][1]
    for (d0, c0), (d1, c1) in zip(points, points[1:], strict=False):
        if day <= d1:
            return round(c0 + (c1 - c0) * (day - d0).days / (d1 - d0).days, 3)
    return points[-1][1]


@dataclass
class Day:
    dato: date
    nedboer: float
    et: float  # the crop's evaporation, Kc x reference
    vanding: float
    underskud: float  # after the day
    prognose: bool = False


@dataclass
class FieldWater:
    mark_id: int
    marknr: str
    navn: str | None
    areal_ha: Decimal
    kan_vandes: bool
    vandes: bool
    afgroede: str | None
    profil: str
    kolonne: str | None
    taw_mm: float
    taerskel_mm: float
    celle: str
    dage: list = field(default_factory=list)
    vandinger: list = field(default_factory=list)
    vandet_mm: float = 0.0
    nedboer_mm: float = 0.0
    et_mm: float = 0.0
    dage_til_taerskel: int | None = None  # 0: irrigate now; None: not within HORIZON

    @property
    def maalte(self) -> list:
        return [d for d in self.dage if not d.prognose]

    @property
    def underskud_mm(self) -> float | None:
        m = self.maalte
        return m[-1].underskud if m else None

    @property
    def vand_pct(self) -> int | None:
        """The share of plant-available water left in the root zone."""
        if self.underskud_mm is None or not self.taw_mm:
            return None
        return int(round(100 * (1 - self.underskud_mm / self.taw_mm)))

    @property
    def status(self) -> str:
        if self.underskud_mm is None:
            return "ingen data"
        if self.dage_til_taerskel == 0:
            return "vand nu"
        if self.dage_til_taerskel is not None and self.dage_til_taerskel <= 3:
            return "snart"
        return "ok"


@dataclass
class Overview:
    saeson: int
    start: date
    slut: date
    marker: list
    seneste_dato: date | None
    prognose: bool  # forecast days are in the figures

    @property
    def raekkefoelge(self) -> list:
        """The fields that can be irrigated, the most urgent first."""
        fields = [f for f in self.marker if (f.kan_vandes or f.vandes) and f.dage]
        return sorted(
            fields,
            key=lambda f: (
                f.dage_til_taerskel if f.dage_til_taerskel is not None else HORIZON + 1,
                -(f.underskud_mm or 0) / (f.taw_mm or 1),
            ),
        )


def _series(db: Session, key: str, parameter: str, start: date, end: date) -> dict[date, float]:
    rows = db.execute(
        select(VejrDoegn.dato, VejrDoegn.vaerdi).where(
            VejrDoegn.station_id == key,
            VejrDoegn.parameter == parameter,
            VejrDoegn.dato.between(start, end),
        )
    ).all()
    return {d: float(v) for d, v in rows}


def given(db: Session, saeson: int) -> dict[int, list[Vanding]]:
    out: dict[int, list[Vanding]] = {}
    for v in db.scalars(
        select(Vanding)
        .where(Vanding.dato.between(date(saeson, 1, 1), date(saeson, 12, 31)))
        .order_by(Vanding.dato, Vanding.id)
    ):
        out.setdefault(v.mark_id, []).append(v)
    return out


def totals(db: Session, saeson: int) -> dict[int, float]:
    """field id -> mm irrigated in the season's year."""
    return {m: float(sum(v.mm for v in vs)) for m, vs in given(db, saeson).items()}


def balance(
    db: Session, saeson: int, today: date | None = None, forecast: list | None = None
) -> Overview:
    """Every field's balance from 1 April to the last day with data, then the forecast ahead
    (when the season is running). forecast: DMI's forecast days (dmi.ForecastDay), or None."""
    today = today or date.today()
    start, stop = window(saeson)
    end = min(stop, today - timedelta(days=1))
    names = dict(db.execute(select(Afgroede.kode, Afgroede.navn)).all())
    groups = dict(db.execute(select(Afgroede.kode, Afgroede.gruppe)).all())
    where = cells(db, saeson)
    irrigations = given(db, saeson)
    a = A.of(db)  # the farm's assumptions (V25)
    rows = db.execute(
        select(MarkVersion, Mark)
        .join(Mark, Mark.id == MarkVersion.mark_id)
        .where(MarkVersion.saeson == saeson)
        .order_by(Mark.marknr)
    ).all()
    out, latest, ahead = [], None, False
    for v, mark in rows:
        kode = kvaelstof._main_crop(db, v.id)
        facts = db.get(MarkFakta, v.id)
        col = kvaelstof.column(facts.dominerende_jb if facts else None)
        prof = profile(groups.get(kode), names.get(kode))
        taw = float(a.AWC_MM_PER_DM.get(col, a.AWC_UNKNOWN) * a.ROOT_DM[prof])
        fw = FieldWater(
            v.mark_id, mark.marknr, mark.navn, Decimal(str(v.areal_ha or 0)), mark.kan_vandes,
            v.vandes, names.get(kode), prof, col, taw, round(taw * a.IRRIGATION_THRESHOLD, 1),
            where[v.mark_id], vandinger=irrigations.get(v.mark_id, []),
        )  # fmt: skip
        out.append(fw)
        key = store_key(fw.celle)
        et = _series(db, key, ET, start, end) if start <= end else {}
        rain = _series(db, key, RAIN, start, end) if start <= end else {}
        days = sorted(set(et) & set(rain))
        if not days:
            continue
        water = {}
        for g in fw.vandinger:
            water[g.dato] = water.get(g.dato, 0.0) + float(g.mm)
        deficit, d = 0.0, start
        while d <= days[-1]:
            e = round(kc(prof, d) * et.get(d, 0.0), 2)
            p, i = rain.get(d, 0.0), water.get(d, 0.0)
            deficit = min(max(deficit + e - p - i, 0.0), taw)
            fw.dage.append(Day(d, p, e, i, round(deficit, 1)))
            fw.nedboer_mm += p
            fw.et_mm += e
            fw.vandet_mm += i
            d += timedelta(days=1)
        latest = max(latest or days[-1], days[-1])
        # ahead: only while the season runs and the data is recent
        last = days[-1]
        if deficit >= fw.taerskel_mm:
            fw.dage_til_taerskel = 0
        if last < stop and (today - last).days <= 4:
            recent = [x for x in fw.dage[-a.FORECAST_ET_DAYS :]]
            ref = sum(et.get(x.dato, 0.0) for x in recent) / len(recent)
            rain_ahead = {f.dato: f.nedboer_mm for f in (forecast or [])}
            for n in range(1, HORIZON + 1):
                d = last + timedelta(days=n)
                if d > stop:
                    break
                e = round(kc(prof, d) * ref, 2)
                p = rain_ahead.get(d, 0.0)
                deficit = min(max(deficit + e - p, 0.0), taw)
                fw.dage.append(Day(d, p, e, 0.0, round(deficit, 1), prognose=True))
                ahead = True
                if fw.dage_til_taerskel is None and deficit >= fw.taerskel_mm:
                    fw.dage_til_taerskel = n
        fw.nedboer_mm, fw.et_mm = round(fw.nedboer_mm, 1), round(fw.et_mm, 1)
    return Overview(saeson, start, stop, out, latest, ahead)


# --- registering irrigation ---


def add(db: Session, mark_id: int, dato: date, mm: str, note: str | None) -> Vanding:
    try:
        amount = Decimal(str(mm).replace(",", "."))
    except InvalidOperation as e:
        raise WaterError("Skriv vandmængden som et tal i mm.") from e
    if not amount.is_finite() or not 0 < amount <= 200:
        raise WaterError("Vandmængden skal være over 0 og højst 200 mm.")
    if db.get(Mark, mark_id) is None:
        raise WaterError("Marken findes ikke.")
    if dato > date.today():
        raise WaterError("Datoen ligger i fremtiden.")
    row = Vanding(mark_id=mark_id, dato=dato, mm=amount, note=(note or "").strip()[:200] or None)
    db.add(row)
    db.flush()
    return row


def delete(db: Session, vanding_id: int) -> Vanding:
    row = db.get(Vanding, vanding_id)
    if row is None:
        raise WaterError("Vandingen findes ikke.")
    db.delete(row)
    db.flush()
    return row


# --- the graph (server-drawn SVG: the CSP allows no inline style or script) ---

W, H, RAIN_H = 640, 150, 36
MONTH = ("jan", "feb", "mar", "apr", "maj", "jun", "jul", "aug", "sep", "okt", "nov", "dec")


def chart(fw: FieldWater, start: date, stop: date) -> dict | None:
    """Plant-available water left (mm) through the season, the threshold, rain and irrigation."""
    if not fw.dage or not fw.taw_mm:
        return None
    span = (stop - start).days or 1

    def x(d: date) -> float:
        return round(40 + (W - 50) * (d - start).days / span, 1)

    def y(deficit: float) -> float:
        return round(10 + (H - 20) * deficit / fw.taw_mm, 1)

    measured = [d for d in fw.dage if not d.prognose]
    ahead = [d for d in fw.dage if d.prognose]
    line = " ".join(f"{x(d.dato)},{y(d.underskud)}" for d in measured)
    future = " ".join(f"{x(d.dato)},{y(d.underskud)}" for d in measured[-1:] + ahead)
    bars = []
    for d in fw.dage:
        for mm, kind in ((d.nedboer, "regn"), (d.vanding, "vanding")):
            if mm > 0.2:
                h = round(min(mm, 30) / 30 * RAIN_H, 1)
                bars.append({"x": x(d.dato) - 1, "y": H + 8 + RAIN_H - h, "h": h, "kind": kind})
    ticks = []
    m = date(start.year, start.month, 1)
    while m <= stop:
        if m >= start:
            ticks.append({"x": x(m), "label": MONTH[m.month - 1]})
        m = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
    return {
        "w": W,
        "h": H + RAIN_H + 24,
        "line": line,
        "future": future if ahead else "",
        "top": y(0),
        "bottom": y(fw.taw_mm),
        "threshold": y(fw.taerskel_mm),
        "bars": bars,
        "ticks": ticks,
        "base": H + 8 + RAIN_H,
        "taw": int(fw.taw_mm),
        "half": int(fw.taw_mm - fw.taerskel_mm),
    }
