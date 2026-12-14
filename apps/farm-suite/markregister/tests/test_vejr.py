"""Weather (V5): stations, daily values from DMI (a fake DMI here), season sums and the forecast."""

from datetime import date, timedelta

import httpx
import pytest
from pyproj import Transformer
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister import marker, vejr
from markregister.adapters import dmi
from markregister.models import Bedrift, VejrDoegn
from tests.geofixtures import X0, Y0, rect
from tests.helpers import csrf_from, login

VALUES = {"acc_precip": 2.0, "mean_temp": 8.0, "min_temp": 3.0, "max_temp_w_date": 12.0}
FORECAST = [
    ("2026-12-05T06:00:00Z", 274.15, 0.0),
    ("2026-12-05T18:00:00Z", 279.15, 1.5),
    ("2026-12-06T06:00:00Z", 272.15, 4.0),
]


class FakeDmi:
    """A rain gauge (05269) close to the fields, a synop (06104, also temperature) further away and
    another gauge far off; 2 mm and 8 °C every day."""

    def __init__(self):
        self.asked = []
        to_wgs = Transformer.from_crs(25832, 4326, always_xy=True)
        self.lon, self.lat = to_wgs.transform(X0 + 50, Y0 + 50)

    def _station(self, sid: str, dlon: float, dlat: float) -> dict:
        return {
            "geometry": {"coordinates": [self.lon + dlon, self.lat + dlat]},
            "properties": {"stationId": sid, "name": sid, "validTo": None},
        }

    def handler(self, request: httpx.Request) -> httpx.Response:
        p = dict(request.url.params)
        path = request.url.path
        if path.endswith("/station/items"):
            feats = [
                self._station("06104", 0.15, -0.08),
                self._station("05269", -0.05, 0.02),
                self._station("05202", 0.3, 0.12),
            ]
            return httpx.Response(200, json={"features": feats})
        if path.endswith("/stationValue/items") and "stationId" not in p:
            pairs = [
                ("05269", "acc_precip"),
                ("06104", "acc_precip"),
                ("06104", "mean_temp"),
                ("05202", "acc_precip"),
            ]
            feats = [{"properties": {"stationId": s, "parameterId": k}} for s, k in pairs]
            return httpx.Response(200, json={"features": feats})
        if path.endswith("/stationValue/items"):
            self.asked.append((p["stationId"], p["parameterId"], p["datetime"]))
            start, end = (date.fromisoformat(x[:10]) for x in p["datetime"].split("/"))
            feats, d = [], start
            while d <= end:
                day = f"{d.isoformat()}T00:00:00.001000+01:00"
                feats.append({"properties": {"from": day, "value": VALUES[p["parameterId"]]}})
                d += timedelta(days=1)
            off = int(p.get("offset", 0))
            return httpx.Response(200, json={"features": feats[off : off + int(p["limit"])]})
        if "forecastedr" in path:
            feats = [
                {"properties": {"step": s, "temperature-2m": t, "total-precipitation": a}}
                for s, t, a in FORECAST
            ]
            return httpx.Response(200, json={"features": feats})
        return httpx.Response(404)

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self.handler))


@pytest.fixture
def fake(monkeypatch):
    f = FakeDmi()
    monkeypatch.setattr(dmi, "client", f.client)
    vejr._cache.clear()
    return f


@pytest.fixture
def farm(db):
    marker.create_field(db, 2026, "1", "Mosen", rect(0, 0, 100, 100), confirm_overlap=True)
    return db.scalar(select(Bedrift))


def test_the_nearest_stations_with_rain_and_temperature(db, farm, fake):
    rain, temp = vejr.choose_stations(db, farm)
    assert (rain.station_id, temp.station_id) == (
        "05269",
        "06104",
    )  # gauge for rain, synop for temp
    assert (farm.vejr_station_nedboer, farm.vejr_station_temp) == ("05269", "06104")


def test_fetch_from_the_start_then_only_what_is_new_and_season_sums(db, farm, fake, monkeypatch):
    monkeypatch.setattr(vejr, "FIRST_DAY", date(2024, 1, 1))  # a short archive keeps it quick
    n = vejr.refresh(db, farm, today=date(2026, 4, 1))
    days = (date(2026, 3, 31) - date(2024, 1, 1)).days + 1
    assert n == days * 4  # rain + three temperature values a day
    fake.asked.clear()
    assert vejr.refresh(db, farm, today=date(2026, 4, 3)) == 2 * 4
    assert all(a[2].startswith("2026-04-01") for a in fake.asked)  # only the missing days
    s = vejr.season(db, farm, 2026)
    jan = s.maaneder[0]
    assert (jan.nedboer, jan.nedboer_normal, jan.temp, jan.temp_normal) == (62.0, 62.0, 8.0, 8.0)
    assert s.maaneder[4].nedboer is None  # May 2026 is not here yet
    assert s.vinter_nedboer == 2.0 * 182 and s.vinter_normal == 2.0 * 182  # winter 2024-25
    assert s.temperatursum == 8 * 92 and s.aar_med_data == 2
    assert db.scalar(select(func.count()).select_from(VejrDoegn)) == (days + 2) * 4


def test_forecast_in_degrees_and_mm_per_day(db, farm, fake):
    days = vejr.forecast(db)
    assert [(d.dato, d.temp_min, d.temp_max, d.nedboer_mm) for d in days] == [
        (date(2026, 12, 5), 1.0, 6.0, 1.5),
        (date(2026, 12, 6), -1.0, -1.0, 2.5),
    ]


def test_weather_page_fetch_and_forecast(client, user, app_db, fake, monkeypatch):
    monkeypatch.setattr(vejr, "FIRST_DAY", date.today() - timedelta(days=40))
    with Session(app_db) as db:
        marker.create_field(db, 2026, "1", "Mosen", rect(0, 0, 100, 100), confirm_overlap=True)
        db.commit()
    login(client, user)
    page = client.get("/bedrift/vejr?saeson=2026")
    assert page.status_code == 200 and "Ingen vejrdata endnu" in page.text
    r = client.post("/bedrift/vejr/hent", data={"csrf_token": csrf_from(page)})
    assert r.status_code == 303 and "fejl" not in r.headers["location"]
    page = client.get(f"/bedrift/vejr?saeson={date.today().year}").text
    assert "05269" in page and "Måned for måned" in page
    day = client.get("/api/vejr/prognose").json()["dage"][0]
    assert day == {"dato": "2026-12-05", "min": 1.0, "max": 6.0, "mm": 1.5}
    assert 'id="vejrprognose"' in client.get("/drift?aar=2026").text
