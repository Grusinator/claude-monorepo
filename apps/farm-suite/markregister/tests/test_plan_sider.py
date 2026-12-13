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
                .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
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
    ):
        assert word in page.text
    # PO 2026-12-13 (UI approved): areas are split and joined on Dyrkningsområder
    assert f'href="/bedrift/tegn?saeson={S}"' in page.text and "Saml til én mark" not in page.text
    assert "Intet planlagt endnu" in page.text and "NS 27-4" in page.text
    assert 'href="/plan/bord">Sæsonplan</a>' in web.get(f"/bedrift?aar={S}").text  # the menu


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


def test_edit_carry_out_correct_and_cancel(web, app_db):
    (a4,) = ids(app_db, "4")
    with Session(app_db) as db:
        ns = db.scalar(select(inputs.Input.id))
    web.post(
        f"/api/plan/{S}/arbejde",
        json={
            "omraader": [a4],
            "type": "goedskning",
            "dato": "2027-04-01",
            "input_id": ns,
            "dosis": "300",
        },
    )
    with Session(app_db) as db:
        task = db.scalar(select(Aktivitet.id))
    page = web.get(f"/plan?aar={S}")
    assert f'data-udfoer="{task}"' in page.text and f'data-ret="{task}"' in page.text
    details = web.get(f"/api/plan/arbejde/{task}").json()
    assert details["status"] == "planlagt" and details["doser"][0]["dosis"] == 300.0

    r = web.post(
        f"/api/plan/arbejde/{task}/ret", json={"dato": "2027-04-05", "doser": {str(ns): "250"}}
    )
    assert r.status_code == 200 and r.json() == {"id": task, "ny_version": False}

    future = web.post(f"/api/plan/arbejde/{task}/udfoer", json={"dato": "2099-01-01"})
    assert future.status_code == 422 and "fremtiden" in future.json()["detail"]
    today = date.today().isoformat()
    r = web.post(
        f"/api/plan/arbejde/{task}/udfoer", json={"dato": today, "doser": {str(ns): "260"}}
    )
    assert r.status_code == 200
    page = web.get(f"/plan?aar={S}")
    assert "Intet planlagt endnu" in page.text and f'data-rettelse="{task}"' in page.text

    r = web.post(
        f"/api/plan/arbejde/{task}/ret",
        json={"dato": today, "doser": {str(ns): "240"}, "grund": "vejet"},
    )
    assert r.status_code == 200 and r.json()["ny_version"]
    new = r.json()["id"]
    assert "rettet · 2 versioner" in web.get(f"/plan?aar={S}").text
    assert len(web.get(f"/api/plan/arbejde/{new}").json()["versioner"]) == 2
    old = web.post(f"/api/plan/arbejde/{task}/ret", json={"dato": today, "doser": {str(ns): "1"}})
    assert old.status_code == 422 and "nyere version" in old.json()["detail"]

    assert web.post(f"/api/plan/arbejde/{new}/annuller", json={"grund": ""}).status_code == 422
    assert (
        web.post(f"/api/plan/arbejde/{new}/annuller", json={"grund": "forkert mark"}).status_code
        == 200
    )
    page = web.get(f"/plan?aar={S}")
    assert "annulleret" in page.text and "Annulleret: forkert mark" in page.text
    with Session(app_db) as db:
        handlings = list(db.scalars(select(AuditLog.handling).order_by(AuditLog.id)))
        rettet = db.scalar(select(AuditLog).where(AuditLog.handling == "arbejde_rettet"))
    for h in ("plan_rettet", "arbejde_udfoert", "arbejde_rettet", "arbejde_annulleret"):
        assert h in handlings
    assert rettet.foer["aktivitet"] == task and rettet.efter["aktivitet"] == new


def test_one_form_per_kind_of_work(web):
    page = web.get(f"/plan?aar={S}").text
    for t in (
        "jordbearbejdning",
        "goedskning",
        "kalkning",
        "sproejtning",
        "saaning",
        "hoest",
        "andet",
    ):
        assert f'id="form-{t}"' in page, t
    assert (
        'name="vand_l_ha"' in page
        and 'name="maengde_t"' in page
        and 'name="udsaed_maengde"' in page
    )


def test_slices_and_a_pass_on_a_part_registered_as_done(web, app_db):
    from markregister.models import AktivitetGoedning

    (a3a,) = ids(app_db, "3a")  # 120 x 600 m = 7.2 ha
    whole = web.post(f"/api/plan/{S}/udsnit", json={"omraader": [a3a], "linjer": []}).json()[
        "stykker"
    ]
    assert len(whole) == 1 and whole[0]["areal_ha"] == 7.2
    line = mapping(to_wgs84(LineString([(X0 - 1, Y0 + 300), (X0 + 121, Y0 + 300)])))
    cut = web.post(f"/api/plan/{S}/udsnit", json={"omraader": [a3a], "linjer": [line]}).json()[
        "stykker"
    ]
    assert sorted(p["areal_ha"] for p in cut) == [3.6, 3.6]
    with Session(app_db) as db:
        ns = db.scalar(select(inputs.Input.id))
    r = web.post(
        f"/api/plan/{S}/arbejde",
        json={
            "omraader": [a3a],
            "type": "goedskning",
            "status": "udfoert",
            "dato": date.today().isoformat(),
            "input_id": ns,
            "dosis": "300",
            "dele": [cut[0]["geometry"]],
        },
    )
    assert r.status_code == 200, r.text
    page = web.get(f"/plan?aar={S}").text
    assert "kun en del" in page and "3,60 ha" in page
    with Session(app_db) as db:
        task = db.scalar(select(Aktivitet))
        assert task.status == "udfoert" and task.flade_kilde == "tegnet"
        assert float(db.get(AktivitetGoedning, task.id).n_kg_ha) == 81.0
    details = web.get(f"/api/plan/arbejde/{task.id}").json()
    assert (
        details["del_af_omraade"]
        and details["omraade_ids"] == [a3a]
        and details["flade"]["type"] == "MultiPolygon"
    )


def test_details_of_each_kind_are_saved(web, app_db):
    (a4,) = ids(app_db, "4")
    with Session(app_db) as db:
        seed = inputs.create(db, inputs.parse_form("froe", "Vårbyg", "kg")).id
        db.commit()
    for body in (
        {
            "type": "jordbearbejdning",
            "detaljer": {"redskab": "Plov", "dybde_cm": "22", "vender_jord": True},
        },
        {
            "type": "saaning",
            "input_id": seed,
            "dosis": "180",
            "detaljer": {
                "afgroede_kode": "1",
                "sort": "Laureate",
                "udsaed_maengde": "180",
                "udsaed_enhed": "kg/ha",
            },
        },
        {"type": "hoest", "detaljer": {"maengde_t": "36,5", "vand_pct": "16", "metode": "skoen"}},
    ):
        r = web.post(
            f"/api/plan/{S}/arbejde", json={"omraader": [a4], "dato": "2027-05-01", **body}
        )
        assert r.status_code == 200, (body, r.text)
    page = web.get(f"/plan?aar={S}").text
    assert "Plov, 22 cm" in page and "sort Laureate" in page and "36,5 t" in page
