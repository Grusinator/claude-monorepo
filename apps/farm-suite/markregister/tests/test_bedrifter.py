"""Several farms (F1): each farm sees only its own data, also when guessing ids, and the database
keeps them apart even without the application's help (row-level security, migration 0017)."""

from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from markregister import afgroeder, bedrifter, goedning, inputs, marker, maskiner, plan, spor
from markregister.db import use_farm
from markregister.models import AuditLog, Bedrift, Dyrkningsomraade, Maskine
from tests.geofixtures import rect
from tests.helpers import csrf_from, login
from tests.test_drift import points

S = 2026


def client():
    from markregister.main import app

    return TestClient(app, base_url="https://testserver", follow_redirects=False)


def fill(app_engine, farm_id: int, name: str, x0: float) -> dict:
    """One farm's data, made as the app makes it: in the app role, in that farm."""
    with Session(app_engine) as db:
        use_farm(db, farm_id)
        v = marker.create_field(
            db, S, "1", f"{name} mark", rect(x0, 0, 100, 400), confirm_overlap=True
        )
        area = db.scalar(
            select(Dyrkningsomraade.id).where(Dyrkningsomraade.mark_version_id == v.id)
        )
        tool = maskiner.create(db, maskiner.parse_form(f"{name}-plov", "plov", "1,2", "22"))
        fert = inputs.create(
            db, inputs.parse_form("goedning", f"{name}-NS", "kg", "", "27", "", "")
        )
        goedning.register(db, fert.id, date(2026, 2, 1), "koeb", Decimal(1000), None, None)
        (task,) = plan.plan_work(
            db,
            S,
            [area],
            plan.PlannedWork("jordbearbejdning", date(2026, 4, 1), redskab_id=tool.id),
            None,
        )
        track = spor.add_points(db, f"{name}-spor-uuid", points([(x0 + 10, 0), (x0 + 10, 50)]))
        db.commit()
        return {
            "area": area,
            "tool": tool.id,
            "task": task.id,
            "track": track.klient_uuid,
            "fert": fert.id,
        }


@pytest.fixture
def farms(app_db, app_engine, make_user):
    with Session(app_db) as db:
        afgroeder.import_file(db, None)
        a, b = Bedrift(navn="Agård"), Bedrift(navn="Bgård")
        db.add_all([a, b])
        db.commit()
        ids = {"A": a.id, "B": b.id}
    data = {"A": fill(app_engine, ids["A"], "A", 0), "B": fill(app_engine, ids["B"], "B", 5000)}
    ua = make_user("Anna", "anna@example.com")
    ub = make_user("Bo", "bo@example.com")
    with Session(app_db) as db:
        bedrifter.join(db, ua.id, ids["A"])
        bedrifter.join(db, ub.id, ids["B"])
        db.commit()
    return {"ids": ids, "data": data, "users": {"A": ua, "B": ub}}


def as_user(user):
    c = client()
    login(c, user)
    c.headers.update({"x-csrf-token": csrf_from(c.get("/maskiner"))})
    return c


def test_each_farm_sees_only_its_own_data(farms):
    a = as_user(farms["users"]["A"])
    for url, mine, theirs in (
        (f"/plan?aar={S}", "A-plov", "B-plov"),
        ("/maskiner", "A-plov", "B-plov"),
        ("/goedning", "A-NS", "B-NS"),
        (f"/drift?aar={S}", "A-plov", "B-plov"),
    ):
        page = a.get(url).text
        assert mine in page and theirs not in page, url
    ids = {f["id"] for f in a.get(f"/api/omraader?saeson={S}").json()["features"]}
    assert ids == {farms["data"]["A"]["area"]}


def test_another_farms_ids_are_not_found(farms, app_db):
    a = as_user(farms["users"]["A"])
    theirs = farms["data"]["B"]
    assert a.get(f"/api/plan/arbejde/{theirs['task']}").status_code == 404
    r = a.post(
        f"/api/plan/{S}/arbejde",
        json={"omraader": [theirs["area"]], "type": "andet", "dato": "2026-04-01"},
    )
    assert r.status_code == 422
    assert a.get(f"/maskiner?ret={theirs['tool']}").status_code == 404
    csrf = a.headers["x-csrf-token"]
    assert a.post(f"/maskiner/{theirs['tool']}/fjern", data={"csrf_token": csrf}).status_code == 404
    assert a.post(f"/api/spor/{theirs['track']}/kasser").status_code == 422
    # the same track id sent by A is A's own track: B's track is untouched
    r = a.post(
        f"/api/spor/{theirs['track']}/punkter",
        json={"punkter": points([(0, 0), (0, 10)], start=100)},
    )
    assert r.status_code == 200, r.text
    with Session(app_db) as db:
        rows = db.execute(
            text(
                "SELECT s.bedrift_id, count(p.*) FROM spor s JOIN spor_punkt p ON p.spor_id = s.id "
                "WHERE s.klient_uuid = :u GROUP BY s.bedrift_id ORDER BY s.bedrift_id"
            ),
            {"u": theirs["track"]},
        ).all()
    assert [tuple(r) for r in rows] == [(farms["ids"]["A"], 6), (farms["ids"]["B"], 26)]


def test_the_database_keeps_farms_apart_without_the_app(farms, app_engine):
    """As the app role, with only the active farm set: every table with the farm's data shows
    that farm's rows, and a new row lands in the active farm."""
    a, b = farms["ids"]["A"], farms["ids"]["B"]
    tables = (
        "mark", "mark_version", "dyrkningsomraade", "aktivitet", "aktivitet_omraade",
        "aktivitet_jordbearbejdning", "maskine", "input", "lagerpost", "spor", "spor_punkt",
    )  # fmt: skip
    with app_engine.connect() as conn:
        everything = {t: conn.execute(text(f"SELECT count(*) FROM {t}")).scalar() for t in tables}
        conn.execute(text("SELECT set_config('app.bedrift_id', :b, false)"), {"b": str(a)})
        mine = {t: conn.execute(text(f"SELECT count(*) FROM {t}")).scalar() for t in tables}
        assert conn.execute(text("SELECT count(*) FROM bedrift")).scalar() == 1
        for t in tables:
            assert 0 < mine[t] < everything[t], t
        conn.execute(text("SELECT set_config('app.bedrift_id', :b, false)"), {"b": str(b)})
        new = conn.execute(
            text(
                "INSERT INTO maskine (navn, kategori, aktiv) VALUES ('Ny', 'harve', true) "
                "RETURNING bedrift_id"
            )
        ).scalar()
        assert new == b
        conn.rollback()
        conn.execute(text("SELECT set_config('app.bedrift_id', '', false)"))


def test_switching_farm_and_a_read_only_consultant(farms, app_db):
    ua = farms["users"]["A"]
    with Session(app_db) as db:
        bedrifter.join(db, ua.id, farms["ids"]["B"], "konsulent")
        db.commit()
    a = as_user(ua)
    page = a.get("/maskiner").text
    assert 'action="/bedrift/skift"' in page and "Agård" in page and "Bgård" in page
    csrf = a.headers["x-csrf-token"]
    r = a.post("/bedrift/skift", data={"csrf_token": csrf, "bedrift_id": str(farms["ids"]["B"])})
    assert r.status_code == 303, r.text
    page = a.get("/maskiner").text
    assert "B-plov" in page and "A-plov" not in page
    r = a.post("/maskiner", data={"csrf_token": csrf, "navn": "X", "kategori": "plov"})
    assert r.status_code == 403  # a consultant reads only
    r = a.post("/bedrift/skift", data={"csrf_token": csrf, "bedrift_id": "999999"})
    assert r.status_code == 403
    with Session(app_db) as db:
        audit = db.scalar(select(AuditLog).where(AuditLog.handling == "bedrift_skiftet"))
        assert audit.bedrift_id == farms["ids"]["B"]


def test_with_several_farms_a_user_without_a_farm_gets_no_access(farms, make_user):
    stranger = make_user("Ukendt", "ukendt@example.com")
    c = client()
    login(c, stranger)
    assert c.get("/maskiner").status_code == 403


def test_a_single_farm_installation_works_as_before(app_db, make_user):
    """One farm: a user without a membership joins it (as before several farms existed)."""
    with Session(app_db) as db:
        db.add(Bedrift(navn="Eneste gård"))
        db.commit()
    c = client()
    login(c, make_user())
    assert c.get("/maskiner").status_code == 200
    with Session(app_db) as db:
        assert db.scalar(text("SELECT count(*) FROM bruger_bedrift")) == 1
        assert db.scalar(select(Maskine)) is None
