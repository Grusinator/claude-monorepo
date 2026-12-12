"""Other products (lime, compost, soil improvers): types, stock and use in the plan."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import afgroeder, goedning, marker, midler, plan
from markregister.models import AktivitetInput, AuditLog, Dyrkningsomraade, Input, MarkVersion
from tests.geofixtures import rect
from tests.helpers import csrf_from, login

S = 2026


def product(
    db, navn="Kalkstensmel", type_="kalk", enhed="t", konc="80", af="CaCO₃", vaegt="", besk=""
):
    return midler.create(db, midler.parse_form(type_, navn, enhed, konc, af, vaegt, besk))


def test_concentration_weight_and_description(db):
    lime = product(db, besk="Faxe, 0-2 mm")
    assert (float(lime.koncentration_pct), lime.koncentration_af, lime.beskrivelse) == (
        80.0,
        "CaCO₃",
        "Faxe, 0-2 mm",
    )
    assert midler.content_text(lime) == "80 % CaCO₃" and midler.kg_per_unit(lime) == 1000
    bag = product(db, "Dolomitkalk bigbag", enhed="stk", konc="10", af="Mg", vaegt="600")
    assert (
        midler.content_text(bag) == "10 % Mg · 600 kg pr. stk." and midler.kg_per_unit(bag) == 600
    )
    compost = product(db, "Kompost", "andet", "m3", "", "", "650")
    assert midler.content_text(compost) == "650 kg pr. m³"
    with pytest.raises(midler.ProductError, match="hvad koncentrationen er af"):
        midler.parse_form("kalk", "X", "t", "80", "")
    with pytest.raises(midler.ProductError, match="mellem 0 og 100"):
        midler.parse_form("kalk", "X", "t", "120", "Ca")
    with pytest.raises(midler.ProductError, match="findes allerede"):
        product(db)


def test_lime_and_other_products_in_a_planned_pass_and_on_stock(db):
    afgroeder.import_file(db, None)
    marker.create_field(db, S, "3", "Mosen", rect(0, 0, 80, 600), confirm_overlap=True)  # 4.8 ha
    area = db.scalar(
        select(Dyrkningsomraade)
        .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
        .where(MarkVersion.saeson == S)
    )
    compost = product(db, "Kompost", "andet", "t", "", "")
    goedning.register(db, compost.id, date(2026, 2, 1), "koeb", Decimal(100), None, None)
    (task,) = plan.plan_work(
        db,
        S,
        [area.id],
        plan.PlannedWork(
            "kalkning",
            date(2026, 4, 1),
            input_id=compost.id,
            maengde_type="i_alt",
            maengde=Decimal(48),
        ),
        None,
    )
    line = db.scalar(select(AktivitetInput).where(AktivitetInput.aktivitet_id == task.id))
    assert float(line.dosis_pr_ha) == 10.0
    (row,) = goedning.stock(db, S, midler.TYPES)
    assert (row.beholdning, row.planlagt, row.rest) == (100, 48, 52)


@pytest.fixture
def web(client, user, app_db):
    login(client, user)
    client.headers.update({"x-csrf-token": csrf_from(client.get("/lager"))})
    return client


def post(web, url, **data):
    return web.post(url, data={"csrf_token": web.headers["x-csrf-token"], **data})


def test_products_page(web, app_db):
    page = web.get("/lager").text
    assert "Nyt middel" in page and 'href="/lager"' in page
    r = post(
        web,
        "/midler/typer",
        type="kalk",
        navn="Kalkstensmel",
        enhed="t",
        koncentration="80",
        af="CaCO₃",
        beskrivelse="Faxe",
    )
    assert r.status_code == 303
    assert (
        post(web, "/midler/typer", type="kalk", navn="Y", koncentration="abc", af="Ca").status_code
        == 422
    )
    with Session(app_db) as db:
        lime = db.scalar(select(Input).where(Input.navn == "Kalkstensmel"))
        assert db.scalar(select(AuditLog).where(AuditLog.handling == "input_oprettet"))
    r = post(
        web, "/midler/lager", input_id=str(lime.id), art="koeb", dato="2026-03-01", maengde="30"
    )
    assert r.status_code == 303
    page = web.get("/lager").text
    assert "30 t" in page and "80 % CaCO₃" in page and "Faxe" in page
    lager = web.get("/lager").text  # lime is in the section of other products, not fertiliser
    assert lager.index("Kalkstensmel") > lager.index('id="midler"')
    assert post(web, f"/midler/typer/{lime.id}/fjern").status_code == 303
    assert "<strong>Kalkstensmel</strong>" not in web.get("/lager").text


def test_one_stock_page_with_pop_ups(web, app_db):
    """U1: Lager has all three kinds, a "Tilføj til lager" per row and "Ny …" pop-ups; an error
    comes back with the same pop-up open; the old addresses lead to their section."""
    from urllib.parse import unquote

    page = web.get("/lager").text
    for text in (
        'id="goedning"',
        'id="saasaed"',
        'id="midler"',
        'data-dialog="ny-goedning"',
        'data-dialog="ny-saasaed"',
        'data-dialog="ny-midler"',
        'href="/lager"',
    ):
        assert text in page, text
    assert 'href="/goedning"' not in page and 'href="/saasaed"' not in page  # one menu item
    r = post(web, "/midler/typer", type="kalk", navn="Kalkstensmel", enhed="t")
    assert r.status_code == 303 and unquote(r.headers["location"]).startswith("/lager?besked=")
    with Session(app_db) as db:
        lime = db.scalar(select(Input).where(Input.navn == "Kalkstensmel"))
    page = web.get("/lager").text
    assert f'data-dialog="lager-midler" data-input="{lime.id}"' in page
    bad = post(
        web, "/midler/lager", input_id=str(lime.id), art="koeb", dato="2026-03-01", maengde="x"
    )
    assert bad.status_code == 422 and 'data-id="lager-midler"' in bad.text
    bad = post(web, "/goedning/typer", type="goedning", navn="")
    assert bad.status_code == 422 and 'data-id="ny-goedning"' in bad.text
    for old, section in (("/goedning", "goedning"), ("/saasaed", "saasaed"), ("/midler", "midler")):
        r = web.get(old)
        assert r.status_code == 303 and r.headers["location"] == f"/lager#{section}"
