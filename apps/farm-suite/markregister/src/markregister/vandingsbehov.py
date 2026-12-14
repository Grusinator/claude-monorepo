"""Irrigation norm and its cost (P16, PO 2026-12-14): the water is not typed in, it follows the
weather. How much a crop needs in a normal season is worked out from DMI's past seasons:

    the daily water balance of vanding.py (Kc x Makkink's evaporation - rain, within the root
    zone's plant-available water TAW = mm/dm of the soil x root depth of the crop)
    run on each of the last IRRIGATION_YEARS seasons (1 April - 30 September) for the field's
    10 km grid cell, giving IRRIGATION_DOSE_MM each time the deficit reaches the threshold.

The norm is the mean mm and the mean number of irrigations over those seasons. So it depends on
the crop (Kc through the season, root depth), the soil (mm water per dm) and the place (the
weather of the grid cell). Without fetched history: IRRIGATION_MM, marked as assumed.

The cost of irrigating an area:

    electricity = mm x 10 m3/(mm ha) x ha x kWh/m3 x kr/kWh
                  (kWh/m3 = the irrigator's kW / its m3 an hour, else IRRIGATION_KWH_PER_M3)
    work        = irrigations x ha / the irrigator's ha an hour x its price an hour
                  (a contractor's price per ha instead; without a price: IRRIGATION_KR_PER_MM_HA)
"""

import statistics
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister import antagelser as A
from markregister import maskiner, vanding, vejr
from markregister.adapters import dmi
from markregister.models import Maskine, VejrDoegn

M3_PER_MM_HA = 10
MIN_SHARE = 0.9  # a season counts when DMI has at least this share of its days


@dataclass(frozen=True)
class Norm:
    mm: float
    gange: float  # irrigations a season
    aar: int  # past seasons used; 0: assumed (no history)
    pr_aar: tuple = ()  # (year, mm)

    @property
    def antaget(self) -> bool:
        return self.aar == 0

    @property
    def kilde(self) -> str:
        if self.antaget:
            return "antaget (DMI's vejr for tidligere år er ikke hentet)"
        first, last = self.pr_aar[0][0], self.pr_aar[-1][0]
        return f"DMI {first}–{last}, gennemsnit af {self.aar} sæsoner"

    @property
    def spaend(self) -> tuple[float, float] | None:
        if not self.pr_aar:
            return None
        values = [mm for _, mm in self.pr_aar]
        return min(values), max(values)


def years(saeson: int, a, today: date | None = None) -> list[int]:
    """The past seasons the norm is made from: the last IRRIGATION_YEARS before `saeson` whose
    irrigation season has ended."""
    today = today or date.today()
    n = int(a.IRRIGATION_YEARS)
    return [y for y in range(saeson - n, saeson) if vanding.window(y)[1] < today]


def simulate(et: dict, rain: dict, prof: str, taw: float, threshold: float, dose: float,
             start: date, stop: date) -> tuple[float, int]:  # fmt: skip
    """mm given and the number of irrigations in one season, irrigating `dose` each time the
    deficit reaches `threshold` (the same balance as vanding.balance)."""
    days = irrigation_days(et, rain, prof, taw, threshold, dose, start, stop)
    return sum(mm for _, mm in days), len(days)


def irrigation_days(et: dict, rain: dict, prof: str, taw: float, threshold: float, dose: float,
                    start: date, stop: date) -> list[tuple[date, float]]:  # fmt: skip
    """P17: the day and mm of each irrigation in one season (see `simulate`)."""
    out, deficit, d = [], 0.0, start
    while d <= stop:
        e = vanding.kc(prof, d) * et.get(d, 0.0)
        deficit = min(max(deficit + e - rain.get(d, 0.0), 0.0), taw)
        if deficit >= threshold:
            water = min(dose, deficit)
            deficit -= water
            out.append((d, water))
        d += timedelta(days=1)
    return out


def _series(db: Session, key: str, first: date, last: date) -> tuple[dict, dict]:
    rows = db.execute(
        select(VejrDoegn.parameter, VejrDoegn.dato, VejrDoegn.vaerdi).where(
            VejrDoegn.station_id == key,
            VejrDoegn.parameter.in_((vanding.ET, vanding.RAIN)),
            VejrDoegn.dato.between(first, last),
        )
    ).all()
    et, rain = {}, {}
    for p, d, v in rows:
        (et if p == vanding.ET else rain)[d] = float(v)
    return et, rain


def norm(db: Session, cell: str, prof: str, taw: float, saeson: int, a=None,
         cache: dict | None = None, today: date | None = None) -> Norm:  # fmt: skip
    """The norm for a crop profile and root zone in a grid cell (see the module)."""
    a = a or A.of(db)
    cache = cache if cache is not None else {}
    past = years(saeson, a, today)
    dose = float(a.IRRIGATION_DOSE_MM)
    if past and ("vejr", cell) not in cache:
        first, last = vanding.window(past[0])[0], vanding.window(past[-1])[1]
        cache[("vejr", cell)] = _series(db, vanding.store_key(cell), first, last)
    et, rain = cache.get(("vejr", cell), ({}, {}))
    per_year, times = [], []
    for y in past:
        start, stop = vanding.window(y)
        days = (stop - start).days + 1
        have = sum(1 for i in range(days) if start + timedelta(days=i) in et)
        if have < MIN_SHARE * days:
            continue
        mm, n = simulate(et, rain, prof, taw, taw * float(a.IRRIGATION_THRESHOLD), dose,
                         start, stop)  # fmt: skip
        per_year.append((y, round(mm)))
        times.append(n)
    if not per_year:
        mm = float(a.IRRIGATION_MM)
        return Norm(mm, round(mm / dose, 1) if dose else 0.0, 0)
    mean = sum(mm for _, mm in per_year) / len(per_year)
    return Norm(round(mean), round(sum(times) / len(times), 1), len(per_year), tuple(per_year))


def expected_days(db: Session, cell: str, prof: str, taw: float, saeson: int, n: int, a=None,
                  cache: dict | None = None, today: date | None = None) -> list[date]:  # fmt: skip
    """P17: the expected day of each of `n` irrigations in `saeson`: the k'th is the median day of
    the year of the k'th irrigation in the past seasons that had one (the norm's seasons). Empty
    without DMI's history."""
    a = a or A.of(db)
    cache = cache if cache is not None else {}
    past = years(saeson, a, today)
    if not past or not cell or n <= 0:
        return []
    if ("vejr", cell) not in cache:
        first, last = vanding.window(past[0])[0], vanding.window(past[-1])[1]
        cache[("vejr", cell)] = _series(db, vanding.store_key(cell), first, last)
    et, rain = cache[("vejr", cell)]
    dose = float(a.IRRIGATION_DOSE_MM)
    per_k: list[list[int]] = [[] for _ in range(n)]
    for y in past:
        start, stop = vanding.window(y)
        days = (stop - start).days + 1
        if sum(1 for i in range(days) if start + timedelta(days=i) in et) < MIN_SHARE * days:
            continue
        got = irrigation_days(et, rain, prof, taw, taw * float(a.IRRIGATION_THRESHOLD), dose,
                              start, stop)  # fmt: skip
        for k, (d, _) in enumerate(got[:n]):
            per_k[k].append((d - start).days)
    start = vanding.window(saeson)[0]
    out: list[date] = []
    for offsets in per_k:
        if not offsets:
            break
        day = start + timedelta(days=int(statistics.median(offsets)))
        out.append(max(day, out[-1] + timedelta(days=1)) if out else day)
    return out


def missing_history(db: Session, saeson: int, today: date | None = None) -> list[int]:
    """The past seasons (see `years`) without DMI's grid values for every field's cell."""
    a = A.of(db)
    keys = sorted({vanding.store_key(c) for c in vanding.cells(db, saeson).values()})
    out = []
    for y in years(saeson, a, today):
        start, stop = vanding.window(y)
        need = MIN_SHARE * ((stop - start).days + 1)
        for key in keys:
            count = db.scalar(
                select(func.count()).where(
                    VejrDoegn.station_id == key,
                    VejrDoegn.parameter == vanding.ET,
                    VejrDoegn.dato.between(start, stop),
                )
            )
            if count < need:
                out.append(y)
                break
    return out


def fetch_history(db: Session, saeson: int, http=None, today: date | None = None) -> int:
    """Fetch DMI's grid values (evaporation and rain) for the past seasons the norm needs, for
    every field's cell; seasons already there are skipped. Returns the values stored."""
    todo = missing_history(db, saeson, today)
    cells = sorted(set(vanding.cells(db, saeson).values()))
    if not cells:
        raise vanding.WaterError("Der er ingen marker i sæsonen.")
    stored = 0
    for y in todo:
        start, stop = vanding.window(y)
        for cell in cells:
            key = vanding.store_key(cell)
            for parameter in (vanding.ET, vanding.RAIN):
                try:
                    values = dmi.grid_daily_values(cell, parameter, start, stop, http=http)
                except dmi.DmiError as e:
                    raise vejr.WeatherError(f"DMI svarede ikke ({e}). Prøv igen senere.") from e
                stored += vejr._store(db, key, parameter, values)
    db.flush()
    return stored


# --- the cost ---


@dataclass
class Cost:
    kwh: Decimal = Decimal(0)
    el_kr: Decimal = Decimal(0)
    timer: Decimal = Decimal(0)
    arbejde_kr: Decimal = Decimal(0)
    forklaring: list = field(default_factory=list)

    @property
    def kr(self) -> Decimal:
        return self.el_kr + self.arbejde_kr


def irrigator(db: Session) -> Maskine | None:
    """The farm's first active irrigator."""
    return next((m for m in maskiner.active(db) if m.kategori == "vandingsmaskine"), None)


def _d(x) -> Decimal:
    return Decimal(str(x))


def cost(mm: float, ha, gange: float, machine: Maskine | None, a) -> Cost:
    """What irrigating `ha` with `mm` in `gange` irrigations costs (see the module)."""
    ha, mm = _d(ha), _d(mm)
    out = Cost()
    if machine is not None and machine.effekt_kw is not None and machine.vand_m3_t:
        per_m3 = _d(machine.effekt_kw) / _d(machine.vand_m3_t)
        src = f"{machine.navn}: {_n(machine.effekt_kw)} kW / {_n(machine.vand_m3_t)} m³/t"
    else:
        per_m3, src = _d(a.IRRIGATION_KWH_PER_M3), "antaget"
    m3 = mm * M3_PER_MM_HA * ha
    out.kwh = (m3 * per_m3).quantize(Decimal("1"))
    out.el_kr = (out.kwh * _d(a.ELECTRICITY_KR_PER_KWH)).quantize(Decimal("1"))
    out.forklaring.append(
        f"Strøm: {_n(mm)} mm × 10 m³ × {_n(ha, 2)} ha × {_n(per_m3, 2)} kWh/m³ ({src})"
        f" = {_n(out.kwh)} kWh × {_n(a.ELECTRICITY_KR_PER_KWH, 2)} kr/kWh = {_n(out.el_kr)} kr."
    )
    m = machine or Maskine(navn="Vandingsmaskine", kategori="vandingsmaskine")
    worked = ha * _d(gange)
    hc = maskiner.hours_and_costs(m, worked, a.DIESEL_KR_PER_L)
    out.timer = hc.timer or Decimal(0)
    priced = machine is not None and (machine.pris_kr_time or machine.maskinstation_kr_ha)
    if priced:
        out.arbejde_kr = hc.egne_kr + hc.maskinstation_kr + hc.diesel_kr
        how = (f"{_n(machine.maskinstation_kr_ha)} kr/ha (maskinstation)"
               if machine.maskinstation_kr_ha is not None
               else f"{_n(out.timer, 1)} t × {_n(machine.pris_kr_time)} kr/t")  # fmt: skip
        out.forklaring.append(
            f"Arbejde: {_n(gange, 1)} vandinger × {_n(ha, 2)} ha: {how} = {_n(out.arbejde_kr)} kr."
        )
    else:
        out.arbejde_kr = (mm * ha * _d(a.IRRIGATION_KR_PER_MM_HA)).quantize(Decimal("1"))
        out.forklaring.append(
            f"Arbejde og slid: {_n(mm)} mm × {_n(ha, 2)} ha × {_n(a.IRRIGATION_KR_PER_MM_HA)}"
            f" kr/mm/ha (antaget; vandingsmaskinen har ingen timepris) = {_n(out.arbejde_kr)} kr."
        )
    return out


def _n(x, digits: int = 0) -> str:
    from markregister.display import number

    return number(_d(x), digits)
