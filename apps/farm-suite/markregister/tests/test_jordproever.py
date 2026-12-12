"""Soil samples (V4): the lab's file, manual entry, placing on fields, and the summary per field."""

from datetime import date
from decimal import Decimal

import pytest
from pyproj import Transformer
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import jordproever, marker
from markregister.models import AuditLog, Jordproeve
from tests.geofixtures import X0, Y0, rect
from tests.helpers import csrf_from, login

S = 2026
WGS = Transformer.from_crs(25832, 4326, always_xy=True)


def utm_csv() -> bytes:
    """As a lab exports it: semicolons, decimal comma, UTM, Danish headings, cp1252."""
    return (
        "Prøvenr;Dato;Rt;Pt;Kt;Mgt;Humus;X;Y\n"
        f"1;15-03-2024;6,2;3,1;8,0;5,5;2,4;{X0 + 20:.1f};{Y0 + 20:.1f}\n"
        f"2;15-03-2024;6,6;2,9;7,0;4,5;2,6;{X0 + 70:.1f};{Y0 + 70:.1f}\n"
        f"3;15-03-2024;5,4;;;;;{X0 + 500:.1f};{Y0 + 500:.1f}\n"
        ";;;;;;;;\n"
    ).encode("cp1252")


def latlon_csv() -> bytes:
    lon, lat = WGS.transform(X0 + 50, Y0 + 50)
    head = "sample,date,pH,P,K,Mg,lat,lon\n"
    return f"{head}A,2018-05-01,6.0,2.0,6.0,4.0,{lat:.7f},{lon:.7f}\n".encode()


@pytest.fixture
def field(db):
    marker.create_field(db, S, "3", "Mosen", rect(0, 0, 100, 100), confirm_overlap=True)
    return db


def test_the_labs_file_in_two_formats(db):
    rows = jordproever.parse_csv(utm_csv())
    assert len(rows) == 3  # the empty line is skipped
    first = rows[0]
    assert (first.proeve_nr, first.dato) == ("1", date(2024, 3, 15))
    assert first.values == {"rt": Decimal("6.2"), "pt": Decimal("3.1"), "kt": Decimal("8.0"),
                            "mgt": Decimal("5.5"), "humus_pct": Decimal("2.4")}  # fmt: skip
    assert round(first.x) == round(X0 + 20)
    (a,) = jordproever.parse_csv(latlon_csv())
    assert (a.dato, a.values["rt"]) == (date(2018, 5, 1), Decimal("6.0"))
    assert abs(a.x - (X0 + 50)) < 0.5 and abs(a.y - (Y0 + 50)) < 0.5
    with pytest.raises(jordproever.SoilError, match="Linje 2: Rt 12 ligger uden for"):
        jordproever.parse_csv(b"Rt;Pt\n12;3\n")
    with pytest.raises(jordproever.SoilError, match="Linje 2: 'x' er ikke et tal"):
        jordproever.parse_csv(b"Rt;Pt\nx;3\n")
    with pytest.raises(jordproever.SoilError, match="ingen kolonner"):
        jordproever.parse_csv(b"navn;by\nA;B\n")


def test_samples_land_on_their_field_and_are_summed_up(field):
    db = field
    stored, without = jordproever.import_samples(
        db, jordproever.parse_csv(utm_csv()), "lab.csv", None
    )
    assert (stored, without) == (3, 1)  # sample 3 lies outside the field
    jordproever.import_samples(db, jordproever.parse_csv(latlon_csv()), "gammel.csv", None)
    (row,) = jordproever.per_field(db, S, today=date(2026, 12, 5))
    assert (row.marknr, row.antal, row.seneste) == ("3", 3, date(2024, 3, 15))
    assert row.middel["rt"] == Decimal("6.4") and row.middel["kt"] == Decimal("7.5")  # 2024 only
    assert (row.alder_aar, row.gammel) == (2, False)
    (old,) = jordproever.per_field(db, S, today=date(2030, 6, 1))
    assert old.gammel
    (lost,) = jordproever.unplaced(db)
    assert lost.proeve_nr == "3"
    assert len(jordproever.points_geojson(db)["features"]) == 4
    with pytest.raises(jordproever.SoilError, match="mindst én værdi"):
        jordproever.add_manual(db, row.mark_id, None, {}, None, None)


@pytest.fixture
def web(client, user, app_db):
    with Session(app_db) as db:
        marker.create_field(db, S, "3", "Mosen", rect(0, 0, 100, 100), confirm_overlap=True)
        marker.create_field(db, S, "4", "Engen", rect(100, 0, 100, 100), confirm_overlap=True)
        db.commit()
    login(client, user)
    return client


def test_the_soil_sample_page(web, app_db):
    page = web.get(f"/bedrift/jordproever?saeson={S}")
    assert page.status_code == 200 and "ingen prøver" in page.text
    assert 'href="/bedrift/jordproever?saeson=' in web.get(f"/bedrift?aar={S}").text
    csrf = csrf_from(page)
    r = web.post(
        "/bedrift/jordproever/import",
        data={"csrf_token": csrf},
        files={"fil": ("lab.csv", utm_csv(), "text/csv")},
    )
    from urllib.parse import unquote

    assert r.status_code == 303 and "3 prøver er indlæst" in unquote(r.headers["location"])
    page = web.get(f"/bedrift/jordproever?saeson={S}").text
    assert "15.03.2024" in page and "6,4" in page and "Prøver uden mark" in page
    with Session(app_db) as db:
        lost = db.scalar(select(Jordproeve).where(Jordproeve.mark_id.is_(None)))
        engen = db.scalar(select(marker.Mark.id).where(marker.Mark.marknr == "4"))
    r = web.post(
        f"/bedrift/jordproever/{lost.id}/mark", data={"csrf_token": csrf, "mark_id": str(engen)}
    )
    assert r.status_code == 303
    r = web.post(
        "/bedrift/jordproever",
        data={
            "csrf_token": csrf,
            "mark_id": str(engen),
            "dato": "2025-09-01",
            "rt": "6,8",
            "pt": "4",
        },
    )
    assert r.status_code == 303
    assert "01.09.2025" in web.get(f"/bedrift/jordproever?saeson={S}").text
    bad = web.post("/bedrift/jordproever/import", data={"csrf_token": csrf},
                   files={"fil": ("x.csv", b"Rt\n99\n", "text/csv")})  # fmt: skip
    assert bad.status_code == 422 and "Linje 2" in bad.text
    with Session(app_db) as db:
        assert db.scalar(select(AuditLog).where(AuditLog.handling == "jordproever_importeret"))
        first = db.scalar(select(Jordproeve.id).order_by(Jordproeve.id))
    assert (
        web.post(f"/bedrift/jordproever/{first}/slet", data={"csrf_token": csrf}).status_code == 303
    )
