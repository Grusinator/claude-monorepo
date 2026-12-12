"""Machines on passes, seed with stock and seeds per m², and carrying out a pass on a part."""

from datetime import date
from decimal import Decimal

import pytest
from shapely.geometry import LineString, mapping
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from markregister import afgroeder, aktiviteter, goedning, marker, maskiner, plan, saasaed
from markregister.models import (
    Afgroedevalg,
    Aktivitet,
    AktivitetInput,
    AktivitetJordbearbejdning,
    AktivitetSaaning,
    AuditLog,
    Dyrkningsomraade,
    Input,
    MarkVersion,
    Maskine,
)
from tests.geofixtures import X0, Y0, rect, to_wgs84
from tests.helpers import csrf_from, login

S = 2026


@pytest.fixture
def farm(db):
    afgroeder.import_file(db, None)
    marker.create_field(db, S, "3", "Mosen", rect(0, 0, 80, 600), confirm_overlap=True)  # 4.8 ha
    return db


def area(db, name="3"):
    return db.scalar(
        select(Dyrkningsomraade)
        .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
        .where(MarkVersion.saeson == S, Dyrkningsomraade.navn == name)
    )


def machine(db, navn="Kverneland 3-furet", kategori="plov", **kw):
    args = {"bredde": "1,2", "dybde": "22", "vender_jord": "", "hastighed": "6", "note": ""}
    args.update(kw)
    return maskiner.create(db, maskiner.parse_form(navn, kategori, **args))


def seed(db, afgroede="1", sort="Laureate", tkv="48", spireevne="95", navn=""):
    return saasaed.create(db, saasaed.parse_form(db, navn, afgroede, sort, tkv, spireevne))


# --- machines ---


def test_machine_settings_are_checked_and_a_plough_turns_the_soil(db):
    plough = machine(db)
    assert plough.vender_jord is True and plough.dybde_cm == 22
    assert maskiner.summary(plough) == "1,2 m · 22 cm · vender jorden · 6 km/t"
    harrow = machine(db, "Väderstad Carrier", "tallerkenharve", dybde="8", vender_jord="nej")
    assert harrow.vender_jord is False
    with pytest.raises(maskiner.MachineError, match="mellem 0 og 100"):
        maskiner.parse_form("Dyb", "grubber", dybde="150")
    with pytest.raises(maskiner.MachineError, match="Vælg hvad"):
        maskiner.parse_form("Ukendt", "rumskib")
    with pytest.raises(maskiner.MachineError, match="findes allerede"):
        machine(db)
    assert [m.navn for m in maskiner.for_work(db, "jordbearbejdning")] == [
        "Kverneland 3-furet",
        "Väderstad Carrier",
    ]
    assert maskiner.for_work(db, "saaning") == []


def test_a_pass_with_a_machine_takes_its_depth_and_keeps_it(farm):
    db = farm
    plough = machine(db)
    (task,) = plan.plan_work(
        db,
        S,
        [area(db).id],
        plan.PlannedWork("jordbearbejdning", date(2026, 4, 1), redskab_id=plough.id),
        None,
    )
    row = db.get(AktivitetJordbearbejdning, task.id)
    assert (task.redskab_id, row.redskab, row.dybde_cm, row.vender_jord) == (
        plough.id,
        "Kverneland 3-furet",
        22,
        True,
    )
    # a depth given on the pass wins; a later change of the machine does not touch the pass
    aktiviteter.carry_out(
        db, task.id, aktiviteter.Revision(date(2026, 4, 2), detaljer={"dybde_cm": 18}), None
    )
    maskiner.update(db, plough.id, maskiner.parse_form("Kverneland 3-furet", "plov", dybde="25"))
    assert db.get(AktivitetJordbearbejdning, task.id).dybde_cm == 18
    # the machine is in use: it is hidden, not deleted
    assert maskiner.remove(db, plough.id) == "skjult" and plough.aktiv is False
    assert maskiner.active(db) == []


def test_a_correction_can_change_the_machine_and_done_work_keeps_its_own(farm):
    db = farm
    plough = machine(db)
    harrow = machine(db, "Tallerkenharve 3 m", "tallerkenharve", dybde="10", vender_jord="nej")
    (task,) = plan.plan_work(
        db,
        S,
        [area(db).id],
        plan.PlannedWork(
            "jordbearbejdning", date(2026, 4, 1), redskab_id=plough.id, status="udfoert"
        ),
        None,
    )
    new = aktiviteter.correct(
        db, task.id, aktiviteter.Revision(date(2026, 4, 1), redskab_id=harrow.id), "Forkert", None
    )
    row = db.get(AktivitetJordbearbejdning, new.id)
    assert (new.redskab_id, row.redskab, row.dybde_cm, row.vender_jord) == (
        harrow.id,
        "Tallerkenharve 3 m",
        10,
        False,
    )
    db.flush()
    with pytest.raises(DBAPIError, match="ny version"):  # migration 0014: the implement is frozen
        with db.begin_nested():
            db.execute(text("UPDATE aktivitet SET redskab_id = NULL WHERE id = :i"), {"i": task.id})


# --- seed ---


def test_seed_rate_as_seeds_per_m2_needs_the_thousand_grain_weight(farm):
    db = farm
    barley = seed(db)
    assert barley.navn.endswith("Laureate") and barley.enhed == "kg"
    assert saasaed.content_text(barley) == "Sort Laureate · TKV 48 g · spireevne 95 %"
    assert (
        goedning.dose_per_ha(barley, "froe_m2", Decimal(350), Decimal(1)) == 168
    )  # 350 × 48 / 100
    assert goedning.dose_per_ha(barley, "i_alt", Decimal(840), Decimal(5)) == 168
    unknown = seed(db, sort="Ukendt", tkv="")
    with pytest.raises(goedning.FertiliserError, match="tusindkornsvægt"):
        goedning.dose_per_ha(unknown, "froe_m2", Decimal(350), Decimal(1))
    with pytest.raises(saasaed.SeedError, match="mellem 1 og 100"):
        saasaed.parse_form(db, "", "1", "X", "48", "120")


def test_sowing_with_seed_from_stock_sets_crop_rate_and_uses_the_stock(farm):
    db = farm
    barley = seed(db)
    goedning.register(db, barley.id, date(2026, 3, 1), "koeb", Decimal(1000), None, None)
    drill = machine(db, "Nordsten 3 m", "saamaskine", dybde="3", vender_jord="")
    (task,) = plan.plan_work(
        db,
        S,
        [area(db).id],
        plan.PlannedWork(
            "saaning",
            date(2026, 4, 1),
            redskab_id=drill.id,
            input_id=barley.id,
            maengde_type="froe_m2",
            maengde=Decimal(350),
        ),
        None,
    )
    sow = db.get(AktivitetSaaning, task.id)
    assert (sow.afgroede_kode, sow.sort, float(sow.udsaed_maengde), sow.udsaed_enhed) == (
        1,
        "Laureate",
        168.0,
        "kg/ha",
    )
    line = db.scalar(select(AktivitetInput).where(AktivitetInput.aktivitet_id == task.id))
    assert float(line.maengde) == 806.4  # 168 kg × 4.8 ha
    (row,) = goedning.stock(db, S, saasaed.SEED)
    assert (row.beholdning, row.planlagt) == (1000, Decimal("806.4"))
    aktiviteter.carry_out(
        db, task.id, aktiviteter.Revision(date(2026, 4, 2), doser={barley.id: Decimal(160)}), None
    )
    assert float(db.get(AktivitetSaaning, task.id).udsaed_maengde) == 160.0
    assert goedning.on_stock(db, barley.id) == Decimal("232.0")  # 1000 − 160 × 4.8
    crop = db.scalar(select(Afgroedevalg).where(Afgroedevalg.omraade_id == area(db).id))
    assert crop.hovedafgroede_kode == 1 and crop.sort == "Laureate"


# --- pages ---


@pytest.fixture
def web(client, user, app_db):
    login(client, user)
    client.headers.update({"x-csrf-token": csrf_from(client.get("/maskiner"))})
    return client


def post(web, url, **data):
    return web.post(url, data={"csrf_token": web.headers["x-csrf-token"], **data})


def test_machines_page_add_edit_remove(web, app_db):
    page = web.get("/maskiner").text
    assert "Ny maskine" in page and 'href="/maskiner"' in page and 'href="/lager"' in page
    r = post(web, "/maskiner", navn="Kverneland", kategori="plov", bredde="1,2", dybde="22")
    assert r.status_code == 303
    assert "1,2 m · 22 cm · vender jorden" in web.get("/maskiner").text
    assert post(web, "/maskiner", navn="Dyb", kategori="grubber", dybde="200").status_code == 422
    with Session(app_db) as db:
        mid = db.scalar(select(Maskine.id))
    assert 'value="22"' in web.get(f"/maskiner?ret={mid}").text
    r = post(
        web, f"/maskiner/{mid}", navn="Kverneland", kategori="plov", bredde="1,2", dybde="25",
        hastighed="6", pris="540",
    )  # fmt: skip
    page = web.get("/maskiner").text
    assert r.status_code == 303 and "25 cm" in page
    assert "0,54" in page and ">540<" in page and ">1.000<" in page  # 1,2 x 6 / 10 x 0,75 ha/t
    assert 'value="540"' in web.get(f"/maskiner?ret={mid}").text
    with Session(app_db) as db:
        changed = db.scalar(select(AuditLog).where(AuditLog.handling == "maskine_rettet"))
        assert (changed.foer["dybde_cm"], changed.efter["dybde_cm"]) == (22, 25)
    assert post(web, f"/maskiner/{mid}/fjern").status_code == 303
    assert "<strong>Kverneland</strong>" not in web.get("/maskiner").text


def test_seed_page_types_and_stock(web, app_db):
    with Session(app_db) as db:
        afgroeder.import_file(db, None)
        db.commit()
    assert "Ny såsæd" in web.get("/lager").text
    r = post(web, "/saasaed/typer", afgroede="1", sort="Laureate", tkv="48", spireevne="95")
    assert r.status_code == 303
    with Session(app_db) as db:
        barley = db.scalar(select(Input).where(Input.type == "froe"))
    r = post(
        web,
        "/saasaed/lager",
        input_id=str(barley.id),
        art="koeb",
        dato="2026-03-01",
        maengde="1.200",
    )
    assert r.status_code == 303
    page = web.get("/lager").text
    assert "1.200 kg" in page and "TKV 48 g" in page
    assert post(web, "/saasaed/typer", afgroede="1", tkv="abc").status_code == 422


def test_plan_form_offers_machines_and_seed(web, app_db):
    with Session(app_db) as db:
        afgroeder.import_file(db, None)
        marker.create_field(db, S, "3", "Mosen", rect(0, 0, 80, 600), confirm_overlap=True)
        machine(db)
        machine(db, "Nordsten 3 m", "saamaskine", dybde="3", vender_jord="")
        barley = seed(db)
        db.commit()
        a3, bid = area(db).id, barley.id
    page = web.get(f"/plan?aar={S}").text
    assert 'name="redskab_id"' in page and 'data-dybde="22"' in page and 'data-vender="ja"' in page
    assert "Nordsten 3 m" in page and 'value="froe_m2"' in page and 'data-tkv="48.0"' in page
    assert "Sprøjtning</button>" not in page  # plant protection is left out for now
    r = web.post(
        f"/api/plan/{S}/arbejde",
        json={
            "omraader": [a3],
            "type": "saaning",
            "dato": "2026-04-01",
            "input_id": bid,
            "dosis": "350",
            "maengde_type": "froe_m2",
        },
    )
    assert r.status_code == 200, r.text
    assert "sort Laureate" in web.get(f"/plan?aar={S}").text


def test_carrying_out_a_part_starts_from_the_planned_part(web, app_db):
    with Session(app_db) as db:
        afgroeder.import_file(db, None)
        marker.create_field(db, S, "3", "Mosen", rect(0, 0, 80, 600), confirm_overlap=True)
        db.commit()
        a3 = area(db).id
    half = mapping(to_wgs84(rect(0, 0, 80, 300)))
    r = web.post(
        f"/api/plan/{S}/arbejde",
        json={"omraader": [a3], "type": "jordbearbejdning", "dato": "2026-04-01",
              "detaljer": {"redskab": "Plov"}, "dele": [half]},
    )  # fmt: skip
    assert r.status_code == 200, r.text
    with Session(app_db) as db:
        task = db.scalar(select(Aktivitet.id))
    planned = web.get(f"/api/plan/arbejde/{task}").json()
    assert planned["del_af_omraade"] and planned["areal_ha"] == 2.4
    # the pieces to choose from: the planned part (marked) and the rest, without a new line
    pieces = web.post(
        f"/api/plan/{S}/udsnit", json={"omraader": [a3], "linjer": [], "flade": planned["flade"]}
    ).json()["stykker"]
    assert sorted((p["planlagt"], p["areal_ha"]) for p in pieces) == [(False, 2.4), (True, 2.4)]
    # a line across the planned part cuts it further: two planned pieces and the rest
    line = mapping(to_wgs84(LineString([(X0 - 1, Y0 + 150), (X0 + 81, Y0 + 150)])))
    pieces = web.post(
        f"/api/plan/{S}/udsnit",
        json={"omraader": [a3], "linjer": [line], "flade": planned["flade"]},
    ).json()["stykker"]
    assert sorted((p["planlagt"], p["areal_ha"]) for p in pieces) == [
        (False, 2.4),
        (True, 1.2),
        (True, 1.2),
    ]
    # carried out as planned: the surface is kept
    r = web.post(f"/api/plan/arbejde/{task}/udfoer", json={"dato": "2026-04-02"})
    assert r.status_code == 200, r.text
    done = web.get(f"/api/plan/arbejde/{task}").json()
    assert done["status"] == "udfoert" and done["areal_ha"] == 2.4


def test_machines_form_is_a_pop_up(web):
    """U1: "Ny maskine" and "Ret" open the form as a pop-up; an error opens it again."""
    page = web.get("/maskiner").text
    assert 'href="/maskiner?ny=1"' in page and 'data-id=""' in page
    assert 'data-id="maskine-form"' in web.get("/maskiner?ny=1").text
    bad = post(web, "/maskiner", navn="Dyb", kategori="grubber", dybde="200")
    assert bad.status_code == 422 and 'data-id="maskine-form"' in bad.text
