"""Fertiliser types, stock and amounts (per ha, in total, kg N per ha)."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import afgroeder, aktiviteter, goedning, inputs, marker, plan
from markregister.models import (
    AktivitetInput,
    AuditLog,
    Dyrkningsomraade,
    Input,
    Lagerpost,
    MarkVersion,
)
from tests.geofixtures import rect
from tests.helpers import csrf_from, login

S = 2026


def fertiliser(db, navn, type_="goedning", enhed="kg", n="", p="", k="", s="", udnyttelse=""):
    n, p, k, s = goedning.form_values(type_, n, p, k, s)
    return inputs.create(db, inputs.parse_form(type_, navn, enhed, "", n, p, k, s, udnyttelse))


@pytest.fixture
def farm(db):
    afgroeder.import_file(db, None)
    marker.create_field(db, S, "3", "Mosen", rect(0, 0, 80, 600), confirm_overlap=True)  # 4.8 ha
    marker.create_field(db, S, "4", "Engen", rect(80, 0, 100, 600), confirm_overlap=True)  # 6 ha
    return db


def area(db, name):
    return db.scalar(
        select(Dyrkningsomraade)
        .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
        .where(MarkVersion.saeson == S, Dyrkningsomraade.navn == name)
    )


# --- types ---


def test_manure_is_given_in_kg_per_t_and_kept_as_percent(db):
    gylle = fertiliser(db, "Kvæggylle", "husdyrgoedning", "t", "5", "0,8", "4", "0,5", "70")
    assert (float(gylle.n_pct), float(gylle.p_pct), float(gylle.k_pct)) == (0.5, 0.08, 0.4)
    assert goedning.per_unit(gylle)["n"] == Decimal("5.0000")
    assert (
        goedning.content_text(gylle)
        == "5 kg N · 0,8 kg P · 4 kg K · 0,5 kg S pr. t · udnyttelse 70 %"
    )
    ns = fertiliser(db, "NS 27-4", n="27", s="4")
    assert goedning.content_text(ns) == "N 27 · S 4 %"


def test_every_standard_type_can_be_created(db):
    for p in goedning.PRESETS:
        fertiliser(
            db,
            p["navn"],
            p["type"],
            p["enhed"],
            str(p["n"]),
            str(p["p"]),
            str(p["k"]),
            str(p["s"]),
            str(p.get("udnyttelse", "")),
        )
    assert len(inputs.active(db, inputs.FERTILISERS)) == len(goedning.PRESETS)


# --- amounts ---


def test_amounts_given_three_ways_give_a_dose_per_ha(db):
    ns = fertiliser(db, "NS 27-4", n="27", s="4")
    gylle = fertiliser(db, "Kvæggylle", "husdyrgoedning", "t", "5", "0,8", "4")
    kali = fertiliser(db, "Kali 50", k="50")
    assert goedning.dose_per_ha(ns, "pr_ha", Decimal(300), Decimal("4.8")) == 300
    assert goedning.dose_per_ha(ns, "i_alt", Decimal(1440), Decimal("4.8")) == 300
    assert (
        goedning.dose_per_ha(ns, "kg_n", Decimal(81), Decimal("4.8")) == 300
    )  # 81 kg N = 300 kg NS 27
    assert (
        goedning.dose_per_ha(gylle, "kg_n", Decimal(100), Decimal(6)) == 20
    )  # 100 kg N = 20 t gylle
    with pytest.raises(goedning.FertiliserError, match="intet N"):
        goedning.dose_per_ha(kali, "kg_n", Decimal(50), Decimal(1))
    with pytest.raises(goedning.FertiliserError, match="større end 0"):
        goedning.dose_per_ha(ns, "i_alt", Decimal(0), Decimal(1))


def test_a_total_over_two_fields_is_spread_by_area(farm):
    db = farm
    ns = fertiliser(db, "NS 27-4", n="27")
    created = plan.plan_work(
        db,
        S,
        [area(db, "3").id, area(db, "4").id],
        plan.PlannedWork(
            "goedskning",
            date(2026, 4, 1),
            input_id=ns.id,
            maengde_type="i_alt",
            maengde=Decimal(2160),
        ),
        None,
    )
    lines = [
        db.scalar(select(AktivitetInput).where(AktivitetInput.aktivitet_id == a.id))
        for a in created
    ]
    assert {float(ln.dosis_pr_ha) for ln in lines} == {200.0}  # 2160 kg on 10.8 ha
    assert sorted(float(ln.maengde) for ln in lines) == [960.0, 1200.0]


def test_kg_n_per_ha_on_a_part(farm):
    db = farm
    ns = fertiliser(db, "NS 27-4", n="27")
    (task,) = plan.plan_work(
        db,
        S,
        [area(db, "3").id],
        plan.PlannedWork(
            "goedskning",
            date(2026, 4, 1),
            input_id=ns.id,
            maengde_type="kg_n",
            maengde=Decimal(54),
            flade=rect(0, 0, 80, 300),
        ),
        None,
    )
    line = db.scalar(select(AktivitetInput).where(AktivitetInput.aktivitet_id == task.id))
    assert (float(line.dosis_pr_ha), float(line.maengde)) == (200.0, 480.0)  # 200 kg/ha on 2.4 ha


# --- stock ---


def test_stock_purchases_planned_spread_and_counts(farm):
    db = farm
    ns = fertiliser(db, "NS 27-4", n="27")
    goedning.register(db, ns.id, date(2026, 2, 1), "koeb", Decimal(5000), "Faktura 123", None)
    (task,) = plan.plan_work(
        db,
        S,
        [area(db, "3").id],
        plan.PlannedWork("goedskning", date(2026, 4, 1), input_id=ns.id, dosis_pr_ha=Decimal(300)),
        None,
    )
    (row,) = goedning.stock(db, S)
    assert (row.beholdning, row.planlagt, row.rest, row.spredt_saeson) == (5000, 1440, 3560, 0)
    aktiviteter.carry_out(
        db, task.id, aktiviteter.Revision(date(2026, 4, 2), doser={ns.id: Decimal(250)}), None
    )
    (row,) = goedning.stock(db, S)
    assert (row.beholdning, row.planlagt, row.spredt_saeson) == (3800, 0, 1200)
    counted = goedning.register(
        db, ns.id, date(2026, 5, 1), "optaelling", Decimal(3700), None, None
    )
    assert counted.maengde == -100 and counted.note.startswith("Optalt 3.700 kg")
    assert goedning.on_stock(db, ns.id) == 3700
    with pytest.raises(goedning.FertiliserError, match="større end 0"):
        goedning.register(db, ns.id, date(2026, 5, 1), "koeb", Decimal(-5), None, None)


# --- pages ---


@pytest.fixture
def web(client, user, app_db):
    login(client, user)
    client.headers.update({"x-csrf-token": csrf_from(client.get("/goedning"))})
    return client


def post(web, url, **data):
    return web.post(url, data={"csrf_token": web.headers["x-csrf-token"], **data})


def test_fertiliser_page_types_stock_and_movements(web, app_db):
    page = web.get("/goedning")
    assert (
        page.status_code == 200 and "Ny gødningstype" in page.text and "Kvæggylle" in page.text
    )  # standard types
    assert 'href="/goedning"' in page.text  # in the menu
    r = post(
        web,
        "/goedning/typer",
        type="husdyrgoedning",
        navn="Kvæggylle",
        enhed="t",
        n="5",
        p="0,8",
        k="4",
        udnyttelse="70",
    )
    assert r.status_code == 303
    with Session(app_db) as db:
        gylle = db.scalar(select(Input).where(Input.navn == "Kvæggylle"))
        assert float(gylle.n_pct) == 0.5
    r = post(
        web,
        "/goedning/lager",
        input_id=str(gylle.id),
        art="produceret",
        dato="2026-03-01",
        maengde="1.500",
    )
    assert r.status_code == 303
    page = web.get("/goedning").text
    assert "1.500 t" in page and "Egen produktion" in page
    bad = post(
        web,
        "/goedning/lager",
        input_id=str(gylle.id),
        art="koeb",
        dato="2026-03-01",
        maengde="mange",
    )
    assert bad.status_code == 422
    with Session(app_db) as db:
        movement = db.scalar(select(Lagerpost))
        assert db.scalar(select(AuditLog).where(AuditLog.handling == "lager_registreret"))
    assert post(web, f"/goedning/lager/{movement.id}/slet").status_code == 303
    assert "1.500 t" not in web.get("/goedning").text


def test_plan_form_offers_fertiliser_with_stock_and_kg_n(web, app_db):
    with Session(app_db) as db:
        afgroeder.import_file(db, None)
        marker.create_field(db, S, "3", "Mosen", rect(0, 0, 80, 600), confirm_overlap=True)
        ns = fertiliser(db, "NS 27-4", n="27")
        goedning.register(db, ns.id, date(2026, 2, 1), "koeb", Decimal(5000), None, None)
        db.commit()
        a3 = area(db, "3").id
        ns_id = ns.id
    page = web.get(f"/plan?aar={S}").text
    assert "NS 27-4 · 5.000 kg på lager" in page and 'value="kg_n"' in page
    r = web.post(
        f"/api/plan/{S}/arbejde",
        json={
            "omraader": [a3],
            "type": "goedskning",
            "dato": "2026-04-01",
            "input_id": ns_id,
            "dosis": "81",
            "maengde_type": "kg_n",
        },
    )
    assert r.status_code == 200, r.text
    with Session(app_db) as db:
        line = db.scalar(select(AktivitetInput))
        assert float(line.dosis_pr_ha) == 300.0 and float(line.maengde) == 1440.0
        task = line.aktivitet_id
    # carry out with a total instead: the dose follows the area
    r = web.post(
        f"/api/plan/arbejde/{task}/udfoer",
        json={"dato": "2026-04-02", "input_id": ns_id, "dosis": "960", "maengde_type": "i_alt"},
    )
    assert r.status_code == 200, r.text
    with Session(app_db) as db:
        line = db.scalar(select(AktivitetInput))
        assert float(line.dosis_pr_ha) == 200.0
    assert "3.560" not in web.get("/goedning").text and "4.040 kg" in web.get("/goedning").text
