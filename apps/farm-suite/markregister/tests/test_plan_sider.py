"""The planning page and its JSON API."""

from datetime import date

import pytest
from shapely.geometry import LineString, mapping
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import afgroeder, inputs, marker, omraader
from markregister.models import Afgroedevalg, Aktivitet, AuditLog, Dyrkningsomraade, MarkVersion
from tests.geofixtures import X0, Y0, rect, to_wgs84
from tests.helpers import csrf_from, login

S = 2027


@pytest.fixture
def web(client, user, app_db):
    with Session(app_db) as db:
        afgroeder.import_file(db, None)
        v = marker.create_field(db, S, "3", "Mosen", rect(0, 0, 240, 600), confirm_overlap=True)
        omraader.split_field(db, v, "3", [LineString([(X0 + 120, Y0 - 1), (X0 + 120, Y0 + 601)])])
        marker.create_field(db, S, "4", None, rect(240, 0, 100, 600), confirm_overlap=True)
        inputs.create(db, inputs.parse_form("goedning", "NS 27-4", "kg", "", "27", "", ""))
        db.commit()
    login(client, user)
    client.headers.update({"x-csrf-token": csrf_from(client.get("/inputs"))})
    return client


def ids(app_db, *names):
    with Session(app_db) as db:
        return [
            db.scalar(
                select(Dyrkningsomraade.id)
                .join(MarkVersion)
                .where(MarkVersion.saeson == S, Dyrkningsomraade.navn == n)
            )
            for n in names
        ]


def test_plan_page_has_the_map_tools_and_an_empty_plan(web):
    page = web.get(f"/plan?aar={S}")
    assert page.status_code == 200 and 'id="plankort"' in page.text
    for word in (
        "Afgrøde",
        "Jordbearbejdning",
        "Gødning",
        "Sprøjtning",
        "Høst",
        "Del område",
        "Saml til én mark",
    ):
        assert word in page.text
    assert "Intet planlagt endnu" in page.text and "NS 27-4" in page.text
    assert "Planlæg 2027" in web.get(f"/bedrift?aar={S}").text


def test_plan_page_without_fields_goes_to_the_overview(client, user):
    login(client, user)
    assert client.get("/plan").status_code == 303


def test_crop_work_list_and_delete(web, app_db):
    a3a, a4 = ids(app_db, "3a", "4")
    r = web.post(
        f"/api/plan/{S}/afgroede", json={"omraader": [a3a, a4], "kode": "1", "sort": "Laureate"}
    )
    assert r.status_code == 200 and r.json()["omraader"] == ["3a", "4"]
    with Session(app_db) as db:
        assert (
            db.scalar(select(Afgroedevalg.sort).where(Afgroedevalg.omraade_id == a3a)) == "Laureate"
        )
    with Session(app_db) as db:
        ns = db.scalar(select(inputs.Input.id))
    r = web.post(
        f"/api/plan/{S}/arbejde",
        json={
            "omraader": [a3a, a4],
            "type": "goedskning",
            "dato": "2027-04-01",
            "input_id": ns,
            "dosis": "300",
        },
    )
    assert r.status_code == 200 and r.json()["antal"] == 2
    r = web.post(
        f"/api/plan/{S}/arbejde", json={"omraader": [a4], "type": "hoest", "dato": "2027-08-15"}
    )
    assert r.status_code == 200
    page = web.get(f"/plan?aar={S}")
    assert (
        "01.04.2027" in page.text and "15.08.2027" in page.text and "NS 27-4 300 kg/ha" in page.text
    )
    with Session(app_db) as db:
        task = db.scalar(select(Aktivitet).where(Aktivitet.type == "hoest"))
        assert task.status == "planlagt" and task.dato == date(2027, 8, 15)
    assert web.post(f"/api/plan/arbejde/{task.id}/slet").status_code == 200
    assert "15.08.2027" not in web.get(f"/plan?aar={S}").text
    with Session(app_db) as db:
        handlings = set(db.scalars(select(AuditLog.handling)))
    assert {"plan_afgroede", "plan_arbejde", "plan_slettet"} <= handlings


def test_work_errors_are_explained(web, app_db):
    (a4,) = ids(app_db, "4")
    bad = [
        ({"omraader": [a4], "type": "hoest"}, "dato"),
        ({"omraader": [], "type": "hoest", "dato": "2027-08-01"}, "område"),
        ({"omraader": [a4], "type": "jordbearbejdning", "dato": "2027-03-01"}, "redskab"),
        ({"omraader": [a4], "type": "goedskning", "dato": "2027-03-01"}, "Vælg hvad"),
        (
            {"omraader": [a4], "type": "jordbearbejdning", "dato": "2027-03-01", "dybde_cm": "dyb"},
            "tal",
        ),
    ]
    for body, word in bad:
        r = web.post(f"/api/plan/{S}/arbejde", json=body)
        assert r.status_code == 422 and word in r.json()["detail"], (body, r.text)


def test_split_preview_save_then_join(web, app_db):
    (a3a,) = ids(app_db, "3a")
    line = mapping(to_wgs84(LineString([(X0 - 1, Y0 + 300), (X0 + 121, Y0 + 300)])))
    preview = web.post(f"/api/plan/{S}/del", json={"omraade": a3a, "linjer": [line]})
    assert preview.status_code == 200 and not preview.json()["gemt"]
    assert sorted(o["navn"] for o in preview.json()["omraader"]) == ["3aa", "3ab"]
    saved = web.post(f"/api/plan/{S}/del", json={"omraade": a3a, "linjer": [line], "gem": True})
    assert saved.json()["gemt"]
    a, b = ids(app_db, "3aa", "3ab")
    assert web.post(f"/api/plan/{S}/saml-omraader", json={"omraader": [a, b]}).status_code == 200
    (back,) = [i for i in ids(app_db, "3aa", "3ab") if i]
    (a4,) = ids(app_db, "4")
    joined = web.post(f"/api/plan/{S}/saml-marker", json={"omraader": [back, a4]})
    assert joined.status_code == 200 and joined.json()["mark"] in ("3", "4")
    wrong = web.post(f"/api/plan/{S}/saml-omraader", json={"omraader": [back]})
    assert wrong.status_code == 422


def test_plan_api_needs_the_csrf_token(web, app_db):
    del web.headers["x-csrf-token"]
    (a4,) = ids(app_db, "4")
    assert web.post(f"/api/plan/{S}/arbejde", json={"omraader": [a4]}).status_code == 403
