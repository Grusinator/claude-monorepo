"""D10: "Hvilken plante er det?" asks Pl@ntNet about a note's photos (PO 2026-12-09)."""

import io

import httpx
import pytest
from PIL import Image
from sqlalchemy.orm import Session

from markregister import notater
from markregister.adapters import plantnet
from markregister.models import NotatArtsbud
from tests.helpers import csrf_from
from tests.test_markside import crops, field  # noqa: F401, F811  (fixtures)
from tests.test_notater import _photo

ANSWER = {
    "results": [
        {"score": 0.71, "species": {"scientificNameWithoutAuthor": "Chenopodium album",
                                    "commonNames": ["Hvidmelet gåsefod", "Melet gåsefod"]}},
        {"score": 0.12, "species": {"scientificNameWithoutAuthor": "Atriplex patula",
                                    "commonNames": []}},
        {"score": 0.05, "species": {"scientificNameWithoutAuthor": "Polygonum aviculare",
                                    "commonNames": ["Vej-pileurt"]}},
        {"score": 0.01, "species": {"scientificNameWithoutAuthor": "Stellaria media",
                                    "commonNames": ["Fuglegræs"]}},
    ],
    "remainingIdentificationRequests": 487,
}  # fmt: skip


def fake(status=200, body=None, seen=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if isinstance(status, Exception):
            raise status
        return httpx.Response(status, json=body if body is not None else ANSWER)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_the_photos_go_without_exif_and_three_guesses_come_back():
    seen = []
    photo = notater.shrink_photo(_photo(800, 600))
    guesses, left = plantnet.identify([photo] * 7, "noeglen", fake(seen=seen))
    req = seen[0]
    assert req.method == "POST" and req.url.path == "/v2/identify/all"
    assert req.url.params["api-key"] == "noeglen" and req.url.params["lang"] == "da"
    body = req.content
    assert body.count(b'name="images"') == 5 and body.count(b'name="organs"') == 5  # at most five
    assert b"auto" in body and b"Exif" not in body
    assert [(g.latin, g.dansk, g.procent) for g in guesses] == [
        ("Chenopodium album", "Hvidmelet gåsefod", 71),
        ("Atriplex patula", None, 12),
        ("Polygonum aviculare", "Vej-pileurt", 5),
    ]
    assert left == 487


@pytest.mark.parametrize(
    ("status", "message"),
    [
        (404, "kendte ingen art"),
        (429, "500 opslag"),
        (500, "svarer ikke"),
        (httpx.ConnectTimeout("langsom"), "svarer ikke"),
        (401, "nøglen"),
    ],
)
def test_errors_say_what_went_wrong_without_the_key(status, message):
    with pytest.raises(plantnet.PlantNetError, match=message) as e:
        plantnet.identify([b"jpeg"], "noeglen", fake(status, body={"message": "x"}))
    assert "noeglen" not in str(e.value)


def test_a_note_without_photos_is_not_sent(app_db, field):  # noqa: F811
    with Session(app_db) as db:
        note = notater.add(db, 2027, "Husk kalk")
        with pytest.raises(notater.NoteError, match="ingen fotos"):
            notater.ask_plant(db, note.id, "noeglen", fake())


def test_guesses_are_kept_and_asking_again_replaces_them(app_db, field):  # noqa: F811
    with Session(app_db) as db:
        note = notater.add(db, 2027, "Ukrudt", foto=_photo(800, 600))
        notater.ask_plant(db, note.id, "noeglen", fake())
        notater.ask_plant(db, note.id, "noeglen", fake())
        db.flush()
        rows = db.query(NotatArtsbud).filter_by(notat_id=note.id).order_by(NotatArtsbud.nr).all()
        assert [(r.nr, r.latin, r.procent) for r in rows] == [
            (1, "Chenopodium album", 71),
            (2, "Atriplex patula", 12),
            (3, "Polygonum aviculare", 5),
        ]
        with pytest.raises(plantnet.PlantNetError):
            notater.ask_plant(db, note.id, "noeglen", fake(429))
        assert db.query(NotatArtsbud).filter_by(notat_id=note.id).count() == 3  # kept
        notater.delete(db, note.id)
        db.flush()
        assert db.query(NotatArtsbud).count() == 0


def test_the_button_on_the_notes_page(client, app_db, field, monkeypatch):  # noqa: F811
    from markregister.config import get_settings

    with Session(app_db) as db:
        note = notater.add(db, 2027, "Hvad er det?", foto=_photo(800, 600))
        db.commit()
        nid = note.id
    monkeypatch.setattr(get_settings(), "plantnet_api_key", "")
    assert "Hvilken plante?" not in client.get("/notater?aar=2027").text

    monkeypatch.setattr(get_settings(), "plantnet_api_key", "noeglen")
    sent = []
    monkeypatch.setattr(
        plantnet,
        "identify",
        lambda photos, key, http=None: sent.append(photos) or (plantnet.parse(ANSWER), 487),
    )
    page = client.get("/notater?aar=2027")
    assert "Hvilken plante?" in page.text and "noeglen" not in page.text
    r = client.post(
        f"/notater/{nid}/plante", data={"csrf_token": csrf_from(page), "aar": "2027"},
        follow_redirects=False,
    )  # fmt: skip
    assert r.status_code == 303 and "487" in r.headers["location"]
    img = Image.open(io.BytesIO(sent[0][0]))
    assert not img.getexif()
    page = client.get("/notater?aar=2027")
    assert "Hvidmelet gåsefod" in page.text and "Chenopodium album" in page.text
    assert "71 %" in page.text and "Spørg igen" in page.text

    def down(photos, key, http=None):
        raise plantnet.PlantNetError("Pl@ntNet svarer ikke lige nu. Prøv igen senere.")

    monkeypatch.setattr(plantnet, "identify", down)
    r = client.post(
        f"/notater/{nid}/plante", data={"csrf_token": csrf_from(page), "aar": "2027"},
        follow_redirects=False,
    )  # fmt: skip
    assert "fejl=" in r.headers["location"]
    assert "Hvidmelet gåsefod" in client.get("/notater?aar=2027").text  # the old answer stays
