"""T1.2 import of fields from a file, and T1.6 the field list."""

from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister import marker
from markregister.adapters import geofil
from markregister.main import app
from markregister.models import Dyrkningsomraade, Mark, MarkImport, MarkVersion
from tests.geofixtures import (
    BOWTIE,
    LINE,
    geojson,
    rect,
    shapefile_zip,
    zip_with,
)
from tests.helpers import csrf_from, login

ZIP = "application/zip"


# --- the file adapter ---


def test_shapefile_zip_gives_features_in_utm32():
    gf = geofil.read("marker.zip", shapefile_zip())
    assert gf.fields == ["MARKNR", "MARKNAVN"]
    assert [f.properties["MARKNR"] for f in gf.features] == ["1", "2", "10"]
    assert round(gf.features[0].geometry.area) == 100_000  # 10 ha in m²
    assert "UTM zone 32N" in gf.crs_name


def test_geojson_in_wgs84_is_reprojected_with_correct_area():
    gf = geofil.read("marker.geojson", geojson([({"nr": "1"}, rect(0, 0, 100, 1000))]))
    area = gf.features[0].geometry.area
    assert abs(area - 100_000) / 100_000 < 0.001  # within 0.1 %
    assert "WGS 84" in gf.crs_name


def test_invalid_polygon_is_repaired_with_a_warning():
    gf = geofil.read("x.geojson", geojson([({"nr": "1"}, BOWTIE)]))
    f = gf.features[0]
    assert f.error is None and f.geometry.is_valid
    assert any("repareret" in w for w in f.warnings)


def test_line_is_not_a_field():
    gf = geofil.read("x.geojson", geojson([({"nr": "1"}, LINE)]))
    assert gf.features[0].error == "er ikke en flade (polygon)"


def test_shapefile_without_prj_is_refused():
    with pytest.raises(geofil.GeoFileError, match=r"\.prj-filen mangler"):
        geofil.read("marker.zip", shapefile_zip(with_prj=False))


@pytest.mark.parametrize("bad", ["../../evil.shp", "/etc/evil.shp", "C:/evil.shp"])
def test_zip_with_paths_outside_the_folder_is_refused(bad):
    with pytest.raises(geofil.GeoFileError, match="ugyldig sti"):
        geofil.read("x.zip", zip_with({bad: b"x"}))


def test_zip_without_map_data_or_with_two_datasets_is_refused():
    with pytest.raises(geofil.GeoFileError, match="ingen kortdata"):
        geofil.read("x.zip", zip_with({"readme.txt": b"hej"}))
    with pytest.raises(geofil.GeoFileError, match="flere kortfiler"):
        geofil.read("x.zip", zip_with({"a.geojson": geojson([]), "b.geojson": geojson([])}))


def test_unknown_file_type_and_too_big_file_are_refused():
    with pytest.raises(geofil.GeoFileError, match="Filtypen kendes ikke"):
        geofil.read("marker.xlsx", b"x")
    with pytest.raises(geofil.GeoFileError, match="for stor"):
        geofil.read("x.geojson", b" " * (geofil.MAX_UPLOAD_BYTES + 1))


def test_default_year_moves_to_next_season_in_august():
    assert marker.default_year(date(2026, 7, 31)) == 2026
    assert marker.default_year(date(2026, 8, 1)) == 2027


# --- the pages ---


def upload(client, data: bytes, name="marker.zip", saeson=2027, mime=ZIP):
    page = client.get("/marker/import")
    return client.post(
        "/marker/import",
        data={"csrf_token": csrf_from(page), "saeson": str(saeson)},
        files={"fil": (name, data, mime)},
    )


def confirm(client, location, **form):
    page = client.get(location)
    data = {
        "csrf_token": csrf_from(page),
        "saeson": "2027",
        "marknr_felt": "MARKNR",
        "navn_felt": "MARKNAVN",
        **form,
    }
    return client.post(location.split("?")[0], data=data)


@pytest.fixture
def logged_in(client, user):
    login(client, user)
    return client


def test_import_flow_creates_fields_with_one_sub_area_each(logged_in, app_db):
    r = upload(logged_in, shapefile_zip())
    assert r.status_code == 303
    location = r.headers["location"]
    preview = logged_in.get(location)
    assert preview.status_code == 200
    # The fields were guessed from the column names, and nothing is saved yet.
    assert "selected>MARKNR" in preview.text and "selected>MARKNAVN" in preview.text
    assert "3 kan importeres" in preview.text and "18,50" in preview.text
    with Session(app_db) as db:
        assert db.scalar(select(func.count()).select_from(Mark)) == 0

    done = confirm(logged_in, location)
    assert done.status_code == 200 and "<strong>3</strong> nye marker" in done.text
    with Session(app_db) as db:
        versions = db.scalars(select(MarkVersion).where(MarkVersion.saeson == 2027)).all()
        assert sorted(float(v.areal_ha) for v in versions) == [2.5, 6.0, 10.0]
        for v in versions:
            parts = db.scalars(
                select(Dyrkningsomraade).where(Dyrkningsomraade.mark_version_id == v.id)
            ).all()
            assert len(parts) == 1 and float(parts[0].areal_ha) == float(v.areal_ha)
        assert db.scalar(select(func.count()).select_from(MarkImport)) == 0


def test_existing_fields_are_skipped_or_overwritten_never_silently(logged_in, app_db):
    confirm(logged_in, upload(logged_in, shapefile_zip()).headers["location"])
    bigger = [("1", "Bakken", rect(0, 0, 120, 1000))]  # 12 ha now

    location = upload(logged_in, shapefile_zip(bigger)).headers["location"]
    preview = logged_in.get(location).text
    assert "Findes allerede i 2027" in preview and 'value="spring_over" checked' in preview
    confirm(logged_in, location)  # default: skip
    with Session(app_db) as db:
        assert (
            float(db.scalar(select(MarkVersion.areal_ha).join(Mark).where(Mark.marknr == "1")))
            == 10.0
        )

    location = upload(logged_in, shapefile_zip(bigger)).headers["location"]
    done = confirm(logged_in, location, ved_konflikt="overskriv")
    assert "<strong>1</strong> opdateret" in done.text
    with Session(app_db) as db:
        mv = db.scalar(select(MarkVersion).join(Mark).where(Mark.marknr == "1"))
        part = db.scalar(select(Dyrkningsomraade).where(Dyrkningsomraade.mark_version_id == mv.id))
        assert float(mv.areal_ha) == 12.0 and float(part.areal_ha) == 12.0


def test_overwrite_does_not_touch_a_field_split_into_strips(logged_in, app_db):
    confirm(logged_in, upload(logged_in, shapefile_zip()).headers["location"])
    with Session(app_db) as db:
        mv = db.scalar(select(MarkVersion).join(Mark).where(Mark.marknr == "1"))
        db.add(
            Dyrkningsomraade(
                mark_version_id=mv.id,
                navn="1b",
                geometri=marker.ewkt(rect(0, 0, 10, 10)),
                sortering=1,
            )
        )
        db.commit()
    location = upload(logged_in, shapefile_zip([("1", "Bakken", rect(0, 0, 120, 1000))])).headers[
        "location"
    ]
    done = confirm(logged_in, location, ved_konflikt="overskriv")
    assert "er delt i 2 områder" in done.text


def test_rows_with_problems_are_shown_and_skipped(logged_in, app_db):
    data = geojson(
        [
            ({"marknr": "1"}, rect(0, 0, 100, 100)),
            ({"marknr": "2"}, rect(200, 0, 100, 100)),
            ({"marknr": "2"}, rect(400, 0, 100, 100)),
            ({"marknr": None}, rect(600, 0, 100, 100)),
            ({"marknr": "5"}, LINE),
            ({"marknr": "6"}, BOWTIE),
        ]
    )
    location = upload(logged_in, data, name="marker.geojson", mime="application/geo+json").headers[
        "location"
    ]
    preview = logged_in.get(location).text
    assert preview.count("marknummer 2 står 2 gange i filen") == 2
    assert "mangler marknummer" in preview and "er ikke en flade" in preview
    assert "repareret" in preview and "2 kan importeres" in preview
    done = confirm(logged_in, location, marknr_felt="marknr", navn_felt="")
    assert "<strong>2</strong> nye marker" in done.text
    assert "<strong>4</strong> sprunget over" in done.text


def test_bad_file_shows_message_on_upload_page(logged_in):
    r = upload(logged_in, shapefile_zip(with_prj=False))
    assert r.status_code == 400 and "koordinatsystem" in r.text


def test_another_user_cannot_see_or_confirm_my_import(logged_in, make_user, app_db):
    location = upload(logged_in, shapefile_zip()).headers["location"]
    other = make_user(navn="Bo", email="bo@example.com")
    bo = TestClient(app, base_url="https://testserver", follow_redirects=False)
    login(bo, other)
    assert bo.get(location).status_code == 404
    page = bo.get("/marker/import")
    r = bo.post(
        location, data={"csrf_token": csrf_from(page), "saeson": "2027", "marknr_felt": "MARKNR"}
    )
    assert r.status_code == 404
    with Session(app_db) as db:
        assert db.scalar(select(func.count()).select_from(Mark)) == 0


def test_field_list_shows_fields_and_total(logged_in):
    confirm(logged_in, upload(logged_in, shapefile_zip()).headers["location"])
    page = logged_in.get("/marker?saeson=2027").text
    # Natural sort: 1, 2, 10. Danish decimals.
    assert page.index(">Bakken<") < page.index(">Engen<") < page.index(">Kæret<")
    assert "10,00" in page and "6,00" in page and "2,50" in page
    assert "3 marker" in page and "18,50" in page


def test_field_api_returns_geojson_in_wgs84(logged_in):
    confirm(logged_in, upload(logged_in, shapefile_zip()).headers["location"])
    r = logged_in.get("/api/marker?saeson=2027")
    assert r.headers["content-type"] == "application/geo+json"
    fc = r.json()
    assert len(fc["features"]) == 3
    lon, lat = fc["features"][0]["geometry"]["coordinates"][0][0][0]
    assert 8 < lon < 13 and 54 < lat < 58  # Denmark
    assert sum(f["properties"]["areal_ha"] for f in fc["features"]) == 18.5


def test_empty_year_explains_how_to_get_fields(logged_in):
    page = logged_in.get("/marker?saeson=2027").text
    assert "Der er ingen marker for 2027" in page
