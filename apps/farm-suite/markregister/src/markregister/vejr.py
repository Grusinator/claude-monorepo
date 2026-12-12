"""Weather (V5): DMI's daily values for the farm, kept locally, summed per month and season, and the
forecast for the next days.

Precipitation comes from the nearest station that measures it (often a rain gauge a few km away),
temperature from the nearest full weather station. Values are stored per station, day and parameter
(vejr_doegn), shared by all farms; new parameters need no new table. A farm's stations are chosen
once (bedrift.vejr_station_*). The normal is the mean of the other complete years in the store.
"""

import time
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from markregister.adapters import dmi
from markregister.models import Bedrift, MarkVersion, VejrDoegn

FIRST_DAY = date(2000, 1, 1)
PRECIP = ("acc_precip",)
TEMP = ("mean_temp", "min_temp", "max_temp_w_date")
MONTHS = ("jan", "feb", "mar", "apr", "maj", "jun", "jul", "aug", "sep", "okt", "nov", "dec")


class WeatherError(RuntimeError):
    pass


def farm_point(db: Session) -> tuple[float, float] | None:
    """The middle of the farm's fields (lon, lat), from the latest season."""
    latest = db.scalar(select(func.max(MarkVersion.saeson)))
    if latest is None:
        return None
    wkt = db.scalar(
        select(func.ST_AsText(func.ST_Transform(func.ST_Centroid(func.ST_Collect(
            MarkVersion.geometri)), 4326)))
        .where(MarkVersion.saeson == latest)
    )  # fmt: skip
    if not wkt:
        return None
    lon, lat = wkt.removeprefix("POINT(").removesuffix(")").split()
    return float(lon), float(lat)


def choose_stations(db: Session, farm: Bedrift, http=None) -> tuple[dmi.Station, dmi.Station]:
    point = farm_point(db)
    if point is None:
        raise WeatherError("Bedriften har ingen marker endnu, så vejret kan ikke findes.")
    stations = dmi.stations_near(*point, http=http)
    rain = next((s for s in stations if "acc_precip" in s.parametre), None)
    temp = next((s for s in stations if "mean_temp" in s.parametre), None)
    if rain is None or temp is None:
        raise WeatherError("DMI har ingen station med nedbør og temperatur i nærheden.")
    farm.vejr_station_nedboer, farm.vejr_station_temp = rain.station_id, temp.station_id
    db.flush()
    return rain, temp


def _store(db: Session, station: str, parameter: str, values: dict[date, float]) -> int:
    rows = [
        {
            "station_id": station,
            "dato": d,
            "parameter": parameter,
            "vaerdi": Decimal(str(round(v, 2))),
        }
        for d, v in values.items()
    ]
    for i in range(0, len(rows), 2000):
        stmt = insert(VejrDoegn).values(rows[i : i + 2000])
        db.execute(
            stmt.on_conflict_do_update(
                index_elements=["station_id", "dato", "parameter"],
                set_={"vaerdi": stmt.excluded.vaerdi, "hentet": func.now()},
            )
        )
    return len(rows)


def refresh(db: Session, farm: Bedrift, http=None, today: date | None = None) -> int:
    """Fetch what is missing up to yesterday (from 2000 the first time). Returns values stored."""
    if not farm.vejr_station_nedboer or not farm.vejr_station_temp:
        choose_stations(db, farm, http)
    end = (today or date.today()) - timedelta(days=1)
    stored = 0
    for station, params in ((farm.vejr_station_nedboer, PRECIP), (farm.vejr_station_temp, TEMP)):
        for parameter in params:
            last = db.scalar(
                select(func.max(VejrDoegn.dato)).where(
                    VejrDoegn.station_id == station, VejrDoegn.parameter == parameter
                )
            )
            start = (last + timedelta(days=1)) if last else FIRST_DAY
            if start > end:
                continue
            try:
                values = dmi.daily_values(station, parameter, start, end, http=http)
            except dmi.DmiError as e:
                raise WeatherError(f"DMI svarede ikke ({e}). Prøv igen senere.") from e
            stored += _store(db, station, parameter, values)
    db.flush()
    return stored


@dataclass
class Month:
    navn: str
    nedboer: float | None
    nedboer_normal: float | None
    temp: float | None
    temp_normal: float | None


@dataclass
class Season:
    aar: int
    maaneder: list[Month]
    nedboer_aar: float | None
    vinter_nedboer: float | None  # October the year before to March: drives leaching
    vinter_normal: float | None
    temperatursum: float | None  # sum of daily mean temperatures above 0 °C, 1 Jan to date
    seneste_dato: date | None
    aar_med_data: int


def _series(db: Session, station: str | None, parameter: str) -> dict[date, float]:
    if not station:
        return {}
    rows = db.execute(
        select(VejrDoegn.dato, VejrDoegn.vaerdi).where(
            VejrDoegn.station_id == station, VejrDoegn.parameter == parameter
        )
    ).all()
    return {d: float(v) for d, v in rows}


def _mean(xs: list[float]) -> float | None:
    return round(sum(xs) / len(xs), 1) if xs else None


def season(db: Session, farm: Bedrift, year: int) -> Season:
    rain = _series(db, farm.vejr_station_nedboer, "acc_precip")
    temp = _series(db, farm.vejr_station_temp, "mean_temp")
    years = sorted({d.year for d in rain})
    complete = [y for y in years if sum(1 for d in rain if d.year == y) >= 360]

    def month_sum(series, y, m):
        vals = [v for d, v in series.items() if d.year == y and d.month == m]
        return round(sum(vals), 1) if vals else None

    def month_mean(series, y, m):
        return _mean([v for d, v in series.items() if d.year == y and d.month == m])

    months = []
    for m in range(1, 13):
        others = [y for y in complete if y != year]
        normals_rain = [s for y in others if (s := month_sum(rain, y, m)) is not None]
        normals_temp = [s for y in others if (s := month_mean(temp, y, m)) is not None]
        months.append(
            Month(MONTHS[m - 1], month_sum(rain, year, m), _mean(normals_rain),
                  month_mean(temp, year, m), _mean(normals_temp))
        )  # fmt: skip

    def winter(y):
        vals = [v for d, v in rain.items() if date(y - 1, 10, 1) <= d <= date(y, 3, 31)]
        days = (date(y, 3, 31) - date(y - 1, 10, 1)).days + 1
        return round(sum(vals), 1) if len(vals) >= days - 5 else None

    winters = [w for y in complete if y != year and (w := winter(y)) is not None]
    in_year = [v for d, v in rain.items() if d.year == year]
    tsum = [v for d, v in temp.items() if d.year == year and v > 0]
    return Season(
        aar=year,
        maaneder=months,
        nedboer_aar=round(sum(in_year), 1) if in_year else None,
        vinter_nedboer=winter(year),
        vinter_normal=_mean(winters),
        temperatursum=round(sum(tsum)) if tsum else None,
        seneste_dato=max(rain) if rain else None,
        aar_med_data=len(complete),
    )


_cache: dict[tuple, tuple[float, list]] = {}
CACHE_S = 3 * 3600


def forecast(db: Session, http=None) -> list[dmi.ForecastDay] | None:
    """DMI's forecast for the farm, kept 3 hours (DMI refuses when busy); None if unavailable."""
    point = farm_point(db)
    if point is None:
        return None
    key = (round(point[0], 2), round(point[1], 2))
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_S:
        return hit[1]
    days = dmi.forecast(*point, http=http)
    if days is not None:
        _cache[key] = (time.monotonic(), days)
        return days
    return hit[1] if hit else None
