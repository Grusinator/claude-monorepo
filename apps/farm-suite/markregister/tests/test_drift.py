"""Drift: GPS tracks from the phone, covered surface with the working width, carrying out planned
work with a track."""

from datetime import UTC, date, datetime, timedelta

import pytest
from pyproj import Transformer
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from markregister import afgroeder, marker, maskiner, plan, spor
from markregister.models import (
    Aktivitet,
    AktivitetOmraade,
    AktivitetSpor,
    AuditLog,
    Dyrkningsomraade,
    MarkVersion,
    Spor,
    SporPunkt,
)
from tests.geofixtures import X0, Y0, rect
from tests.helpers import csrf_from, login

S = 2026
T0 = datetime(2026, 4, 2, 8, 0, tzinfo=UTC)
WGS = Transformer.from_crs(25832, 4326, always_xy=True)


def points(path, start=0, step_m=2.0, acc=4.0, t0=T0):
    """GPS points every second along a path of (x, y) in metres from the test origin."""
    out, nr = [], start
    for (x1, y1), (x2, y2) in zip(path, path[1:], strict=False):
        dist = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        steps = max(1, int(dist // step_m))
        for i in range(steps):
            x, y = x1 + (x2 - x1) * i / steps, y1 + (y2 - y1) * i / steps
            lon, lat = WGS.transform(X0 + x, Y0 + y)
            out.append({"nr": nr, "t": (t0 + timedelta(seconds=nr)).isoformat(), "lat": lat,
                        "lon": lon, "v": step_m * 3.6, "acc": acc})  # fmt: skip
            nr += 1
    lon, lat = WGS.transform(X0 + path[-1][0], Y0 + path[-1][1])
    out.append({"nr": nr, "t": (t0 + timedelta(seconds=nr)).isoformat(), "lat": lat, "lon": lon,
                "v": step_m * 3.6, "acc": acc})  # fmt: skip
    return out


# 4 lanes, 20 m apart, over a field 80 x 600 m, turning outside it
LANES = [(10, -5), (10, 605), (30, 605), (30, -5), (50, -5), (50, 605), (70, 605), (70, -5)]


def test_points_are_stored_once_and_the_line_is_kept(db):
    batch = points([(10, 0), (10, 100)])
    track = spor.add_points(db, "telefon-uuid-1", batch)
    spor.add_points(db, "telefon-uuid-1", batch)  # sent again after a network error
    assert db.scalar(select(func.count()).select_from(SporPunkt)) == len(batch) == 51
    assert track.start == T0 and track.slut == T0 + timedelta(seconds=50)
    r = spor.finish(db, track)
    assert round(r.km, 2) == 0.1 and track.linje is not None
    with pytest.raises(spor.TrackError, match="afsluttet"):
        spor.add_points(db, "telefon-uuid-1", batch)
    with pytest.raises(spor.TrackError, match="kunne ikke læses"):
        spor.add_points(db, "telefon-uuid-2", [{"nr": 0, "lat": "x"}])
    db.flush()
    with pytest.raises(DBAPIError, match="ændres ikke"):
        with db.begin_nested():
            db.execute(text("UPDATE spor_punkt SET noejagtighed_m = 1"))


def test_coverage_is_the_line_buffered_with_the_width(db):
    one_lane = [spor.Fix(i, T0 + timedelta(seconds=i), 0, i * 2.0, 7.2, 4) for i in range(301)]
    cover, r = spor.coverage(one_lane, 10)
    assert round(cover.area) == 6000 and r.used == 301  # 600 m x 10 m, flat ends
    assert r.koerselstid_s == 300 and r.arbejdstid_s == 300
    # inaccurate points are left out; a gap of more than a minute breaks the line
    noisy = [*one_lane[:100], *[spor.Fix(i, T0 + timedelta(seconds=i), 50, i * 2.0, 7.2, 40)
                                for i in range(100, 150)]]  # fmt: skip
    cover, r = spor.coverage(noisy, 10)
    assert round(cover.area) == 1980 and r.used == 100
    gap = [*one_lane[:50], *[spor.Fix(f.nr, f.tid + timedelta(minutes=5), f.x, f.y, 7.2, 4)
                             for f in one_lane[60:110]]]  # fmt: skip
    cover, r = spor.coverage(gap, 10)
    assert len(r.lines) == 2 and round(cover.area) == 1960
    with pytest.raises(spor.TrackError, match="mellem 0,1 og 60"):
        spor.coverage(one_lane, 0)


@pytest.fixture
def web(client, user, app_db):
    with Session(app_db) as db:
        afgroeder.import_file(db, None)
        marker.create_field(db, S, "3", "Mosen", rect(0, 0, 80, 600), confirm_overlap=True)
        harrow = maskiner.create(db, maskiner.parse_form("Harve 20 m", "harve", "20", "8"))
        area = db.scalar(
            select(Dyrkningsomraade.id)
            .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
            .where(MarkVersion.saeson == S)
        )
        (task,) = plan.plan_work(
            db,
            S,
            [area],
            plan.PlannedWork("jordbearbejdning", date(2026, 4, 1), redskab_id=harrow.id),
            None,
        )
        db.commit()
        client.task = task.id
    login(client, user)
    client.headers.update({"x-csrf-token": csrf_from(client.get("/drift"))})
    return client


def test_drift_page_lists_planned_work_with_the_machine_width(web):
    page = web.get(f"/drift?aar={S}").text
    assert f'href="/drift?aar={S}" aria-current="page"' in page and "Klar til at køre" in page
    assert f'data-start="{web.task}"' in page and 'data-bredde="20.0"' in page
    assert '/static/drift.js"' in page


def test_carry_out_planned_work_with_a_track(web, app_db):
    uuid = "a1b2c3d4-track"
    pts = points(LANES)
    for i in range(0, len(pts), 500):  # as the phone sends them
        r = web.post(
            f"/api/spor/{uuid}/punkter",
            json={"aktivitet_id": web.task, "punkter": pts[i : i + 500]},
        )
        assert r.status_code == 200, r.text
    r = web.post(f"/api/drift/arbejde/{web.task}/daekning", json={"spor": uuid})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["bredde"] == 20.0 and d["areal_ha"] == 4.8 and d["udenfor_ha"] > 0
    assert d["flade"]["type"] in ("Polygon", "MultiPolygon") and d["km"] > 2.4
    narrow = web.post(
        f"/api/drift/arbejde/{web.task}/daekning", json={"spor": uuid, "bredde": "10"}
    ).json()
    assert narrow["areal_ha"] == 2.4  # half the width: half the field
    r = web.post(f"/api/drift/arbejde/{web.task}/udfoer", json={"spor": uuid, "dato": "2026-04-02"})
    assert r.status_code == 200, r.text
    with Session(app_db) as db:
        a = db.get(Aktivitet, web.task)
        assert (a.status, a.flade_kilde, a.dato) == ("udfoert", "spor", date(2026, 4, 2))
        ha = db.scalar(
            select(AktivitetOmraade.areal_ha).where(AktivitetOmraade.aktivitet_id == a.id)
        )
        assert float(ha) == pytest.approx(4.8, abs=0.01)
        link = db.get(AktivitetSpor, a.id)
        assert float(link.arbejdsbredde_m) == 20 and link.koerselstid_s > 1000
        assert db.scalar(select(Spor.afsluttet).where(Spor.klient_uuid == uuid)) is not None
        assert db.scalar(select(AuditLog).where(AuditLog.handling == "arbejde_udfoert"))
    # the track behind done work is kept, and the link is frozen
    assert web.post(f"/api/spor/{uuid}/kasser").status_code == 422
    with Session(app_db) as db, pytest.raises(DBAPIError, match="ny version"):
        db.execute(text("DELETE FROM aktivitet_spor"))
    assert "GPS-spor" in web.get(f"/plan?aar={S}").text
    assert web.get(f"/api/plan/arbejde/{web.task}").json()["spor"]["type"] == "MultiLineString"


def test_a_track_elsewhere_is_refused_and_can_be_discarded(web, app_db):
    uuid = "elsewhere-track"
    far = points([(1000, 0), (1000, 300)])
    assert web.post(f"/api/spor/{uuid}/punkter", json={"punkter": far}).status_code == 200
    r = web.post(f"/api/drift/arbejde/{web.task}/udfoer", json={"spor": uuid, "bredde": "6"})
    assert r.status_code == 422 and "ligger ikke i opgavens områder" in r.json()["detail"]
    with Session(app_db) as db:
        assert db.get(Aktivitet, web.task).status == "planlagt"
    assert web.post(f"/api/spor/{uuid}/kasser").status_code == 200
    with Session(app_db) as db:
        assert db.scalar(select(func.count()).select_from(SporPunkt)) == 0


def test_drift_page_works_offline(web, client):
    """The page carries each task's outline, and the service worker keeps the Drift page and its
    files (network first) and deletes the copy at the login page."""
    import html
    import json

    page = web.get(f"/drift?aar={S}").text
    raw = page.split('data-opgaver="', 1)[1].split('"', 1)[0]
    shapes = json.loads(html.unescape(raw))
    assert shapes[str(web.task)]["type"] in ("Polygon", "MultiPolygon")
    assert 'id="venter"' in page and 'id="offline"' in page
    sw = client.get("/sw.js")
    assert sw.status_code == 200 and "no-cache" in sw.headers["cache-control"]
    assert 'url.pathname === "/drift"' in sw.text and "/static/drift.js" in sw.text
    assert "resp.redirected" in sw.text  # a login page is never kept as the Drift page
    app_js = client.get("/static/app.js").text
    assert 'caches.delete("markregister-drift-v1")' in app_js


def test_the_machine_chosen_in_the_field_gives_the_width(web, app_db):
    """The card offers machines for the kind of work, the planned one chosen; another machine
    chosen in the field gives its (fixed) width and is stored on the done pass."""
    with Session(app_db) as db:
        narrow = maskiner.create(db, maskiner.parse_form("Harve 10 m", "harve", "10", "8"))
        maskiner.create(db, maskiner.parse_form("Gødningsspreder 24 m", "goedningsspreder", "24"))
        db.commit()
        narrow_id = narrow.id
    page = web.get(f"/drift?aar={S}").text
    assert f'data-maskine-for="{web.task}"' in page
    assert "Harve 20 m · 20 m</option>" in page and "selected>Harve 20 m" in page.replace("\n", "")
    assert "Gødningsspreder" not in page  # not a machine for tillage
    uuid = "machine-in-the-field"
    assert web.post(f"/api/spor/{uuid}/punkter", json={"punkter": points(LANES)}).status_code == 200
    d = web.post(
        f"/api/drift/arbejde/{web.task}/daekning", json={"spor": uuid, "redskab_id": narrow_id}
    ).json()
    assert (d["bredde"], d["areal_ha"]) == (10.0, 2.4)
    r = web.post(
        f"/api/drift/arbejde/{web.task}/udfoer",
        json={"spor": uuid, "redskab_id": narrow_id, "dato": "2026-04-02"},
    )
    assert r.status_code == 200, r.text
    with Session(app_db) as db:
        a = db.get(Aktivitet, web.task)
        assert (
            a.redskab_id == narrow_id and float(db.get(AktivitetSpor, a.id).arbejdsbredde_m) == 10
        )


def test_drift_log_with_filters(web, app_db):
    """U4: Drift lists the season's done work, newest first, filtered on field and work."""
    uuid = "log-track"
    assert web.post(f"/api/spor/{uuid}/punkter", json={"punkter": points(LANES)}).status_code == 200
    r = web.post(f"/api/drift/arbejde/{web.task}/udfoer", json={"spor": uuid, "dato": "2026-04-02"})
    assert r.status_code == 200, r.text
    page = web.get(f"/drift?aar={S}").text
    assert "Driftslog 2026" in page and "02.04.2026" in page and "Vis spor" in page
    assert f"vis={web.task}" in page
    assert 'href="/log"' not in page  # no Log tab in the menu
    with Session(app_db) as db:
        mark_id = db.get(Aktivitet, web.task).mark_id
    assert "02.04.2026" in web.get(f"/drift?aar={S}&mark={mark_id}").text
    assert "02.04.2026" not in web.get(f"/drift?aar={S}&arbejde=hoest").text
    assert "vis" in web.get("/static/plan.js").text  # Plan opens ?vis=<id>


def test_a_partly_driven_pass_leaves_the_rest_as_planned_work(web, app_db):
    """D6 / D3 AC3: half the field driven; the other half becomes a new planned pass."""
    uuid = "a1b2c3d4-half"
    web.post(
        f"/api/spor/{uuid}/punkter", json={"aktivitet_id": web.task, "punkter": points(LANES[:4])}
    )
    r = web.post(f"/api/drift/arbejde/{web.task}/udfoer", json={"spor": uuid, "dato": "2026-04-02"})
    assert r.status_code == 200, r.text
    assert r.json()["areal_ha"] == 2.4 and r.json()["rest_ha"] == 2.4
    with Session(app_db) as db:
        rest = db.scalar(select(Aktivitet).where(Aktivitet.rest_af_id == web.task))
        assert rest.status == "planlagt" and rest.type == "jordbearbejdning"
        assert rest.redskab_id == db.get(Aktivitet, web.task).redskab_id
        ha = db.scalar(
            select(AktivitetOmraade.areal_ha).where(AktivitetOmraade.aktivitet_id == rest.id)
        )
        assert float(ha) == pytest.approx(2.4, abs=0.01)
    # the rest is ready to drive in Drift
    page = web.get(f"/drift?aar={S}").text
    assert page.count("data-start=") == 1
