"""Notes with photo and position (D7)."""

import io

from PIL import Image
from shapely.geometry import Point
from sqlalchemy.orm import Session

from markregister import notater
from markregister.models import Notat
from tests.geofixtures import X0, Y0, to_wgs84
from tests.helpers import csrf_from
from tests.test_markside import crops, field  # noqa: F401, F811  (fixtures)


def _latlon(x, y):
    p = to_wgs84(Point(X0 + x, Y0 + y))
    return p.y, p.x


def _photo(w=4000, h=3000, gps=True) -> bytes:
    img = Image.new("RGB", (w, h), (90, 140, 60))
    exif = Image.Exif()
    if gps:
        exif[0x8825] = {1: "N", 2: (55.0, 30.0, 0.0), 3: "E", 4: (9.0, 10.0, 0.0)}  # GPS IFD
    exif[0x010F] = "Kamerafirma"
    out = io.BytesIO()
    img.save(out, "JPEG", exif=exif, quality=60)
    return out.getvalue()


def test_a_point_in_3b_links_the_note_to_3b(app_db, field):  # noqa: F811
    mark_id, _ = field
    with Session(app_db) as db:
        inside = notater.add(db, 2027, "Ukrudt", None, *_latlon(70, 500))
        outside = notater.add(db, 2027, "Ved vejen", None, *_latlon(500, 500))
        none = notater.add(db, 2027, "Husk kalk")
        db.commit()
        assert inside.mark_id == mark_id and inside.omraade_id is not None
        assert outside.mark_id is None and outside.omraade_id is None and outside.punkt is not None
        rows = {n.id: n for n in notater.notes(db, 2027)}
        assert rows[inside.id].sted == "3b"
        assert rows[outside.id].sted == "uden for markerne"
        assert rows[none.id].sted == "uden position"
        assert [n.id for n in notater.notes(db, 2027, mark_id)] == [inside.id]
        fc = notater.geojson(db, 2027)
        assert len(fc["features"]) == 2  # the note without a point is not on the map


def test_photo_is_scaled_and_has_no_exif():
    raw = _photo()
    assert Image.open(io.BytesIO(raw)).getexif().get(0x8825)
    small = notater.shrink_photo(raw)
    img = Image.open(io.BytesIO(small))
    assert max(img.size) == 2000 and img.format == "JPEG"
    assert not img.getexif() and "exif" not in img.info


def test_too_big_or_not_a_photo_is_refused():
    import pytest

    with pytest.raises(notater.NoteError, match="10 MB"):
        notater.shrink_photo(b"x" * (notater.MAX_PHOTO_BYTES + 1))
    with pytest.raises(notater.NoteError, match="ikke et billede"):
        notater.shrink_photo(b"not an image")


def test_note_page_map_and_log(client, app_db, field):  # noqa: F811
    mark_id, _ = field
    page = client.get("/notater?aar=2027")
    assert page.status_code == 200 and 'name="foto"' in page.text
    lat, lon = _latlon(70, 500)
    r = client.post(
        "/notater",
        data={"csrf_token": csrf_from(page), "aar": "2027", "tekst": "Snegle i 3b",
              "lat": str(lat), "lon": str(lon)},
        files={"foto": ("billede.jpg", _photo(800, 600), "image/jpeg")},
        follow_redirects=False,
    )  # fmt: skip
    assert r.status_code == 303 and "3b" in r.headers["location"]
    with Session(app_db) as db:
        note = db.query(Notat).one()
        assert note.foto and note.mark_id == mark_id
    page = client.get("/notater?aar=2027").text
    assert "Snegle i 3b" in page and f"/notater/{note.id}/foto" in page
    photo = client.get(f"/notater/{note.id}/foto")
    assert photo.status_code == 200 and photo.headers["content-type"] == "image/jpeg"
    fc = client.get("/api/notater?saeson=2027").json()
    assert fc["features"][0]["properties"]["sted"] == "3b"
    log = client.get(f"/drift?aar=2027&mark={mark_id}").text
    assert "Notat · 3b" in log and "Snegle i 3b" in log


def test_here_finds_the_area_at_the_position(client, field):  # noqa: F811
    """D8: a position inside 3b picks 3b; outside every field gives a message."""
    lat, lon = _latlon(70, 500)
    r = client.get(f"/api/her?saeson=2027&lat={lat}&lon={lon}")
    assert r.status_code == 200 and r.json()["navn"] == "3b" and r.json()["marknr"] == "3"
    lat, lon = _latlon(500, 500)
    r = client.get(f"/api/her?saeson=2027&lat={lat}&lon={lon}")
    assert r.status_code == 404 and "ikke i nogen" in r.json()["fejl"]
    assert client.get("/api/her?saeson=2027&lat=200&lon=0").status_code == 422
    page = client.get("/plan?aar=2027").text
    assert 'data-action="her"' in page
    steps = client.get(
        "/plan/trin?saeson=2027"
    ).text  # P10 (PO 2026-12-11): linked from step 3, not a tab
    assert "/plan/saedskifte?saeson=2027" in steps


def test_note_here_from_the_map_keeps_the_tapped_place(client, field):  # noqa: F811
    """O2: "Notat her" opens the note form with the tapped point and its area."""
    lat, lon = _latlon(10, 500)
    page = client.get(f"/notater?aar=2027&lat={lat}&lon={lon}").text
    assert "Sted fra kortet: 3a." in page and f'value="{lat:.6f}"' in page
    assert "data-geo-auto" not in page
    page = client.get("/notater?aar=2027").text
    assert "data-geo-auto" in page
