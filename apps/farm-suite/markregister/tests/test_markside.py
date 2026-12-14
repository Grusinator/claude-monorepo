"""T1.10 (names and display of strips) and T2.1 (crop per strip per year) via the field page."""

import pytest
from shapely.geometry import LineString, mapping
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import afgroeder
from markregister.models import Afgroedevalg, AuditLog, Dyrkningsomraade
from tests.geofixtures import X0, Y0, rect, to_wgs84
from tests.helpers import csrf_from, login

FIELD = rect(0, 0, 100, 1000)


@pytest.fixture
def crops(app_db):
    with Session(app_db) as db:
        afgroeder.import_file(db, None)
        db.commit()


@pytest.fixture
def field(client, user, crops):
    """Field 3 split into 3a (4 ha) and 3b (6 ha); returns (mark_id, {name: part_id})."""
    login(client, user)
    client.headers.update({"x-csrf-token": csrf_from(client.get("/sessioner"))})
    mark_id = client.post(
        "/api/marker",
        json={"saeson": 2027, "marknr": "3", "navn": "Mosen", "geometry": mapping(to_wgs84(FIELD))},
    ).json()["mark_id"]
    line = LineString([(X0 + 40, Y0), (X0 + 40, Y0 + 1000)])
    client.post(
        f"/api/marker/{mark_id}/del",
        json={"saeson": 2027, "linjer": [mapping(to_wgs84(line))], "gem": True},
    )
    del client.headers["x-csrf-token"]
    return mark_id, None


@pytest.fixture
def parts(app_db, field):
    with Session(app_db) as db:
        return {p.navn: p.id for p in db.scalars(select(Dyrkningsomraade))}


def post_form(client, url, page_url, **data):
    page = client.get(page_url)
    return client.post(url, data={"csrf_token": csrf_from(page), **data})


def test_field_page_shows_each_strip_with_area(client, field):
    mark_id, _ = field
    page = client.get(f"/marker/{mark_id}?saeson=2027")
    assert page.status_code == 200
    assert "Mark 3 · Mosen" in page.text and "2 områder" in page.text
    assert ">3a<" in page.text and ">3b<" in page.text
    assert "4,00 ha" in page.text and "6,00 ha" in page.text
    # The footer shows the app version, not a database object (a template variable clash).
    from markregister import __version__

    assert f"v{__version__}" in page.text and "object at" not in page.text


def test_setting_a_crop_saves_it_and_audits_before_and_after(client, field, parts, app_db, user):
    mark_id, _ = field
    page_url = f"/marker/{mark_id}?saeson=2027"
    r = post_form(
        client,
        f"/marker/{mark_id}/omraade/{parts['3a']}/afgroede",
        page_url,
        kode="31",
        sort="Fuego",
        efterafgroede="Olieræddike",
        raekkeafstand="50",
    )
    assert r.status_code == 303 and r.headers["location"].endswith(f"gemt={parts['3a']}")
    with Session(app_db) as db:
        choice = db.scalar(select(Afgroedevalg).where(Afgroedevalg.omraade_id == parts["3a"]))
        assert (
            choice.hovedafgroede_kode,
            choice.sort,
            choice.efterafgroede,
            choice.raekkeafstand_cm,
        ) == (31, "Fuego", "Olieræddike", 50)
    # Change it: one choice per strip, the old values are in the audit log.
    post_form(client, f"/marker/{mark_id}/omraade/{parts['3a']}/afgroede", page_url, kode="1")
    with Session(app_db) as db:
        assert (
            db.scalar(
                select(Afgroedevalg.hovedafgroede_kode).where(
                    Afgroedevalg.omraade_id == parts["3a"]
                )
            )
            == 1
        )
        audits = db.scalars(
            select(AuditLog).where(AuditLog.handling == "afgroede_valgt").order_by(AuditLog.id)
        ).all()
        assert audits[-1].foer["kode"] == 31 and audits[-1].efter["kode"] == 1
        assert audits[-1].bruger_id == user.id


def test_removing_a_crop(client, field, parts, app_db):
    mark_id, _ = field
    page_url = f"/marker/{mark_id}?saeson=2027"
    url = f"/marker/{mark_id}/omraade/{parts['3a']}/afgroede"
    post_form(client, url, page_url, kode="31")
    post_form(client, url, page_url, kode="")
    with Session(app_db) as db:
        assert db.scalar(select(Afgroedevalg)) is None


@pytest.mark.parametrize(
    "data, message",
    [
        ({"kode": "999999"}, "Afgrødekode 999999 findes ikke"),
        ({"kode": "abc"}, "Vælg en afgrøde fra listen"),
        ({"kode": "1", "raekkeafstand": "2"}, "mellem 5 og 300 cm"),
        ({"kode": "1", "raekkeafstand": "12,5"}, "helt antal cm"),
        ({"kode": "1", "sort": "x" * 101}, "Sort må højst være 100 tegn"),
    ],
)
def test_bad_crop_input_shows_a_message_on_the_strip(client, field, parts, app_db, data, message):
    mark_id, _ = field
    r = post_form(
        client,
        f"/marker/{mark_id}/omraade/{parts['3b']}/afgroede",
        f"/marker/{mark_id}?saeson=2027",
        **data,
    )
    assert r.status_code == 422 and message in r.text
    with Session(app_db) as db:
        assert db.scalar(select(Afgroedevalg)) is None


def test_renaming_a_strip(client, field, parts, app_db):
    mark_id, _ = field
    r = post_form(
        client,
        f"/marker/{mark_id}/omraade/{parts['3a']}/navn",
        f"/marker/{mark_id}?saeson=2027",
        navn="  Ved   skoven ",
    )
    assert r.status_code == 303
    with Session(app_db) as db:
        assert db.get(Dyrkningsomraade, parts["3a"]).navn == "Ved skoven"
        audit = db.scalar(select(AuditLog).where(AuditLog.handling == "stribe_omdoebt"))
        assert audit.foer["navn"] == "3a" and audit.efter["navn"] == "Ved skoven"


@pytest.mark.parametrize(
    "name, message",
    [("3b", "allerede et område"), ("   ", "ikke være tomt"), ("x" * 51, "højst være 50 tegn")],
)
def test_bad_strip_names_are_refused(client, field, parts, app_db, name, message):
    mark_id, _ = field
    r = post_form(
        client,
        f"/marker/{mark_id}/omraade/{parts['3a']}/navn",
        f"/marker/{mark_id}?saeson=2027",
        navn=name,
    )
    assert r.status_code == 409 and message in r.text
    with Session(app_db) as db:
        assert db.get(Dyrkningsomraade, parts["3a"]).navn == "3a"


def test_a_strip_of_another_field_cannot_be_changed_through_this_field(client, field, parts):
    mark_id, _ = field
    r = post_form(
        client,
        f"/marker/{mark_id + 999}/omraade/{parts['3a']}/navn",
        f"/marker/{mark_id}?saeson=2027",
        navn="x",
    )
    assert r.status_code == 404


def test_field_list_shows_strips_with_their_crops(client, field, parts):
    mark_id, _ = field
    post_form(
        client,
        f"/marker/{mark_id}/omraade/{parts['3b']}/afgroede",
        f"/marker/{mark_id}?saeson=2027",
        kode="31",
    )
    page = client.get("/marker?saeson=2027").text
    assert "2 områder" in page
    assert page.index(">3a<") < page.index(">3b<") < page.index("Hestebønner")
    assert "10,00" in page and "4,00" in page and "6,00" in page


def test_strips_api_has_crop_and_group_for_the_map(client, field, parts):
    mark_id, _ = field
    post_form(
        client,
        f"/marker/{mark_id}/omraade/{parts['3b']}/afgroede",
        f"/marker/{mark_id}?saeson=2027",
        kode="31",
    )
    props = {
        f["properties"]["navn"]: f["properties"]
        for f in client.get("/api/omraader?saeson=2027").json()["features"]
    }
    assert props["3b"]["afgroede"] == "Hestebønner" and props["3b"]["gruppe"] == "baelgsaed"
    assert props["3a"]["afgroede"] is None


def test_the_crop_picker_lists_used_crops_first(client, field, parts):
    mark_id, _ = field
    post_form(
        client,
        f"/marker/{mark_id}/omraade/{parts['3b']}/afgroede",
        f"/marker/{mark_id}?saeson=2027",
        kode="31",
    )
    page = client.get(f"/marker/{mark_id}?saeson=2027").text
    used = page.index('label="Brugt på bedriften"')
    assert used < page.index('label="Korn"')
    assert page.index("Hestebønner (31)", used) < page.index('label="Korn"')
