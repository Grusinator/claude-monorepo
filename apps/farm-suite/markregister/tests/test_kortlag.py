"""U9a: layers on the overview map, switched on and off (PO 2026-12-09): N retention and the 2027
discharge limits from SGAV (white to blue, the value on a click), the hillshade from Datafordeler
(the key stays on the server), the season's driven tracks and live positions from Drift."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import kortfarver, kortlag, marker, spor
from markregister.adapters import datafordeler, sgav
from markregister.models import Spor
from tests.geofixtures import X0, Y0, rect
from tests.helpers import login
from tests.test_drift import points

S = 2026


def sgav_answer(props_list):
    feats = [
        {
            "type": "Feature",
            "properties": p,
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[X0, Y0], [X0 + 100, Y0], [X0 + 100, Y0 + 100], [X0, Y0]]],
            },
        }
        for p in props_list
    ]
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"type": "FeatureCollection", "features": feats})

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


@pytest.fixture
def field(db):
    marker.create_field(db, S, "1", "Mosen", rect(0, 0, 100, 100), confirm_overlap=True)
    db.flush()


def test_retention_and_limits_are_coloured_white_to_blue_with_their_value(db, field):
    http, seen = sgav_answer([{"RetTot": 62.0}, {"RetTot": None}])
    fc = kortlag.regulation(db, "retention", http)
    assert seen[0].url.params["typeNames"] == sgav.RETENTION_LAYER
    (lon, lat) = fc["features"][0]["geometry"]["coordinates"][0][0]
    assert 8 < lon < 13 and 54 < lat < 58  # WGS 84 for the map
    assert fc["features"][0]["properties"] == {"farve": kortfarver.blue(0.62), "tekst": "62 %"}
    assert fc["features"][1]["properties"] == {"farve": None, "tekst": "ingen data"}
    assert (fc["enhed"], fc["lo"], fc["hi"]) == ("%", 0, 100)

    http, seen = sgav_answer([{"Udledgr": 45.0}])
    fc = kortlag.regulation(db, "udledning", http)
    assert seen[0].url.params["typeNames"] == sgav.LIMIT_LAYER
    assert fc["features"][0]["properties"] == {
        "farve": kortfarver.blue(45 / 150),
        "tekst": "45 kg N/ha",
    }


def test_a_regulation_layer_that_cannot_be_fetched_says_so(db, field):
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    with pytest.raises(kortlag.LayerError, match="kunne ikke hentes"):
        kortlag.regulation(db, "retention", http)
    with pytest.raises(kortlag.LayerError):
        kortlag.regulation(db, "hemmelig", http)


def test_without_fields_there_is_nothing_to_fetch(db):
    http, seen = sgav_answer([{"RetTot": 62.0}])
    assert kortlag.regulation(db, "retention", http)["features"] == [] and seen == []


def test_the_hillshade_tile_asks_datafordeler_for_the_tiles_box():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, content=b"\x89PNG", headers={"content-type": "image/png"})

    http = httpx.Client(transport=httpx.MockTransport(handler))
    tile = datafordeler.hillshade_tile(1, 0, 0, "noeglen", http)
    p = seen[0].url.params
    assert tile.content == b"\x89PNG" and tile.media_type == "image/png"
    assert (p["layers"], p["crs"], p["width"], p["format"]) == (
        "dhm_terraen_skyggekort",
        "EPSG:3857",
        "256",
        "image/png",
    )
    half = 20037508.342789244
    minx, miny, maxx, maxy = map(float, p["bbox"].split(","))
    assert (minx, miny, maxx, maxy) == pytest.approx((-half, 0, 0, half))
    assert p["apikey"] == "noeglen"
    with pytest.raises(ValueError):
        datafordeler.hillshade_tile(1, 2, 0, "noeglen", http)


def track(db, uuid, t0, finished, user_id=None):
    t = spor.add_points(db, uuid, points([(10, 10), (10, 60)], t0=t0), bruger_id=user_id)
    if finished:
        spor.finish(db, t)
    db.flush()
    return t


def test_the_seasons_driven_tracks(db, field):
    track(db, "spor-i-aar-1", datetime(S, 4, 2, 8, tzinfo=UTC), finished=True)
    track(db, "spor-sidste-aar", datetime(S - 1, 4, 2, 8, tzinfo=UTC), finished=True)
    fc = kortlag.tracks(db, S)
    assert len(fc["features"]) == 1
    f = fc["features"][0]
    assert f["geometry"]["type"] == "MultiLineString" and f["properties"]["dato"] == f"{S}-04-02"


def test_live_positions_of_recordings_under_way(db, field):
    from markregister import users
    from markregister.models import Bruger

    users.create_user(db, "Bo", "bo@example.com", "Rug og havre 2027!")
    db.flush()
    driver = db.scalar(select(Bruger).where(Bruger.email == "bo@example.com"))
    now = datetime(S, 4, 2, 12, tzinfo=UTC)
    track(db, "spor-nu-1234", now - timedelta(seconds=120), finished=False, user_id=driver.id)
    track(db, "spor-tavs-1234", now - timedelta(minutes=10), finished=False)
    track(db, "spor-slut-1234", now - timedelta(seconds=120), finished=True)
    track(db, "spor-gammel-1234", now - timedelta(hours=13), finished=False)
    live = kortlag.live(db, now=now)
    assert [p["navn"] for p in live] == ["Bo", "ukendt"]
    fresh, quiet = live
    assert fresh["gammel"] is False and quiet["gammel"] is True
    assert 8 < fresh["lon"] < 13 and 54 < fresh["lat"] < 58
    assert fresh["tid"].endswith("+00:00") or fresh["tid"].endswith("Z")


# --- pages -------------------------------------------------------------------------------------


@pytest.fixture
def web(client, user, app_db, monkeypatch):
    with Session(app_db) as db:
        marker.create_field(db, S, "1", "Mosen", rect(0, 0, 100, 100), confirm_overlap=True)
        db.commit()
    login(client, user)
    return client


def test_the_layers_are_offered_and_served(web, monkeypatch):
    page = web.get(f"/bedrift?aar={S}").text
    assert 'data-lag="' in page
    for name in ("Kvælstofretention", "Udledningsgrænser 2027", "Kørte spor", "Live position"):
        assert name in page
    monkeypatch.setattr(
        sgav, "layer_in_bbox", lambda layer, box, http=None: [({"RetTot": 50.0}, rect(0, 0, 9, 9))]
    )
    r = web.get(f"/api/kort/lag/retention?saeson={S}")
    assert r.status_code == 200 and r.json()["features"][0]["properties"]["tekst"] == "50 %"
    assert web.get(f"/api/kort/lag/spor?saeson={S}").json()["features"] == []
    assert web.get("/api/kort/live").json() == {"positioner": []}
    assert web.get(f"/api/kort/lag/x?saeson={S}").status_code == 404

    def down(layer, box, http=None):
        raise sgav.SgavError("Landbrugsstyrelsens kortserver svarer ikke (ConnectError).")

    monkeypatch.setattr(sgav, "layer_in_bbox", down)
    r = web.get(f"/api/kort/lag/udledning?saeson={S}")
    assert r.status_code == 502 and "kunne ikke hentes" in r.json()["detail"]


def test_the_hillshade_needs_the_key(web, monkeypatch):
    from markregister.config import get_settings

    monkeypatch.setattr(get_settings(), "datafordeler_api_key", "")
    assert web.get("/kort/skygge/1/0/0").status_code == 404
    page = web.get(f"/bedrift?aar={S}").text
    assert "Hældning" not in page or "kræver Datafordelerens nøgle" in page

    monkeypatch.setattr(get_settings(), "datafordeler_api_key", "noeglen")
    monkeypatch.setattr(
        datafordeler,
        "hillshade_tile",
        lambda z, x, y, key, http=None: datafordeler.Tile(b"\x89PNG", "image/png"),
    )
    r = web.get("/kort/skygge/1/0/0")
    assert r.status_code == 200 and r.content == b"\x89PNG"
    assert "noeglen" not in web.get(f"/bedrift?aar={S}").text


def test_live_positions_are_served_to_the_farm(web, app_db, user):
    with Session(app_db) as db:
        now = datetime.now(UTC)
        track(db, "spor-egen-1234", now - timedelta(seconds=20), finished=False, user_id=user.id)
        db.commit()
        other = db.scalar(select(Spor).where(Spor.klient_uuid == "spor-egen-1234"))
        assert other is not None
    live = web.get("/api/kort/live").json()["positioner"]
    assert [p["navn"] for p in live] == [user.navn]


# --- in a browser ------------------------------------------------------------------------------

from tests.test_kortfarver import Y  # noqa: E402
from tests.test_kortfarver import live as live_page  # noqa: E402, F401 - the fixture
from tests.test_soegeliste import browser  # noqa: E402, F401 - the fixture


def test_switch_retention_and_live_positions_on_and_off(live_page, app_db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(
        sgav,
        "layer_in_bbox",
        lambda layer, box, http=None: [({"RetTot": 70.0}, rect(-50, -50, 300, 600))],
    )
    with Session(app_db) as db:
        pts = points([(10, 10), (10, 30)], t0=datetime.now(UTC))
        t = spor.add_points(db, "spor-live-1234", pts)
        db.commit()
        assert t.afsluttet is None
    page = live_page
    page.goto(f"/bedrift?aar={Y}")
    page.wait_for_selector("#oversigtskort .leaflet-control-layers", state="attached")
    page.hover("#oversigtskort .leaflet-control-layers")
    page.get_by_role("checkbox", name="Kvælstofretention").check()
    want = kortfarver.blue(0.7)
    page.wait_for_selector(f"#oversigtskort path[fill='{want}']", state="attached")
    assert "Kvælstofretention" in page.inner_text("#lagforklaring")
    page.get_by_role("checkbox", name="Kvælstofretention").uncheck()
    assert page.locator(f"#oversigtskort path[fill='{want}']").count() == 0
    assert page.inner_text("#lagforklaring") == ""
    page.get_by_role("checkbox", name="Live position").check()
    page.wait_for_selector("#oversigtskort path.liveposition", state="attached")
    assert "ukendt" in page.inner_text("#oversigtskort")
    page.get_by_role("checkbox", name="Live position").uncheck()
    assert page.locator("#oversigtskort path.liveposition").count() == 0
    assert page.errors == []


# --- hollows ("bluespots"), worked out from the terrain model (PO 2026-12-09) -------------------


def pit_dem(bbox, http=None):
    """A slope with a 0.8 m deep pit in the middle; 10 m cells."""
    import numpy as np

    minx, miny, maxx, maxy = bbox
    w, h = int((maxx - minx) // 10), int((maxy - miny) // 10)
    dem = np.add.outer(np.arange(h) * 0.01, np.arange(w) * 0.01) + 20.0
    dem[h // 2 - 2 : h // 2 + 2, w // 2 - 2 : w // 2 + 2] -= 0.8
    return dem, 10.0


def test_hollows_are_where_water_would_stand_deeper_than_20_cm(db, field, monkeypatch):
    import io

    import numpy as np
    from PIL import Image

    from markregister import terraen

    calls = []
    monkeypatch.setattr(terraen, "fetch_dem", lambda b, http=None: calls.append(b) or pit_dem(b))
    kortlag.HOLLOW_CACHE.clear()
    h = kortlag.hollows(db)
    (s, w), (n, e) = h["bounds"]
    assert s < n and w < e and (h["enhed"], h["lo"], h["hi"]) == ("m", 0, 1)
    img = np.asarray(Image.open(io.BytesIO(kortlag.hollows_png(db))).convert("RGBA"))
    rows, cols = img.shape[:2]
    assert img[rows // 2, cols // 2][3] > 0  # the pit
    assert img[2, 2][3] == 0 and img[rows - 3, cols - 3][3] == 0  # the slope drains
    kortlag.hollows(db)
    assert len(calls) == 1  # worked out once, then kept


def test_no_fields_no_hollows(db):
    kortlag.HOLLOW_CACHE.clear()
    assert kortlag.hollows(db) is None


def test_the_hollows_layer_on_the_page(web, monkeypatch):
    from markregister import terraen
    from markregister.config import get_settings

    monkeypatch.setattr(get_settings(), "datafordeler_api_key", "noeglen")
    monkeypatch.setattr(terraen, "fetch_dem", lambda b, http=None: pit_dem(b))
    kortlag.HOLLOW_CACHE.clear()
    assert "Lavninger (bluespots)" in web.get(f"/bedrift?aar={S}").text
    r = web.get("/api/kort/lag/lavninger")
    assert r.status_code == 200 and r.json()["billede"] == "/kort/lavninger.png"
    png = web.get("/kort/lavninger.png")
    assert png.status_code == 200 and png.content[:4] == b"\x89PNG"

    def down(b, http=None):
        raise terraen.TerrainError("Højdemodellen svarede 503.")

    monkeypatch.setattr(terraen, "fetch_dem", down)
    kortlag.HOLLOW_CACHE.clear()
    r = web.get("/api/kort/lag/lavninger")
    assert r.status_code == 502 and "kunne ikke" in r.json()["detail"]


def test_switch_the_hollows_on_and_off(live_page, monkeypatch):  # noqa: F811
    from markregister import terraen
    from markregister.config import get_settings

    monkeypatch.setattr(get_settings(), "datafordeler_api_key", "noeglen")
    monkeypatch.setattr(terraen, "fetch_dem", lambda b, http=None: pit_dem(b))
    monkeypatch.setattr(
        datafordeler,
        "orthophoto_tile",
        lambda z, x, y, key, http=None: datafordeler.Tile(b"", "image/png"),
    )
    monkeypatch.setattr(
        datafordeler,
        "hillshade_tile",
        lambda z, x, y, key, http=None: datafordeler.Tile(b"", "image/png"),
    )
    kortlag.HOLLOW_CACHE.clear()
    page = live_page
    page.goto(f"/bedrift?aar={Y}")
    page.wait_for_selector("#oversigtskort .leaflet-control-layers", state="attached")
    page.hover("#oversigtskort .leaflet-control-layers")
    page.get_by_role("checkbox", name="Lavninger (bluespots)").check()
    page.wait_for_selector("#oversigtskort img.lavninger", state="attached")
    assert "1 m" in page.inner_text("#lagforklaring")
    page.get_by_role("checkbox", name="Lavninger (bluespots)").uncheck()
    assert page.locator("#oversigtskort img.lavninger").count() == 0
    assert page.errors == []
