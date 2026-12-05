"""DMI's open data (no key): climate stations, daily station and grid values, the point forecast.

See decisions/004. The forecast service answers 429 when busy: callers get None and try later.
"""

import math
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import httpx

CLIMATE = "https://opendataapi.dmi.dk/v2/climateData/collections"
FORECAST = "https://opendataapi.dmi.dk/v1/forecastedr/collections/harmonie_dini_sf/position"
PAGE = 10000


class DmiError(RuntimeError):
    pass


def client() -> httpx.Client:
    return httpx.Client(timeout=90, headers={"User-Agent": "markregister"})


@dataclass
class Station:
    station_id: str
    navn: str
    lon: float
    lat: float
    parametre: set
    km: float


def _km(lon1, lat1, lon2, lat2) -> float:
    x = math.radians(lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2))
    y = math.radians(lat2 - lat1)
    return 6371 * math.hypot(x, y)


def stations_near(lon: float, lat: float, http: httpx.Client | None = None) -> list[Station]:
    """Climate stations within about 40 km that reported daily values lately, nearest first."""
    http = http or client()
    box = f"{lon - 0.6},{lat - 0.35},{lon + 0.6},{lat + 0.35}"
    day = (date.today() - timedelta(days=10)).isoformat()
    vals = http.get(f"{CLIMATE}/stationValue/items", params={
        "bbox": box, "timeResolution": "day", "limit": 5000,
        "datetime": f"{day}T00:00:00Z/{day}T23:59:59Z",
    })  # fmt: skip
    if vals.status_code != 200:
        raise DmiError(f"DMI svarer {vals.status_code}")
    params: dict[str, set] = {}
    for f in vals.json().get("features", []):
        p = f["properties"]
        params.setdefault(p["stationId"], set()).add(p["parameterId"])
    st = http.get(f"{CLIMATE}/station/items", params={"bbox": box, "limit": 1000})
    if st.status_code != 200:
        raise DmiError(f"DMI svarer {st.status_code}")
    found: dict[str, Station] = {}
    for f in st.json().get("features", []):
        p = f["properties"]
        sid = p.get("stationId")
        if sid not in params or p.get("validTo"):
            continue  # no recent values, or an old position of the station
        slon, slat = f["geometry"]["coordinates"][:2]
        found[sid] = Station(
            sid, p.get("name") or sid, slon, slat, params[sid], _km(lon, lat, slon, slat)
        )
    return sorted(found.values(), key=lambda s: s.km)


def daily_values(
    station_id: str, parameter: str, start: date, end: date, http: httpx.Client | None = None
) -> dict[date, float]:
    """One parameter's daily values for a station (local dates), all pages."""
    http = http or client()
    out: dict[date, float] = {}
    offset = 0
    while True:
        r = http.get(f"{CLIMATE}/stationValue/items", params={
            "stationId": station_id, "parameterId": parameter, "timeResolution": "day",
            "datetime": f"{start.isoformat()}T00:00:00Z/{end.isoformat()}T23:59:59Z",
            "limit": PAGE, "offset": offset,
        })  # fmt: skip
        if r.status_code != 200:
            raise DmiError(f"DMI svarer {r.status_code}")
        feats = r.json().get("features", [])
        for f in feats:
            p = f["properties"]
            if p.get("value") is None or p.get("validity") is False:
                continue
            out[datetime.fromisoformat(p["from"]).date()] = float(p["value"])
        if len(feats) < PAGE:
            return out
        offset += PAGE


def grid_daily_values(
    cell_id: str, parameter: str, start: date, end: date, http: httpx.Client | None = None
) -> dict[date, float]:
    """One parameter's daily values for a 10 km grid cell (e.g. "10km_626_53"), all pages.
    DMI interpolates the stations to the grid; Makkink's reference evaporation is only here."""
    http = http or client()
    out: dict[date, float] = {}
    offset = 0
    while True:
        r = http.get(f"{CLIMATE}/10kmGridValue/items", params={
            "cellId": cell_id, "parameterId": parameter, "timeResolution": "day",
            "datetime": f"{start.isoformat()}T00:00:00Z/{end.isoformat()}T23:59:59Z",
            "limit": PAGE, "offset": offset,
        })  # fmt: skip
        if r.status_code != 200:
            raise DmiError(f"DMI svarer {r.status_code}")
        feats = r.json().get("features", [])
        for f in feats:
            p = f["properties"]
            if p.get("value") is None:
                continue
            out[datetime.fromisoformat(p["from"]).date()] = float(p["value"])
        if len(feats) < PAGE:
            return out
        offset += PAGE


@dataclass
class ForecastDay:
    dato: date
    temp_min: float
    temp_max: float
    nedboer_mm: float


def forecast(lon: float, lat: float, http: httpx.Client | None = None) -> list[ForecastDay] | None:
    """The next days from DMI's HARMONIE model at the point; None when DMI is busy or down."""
    http = http or client()
    try:
        r = http.get(FORECAST, params={
            "coords": f"POINT({lon} {lat})", "f": "GeoJSON",
            "parameter-name": "temperature-2m,total-precipitation",
        })  # fmt: skip
    except httpx.HTTPError:
        return None
    if r.status_code != 200:
        return None
    days: dict[date, dict] = {}
    last_acc = 0.0
    for f in sorted(r.json().get("features", []), key=lambda f: f["properties"]["step"]):
        p = f["properties"]
        t = datetime.fromisoformat(p["step"].replace("Z", "+00:00")).astimezone(_DK)
        temp = float(p["temperature-2m"]) - 273.15
        acc = float(p.get("total-precipitation") or 0)
        d = days.setdefault(t.date(), {"min": temp, "max": temp, "mm": 0.0})
        d["min"], d["max"] = min(d["min"], temp), max(d["max"], temp)
        d["mm"] += max(0.0, acc - last_acc)  # accumulated since the model's start
        last_acc = acc
    return [
        ForecastDay(k, round(v["min"], 1), round(v["max"], 1), round(v["mm"], 1))
        for k, v in sorted(days.items())
    ]


try:
    from zoneinfo import ZoneInfo

    _DK = ZoneInfo("Europe/Copenhagen")
except Exception:  # noqa: BLE001  (no tz database: UTC is close enough for daily sums)
    _DK = UTC
