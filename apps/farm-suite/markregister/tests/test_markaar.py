"""Field years (markår): the overview, and choosing a season's fields on a map from reported fields.

Uses tests/fakes.py: fields 15-0 and 15-1 are reported under another CVR (land let out).
"""

from datetime import date

import pytest
from pyproj import Transformer
from shapely.ops import unary_union
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister import afgroeder, aktiviteter, markaar, omraader
from markregister.adapters import sgav
from markregister.models import (
    AuditLog,
    Dyrkningsomraade,
    FaellesskemaMark,
    Mark,
    MarkVersion,
)
from tests import fakes
from tests.helpers import csrf_from, login

TO_WGS = Transformer.from_crs(25832, 4326, always_xy=True).transform


def wgs_box(year=2026, margin=50.0) -> tuple[float, float, float, float]:
    """The map view around every fixture field of a year (west, south, east, north)."""
    fields = sgav.fields_by_cvr(fakes.OWN, year, fakes.sgav()) + sgav.fields_by_cvr(
        fakes.OTHER, year, fakes.sgav()
    )
    minx, miny, maxx, maxy = unary_union([f.geometry for f in fields]).bounds
    (w, s), (e, n) = TO_WGS(minx - margin, miny - margin), TO_WGS(maxx + margin, maxy + margin)
    return w, s, e, n


@pytest.fixture(autouse=True)
def published_2026(monkeypatch):
    monkeypatch.setattr(sgav, "latest_year", lambda today=None: 2026)


@pytest.fixture
def crops(db):
    afgroeder.import_file(db, None)
    return db


def ids(geo, *numbers):
    return [f["properties"]["id"] for f in geo["features"] if f["properties"]["marknr"] in numbers]


# --- domain ---


def test_candidates_in_the_view_with_groups_and_nothing_selected(crops):
    geo = markaar.candidates_in_box(crops, 2027, 2026, wgs_box(), fakes.sgav())
    props = {f["properties"]["marknr"]: f["properties"] for f in geo["features"]}
    assert len(props) == 12 and not any(p["valgt"] for p in props.values())
    assert props["15-0"]["hovednr"] == props["15-1"]["hovednr"] == "15"
    assert props["15-0"]["cvr"] == fakes.OTHER and props["1-0"]["cvr"] == fakes.OWN


def test_the_view_must_be_zoomed_in(crops):
    with pytest.raises(markaar.FieldYearError, match="Zoom ind"):
        markaar.candidates_in_box(crops, 2027, 2026, (8.0, 55.0, 10.0, 56.0), fakes.sgav())


def test_select_all_from_a_cvr(crops):
    own = markaar.candidates_for_cvr(crops, 2027, 2026, fakes.OWN, fakes.sgav())
    other = markaar.candidates_for_cvr(crops, 2027, 2026, fakes.OTHER, fakes.sgav())
    assert len(own["features"]) == 10
    assert sorted(f["properties"]["marknr"] for f in other["features"]) == ["15-0", "15-1"]
    with pytest.raises(markaar.FieldYearError, match="8 cifre"):
        markaar.candidates_for_cvr(crops, 2027, 2026, "123", fakes.sgav())


def test_each_strip_is_chosen_on_its_own_and_joins_its_field(crops):
    db = crops
    geo = markaar.candidates_in_box(db, 2027, 2026, wgs_box(), fakes.sgav())
    result = markaar.save(db, 2027, ids(geo, "15-0", "1-0"), [], fakes.sgav())
    assert (
        sorted(result.tilfoejet) == ["1-0 i markgrænse 1", "15-0 i markgrænse 15"]
        and not result.fejl
    )
    v = db.scalar(select(MarkVersion).join(Mark).where(Mark.marknr == "15"))
    assert v.saeson == 2027  # the 2026 boundaries, used for the 2027 season

    def areas():
        return sorted(
            db.scalars(
                select(Dyrkningsomraade.navn).where(Dyrkningsomraade.mark_version_id == v.id)
            )
        )

    assert areas() == ["15-0"]  # 15-1 was not chosen
    later = markaar.save(db, 2027, ids(geo, "15-1"), [], fakes.sgav())
    assert later.tilfoejet == ["15-1 i markgrænse 15"]
    db.refresh(v)
    assert areas() == ["15-0", "15-1"]
    assert db.scalar(select(func.count()).select_from(Mark)) == 2
    again = markaar.candidates_in_box(db, 2027, 2026, wgs_box(), fakes.sgav())
    chosen = sorted(
        f["properties"]["marknr"] for f in again["features"] if f["properties"]["valgt"]
    )
    assert chosen == ["1-0", "15-0", "15-1"]
    assert markaar.seasons(db) == [2027] and 2027 not in markaar.new_year_choices(db)


def test_strips_with_letters_share_a_field_by_main_number(crops):
    """The farm's own numbering: 5-0, 5-0a1, 5-3 are strips of field 5."""
    from tests.geofixtures import rect

    db = crops
    rows = [
        FaellesskemaMark(
            cvr=fakes.OWN,
            aar=2026,
            marknr=nr,
            afgkode=1,
            geometri=omraader.ewkt(rect(x, 0, 20, 200)),
        )
        for nr, x in (("5-0", 0), ("5-0a1", 20), ("5-3", 40), ("6-0", 100))
    ]
    db.add_all(rows)
    db.flush()
    result = markaar.save(db, 2027, [r.id for r in rows], [], fakes.sgav())
    assert sorted(result.tilfoejet) == ["5-0, 5-0a1, 5-3 i markgrænse 5", "6-0 i markgrænse 6"]
    v = db.scalar(select(MarkVersion).join(Mark).where(Mark.marknr == "5"))
    assert abs(float(v.areal_ha) - 1.2) < 0.001


def test_what_is_not_saved_is_said(crops):
    db = crops
    geo = markaar.candidates_in_box(db, 2027, 2026, wgs_box(), fakes.sgav())
    markaar.save(db, 2027, ids(geo, "2-0"), [], fakes.sgav())
    second = markaar.save(db, 2027, ids(geo, "2-0"), [], fakes.sgav())
    assert second.tilfoejet == [] and second.sprunget_over == ["2-0 er allerede i markåret"]


def test_deselecting_one_strip_keeps_the_rest_of_the_field(crops):
    db = crops
    geo = markaar.candidates_in_box(db, 2027, 2026, wgs_box(), fakes.sgav())
    markaar.save(db, 2027, ids(geo, "15-0", "15-1"), [], fakes.sgav())
    v = db.scalar(select(MarkVersion).join(Mark).where(Mark.marknr == "15"))
    whole = float(v.areal_ha)
    result = markaar.save(db, 2027, [], ids(geo, "15-1"), fakes.sgav())
    assert result.fjernet == ["15-1 fra markgrænse 15"]
    db.refresh(v)
    names = list(
        db.scalars(select(Dyrkningsomraade.navn).where(Dyrkningsomraade.mark_version_id == v.id))
    )
    # PO 2026-12-13: the markgrænse stays; the deselected land is just not cultivated
    assert names == ["15-0"] and float(v.areal_ha) == whole


def test_saving_twice_adds_nothing(crops):
    db = crops
    geo = markaar.candidates_in_box(db, 2027, 2026, wgs_box(), fakes.sgav())
    markaar.save(db, 2027, ids(geo, "2-0"), [], fakes.sgav())
    second = markaar.save(db, 2027, ids(geo, "2-0"), [], fakes.sgav())
    assert second.tilfoejet == [] and db.scalar(select(func.count()).select_from(Mark)) == 1


def test_deselecting_removes_the_field_from_the_season(crops):
    db = crops
    geo = markaar.candidates_in_box(db, 2027, 2026, wgs_box(), fakes.sgav())
    markaar.save(db, 2027, ids(geo, "2-0", "4-0"), [], fakes.sgav())
    result = markaar.save(db, 2027, [], ids(geo, "4-0"), fakes.sgav())
    assert result.fjernet == ["markgrænse 4"]
    assert sorted(db.scalars(select(Mark.marknr))) == ["2"]  # a field with no seasons left goes too


def test_a_field_with_field_work_is_not_removed(crops):
    db = crops
    geo = markaar.candidates_in_box(db, 2027, 2026, wgs_box(), fakes.sgav())
    markaar.save(db, 2027, ids(geo, "2-0"), [], fakes.sgav())
    area = db.scalar(select(Dyrkningsomraade))
    mark = db.scalar(select(Mark))
    aktiviteter.save(
        db,
        aktiviteter.ActivityForm(
            "jordbearbejdning", mark.id, 2027, date(2026, 11, 1), [area.id], redskab="Plov"
        ),
        None,
    )
    result = markaar.save(db, 2027, [], ids(geo, "2-0"), fakes.sgav())
    assert result.fjernet == [] and "markarbejde" in result.fejl[0]
    assert db.scalar(select(func.count()).select_from(MarkVersion)) == 1


def test_older_seasons_are_kept_when_a_field_leaves_a_season(crops):
    db = crops
    geo = markaar.candidates_in_box(db, 2026, 2026, wgs_box(), fakes.sgav())
    markaar.save(db, 2026, ids(geo, "2-0"), [], fakes.sgav())
    markaar.save(db, 2027, ids(geo, "2-0"), [], fakes.sgav())
    markaar.save(db, 2027, [], ids(geo, "2-0"), fakes.sgav())
    assert db.scalar(select(func.count()).select_from(Mark)) == 1
    assert list(db.scalars(select(MarkVersion.saeson))) == [2026]


# --- pages ---


@pytest.fixture
def web(client, user, app_db, monkeypatch):
    monkeypatch.setattr(sgav, "client", lambda: fakes.sgav())
    with Session(app_db) as db:
        afgroeder.import_file(db, None)
        db.commit()
    login(client, user)
    client.headers.update({"x-csrf-token": csrf_from(client.get("/inputs"))})
    return client


def test_overview_without_fields_offers_to_create_a_field_year(web):
    page = web.get("/bedrift")
    assert page.status_code == 200 and "Opret nyt markår" in page.text
    assert "Rediger markår" not in page.text and 'id="oversigtskort"' not in page.text
    for hidden in ("CVR-nummer", "matrikler", "fællesskemaet"):
        assert hidden not in page.text  # the rest is out of sight for now


def test_create_a_field_year_choose_fields_and_see_them_on_the_overview(web, app_db):
    new = web.get("/bedrift/markaar/ny")
    assert 'value="2027"' in new.text and 'name="kilde"' in new.text
    start = web.get("/bedrift/markaar/ny/start?aar=2027&kilde=2026")
    assert (
        start.status_code == 303 and start.headers["location"] == "/bedrift/markaar/2027?kilde=2026"
    )
    editor = web.get(start.headers["location"])
    assert editor.status_code == 200 and "Opret markår 2027" in editor.text
    assert (
        'id="markaarkort"' in editor.text
        and 'data-kilde="2026"' in editor.text
        and "Vælg alle fra CVR" in editor.text
    )
    bbox = ",".join(f"{v:.6f}" for v in wgs_box())
    geo = web.get(f"/api/markaar/2027/kandidater?kilde=2026&bbox={bbox}").json()
    assert len(geo["features"]) == 12
    cvr = web.get(f"/api/markaar/2027/kandidater?kilde=2026&cvr={fakes.OTHER}").json()
    saved = web.post(
        "/api/markaar/2027/gem", json={"tilfoej": ids(cvr, "15-0", "15-1"), "fjern": []}
    )
    assert saved.status_code == 200 and saved.json()["tilfoejet"] == ["15-0, 15-1 i markgrænse 15"]
    overview = web.get("/bedrift?aar=2027")
    assert 'id="oversigtskort"' in overview.text  # PO 2026-12-13: Markår is under Sæsonplan
    assert 'href="/bedrift/markaar/2027"' in web.get("/plan/bord?saeson=2027").text
    assert "1 marker" in overview.text
    assert "Rediger markår 2027" in web.get("/bedrift/markaar/2027").text
    with Session(app_db) as db:
        audit = db.scalar(select(AuditLog).where(AuditLog.handling == "markaar_gemt"))
        assert audit.efter["tilfoejet"] == ["15-0, 15-1 i markgrænse 15"]


def test_editor_api_errors(web):
    assert web.get("/api/markaar/2027/kandidater?kilde=1999&bbox=1,2,3,4").status_code == 422
    assert web.get("/api/markaar/2027/kandidater?kilde=2026&bbox=nonsens").status_code == 422
    assert web.get("/api/markaar/2027/kandidater?kilde=2026&bbox=8,55,10,56").status_code == 422
    assert web.post("/api/markaar/2027/gem", json={"tilfoej": ["x"]}).status_code == 422
    assert web.get("/bedrift/markaar/1990").status_code == 303


def test_saving_needs_the_csrf_token(web):
    del web.headers["x-csrf-token"]
    assert web.post("/api/markaar/2027/gem", json={"tilfoej": [], "fjern": []}).status_code == 403
