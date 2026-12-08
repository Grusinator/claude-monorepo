"""D9: the camera. A photo is kept on the phone at once and sent when there is a connection."""

import re
import threading
import time
import uuid
from datetime import date, timedelta

import pytest
import uvicorn
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister import notater
from markregister.models import AuditLog, Notat, NotatFoto
from tests.helpers import allow_code_reuse, code_for, csrf_from
from tests.test_markside import crops, field  # noqa: F401 - fixtures
from tests.test_notater import _latlon, _photo
from tests.test_soegeliste import browser  # noqa: F401 - the fixture

FARM = re.compile(r'data-bedrift="(\d+)"')


@pytest.fixture
def send(client, field):  # noqa: F811
    page = client.get("/kamera")
    assert page.status_code == 200
    farm = FARM.search(page.text).group(1)
    headers = {"x-csrf-token": csrf_from(page)}

    def _send(uid=None, photos=1, **data):
        files = [
            (
                "fotos",
                (p if isinstance(p, str) else str(uuid.uuid4()), _photo(400, 300), "image/jpeg"),
            )
            for p in (photos if isinstance(photos, list) else range(photos))
        ]
        body = {"klient_uuid": uid or str(uuid.uuid4()), "bedrift_id": farm, "aar": "2027",
                "dato": date.today().isoformat(), **data}  # fmt: skip
        return client.post("/api/notater", data=body, files=files, headers=headers)

    return _send


def test_a_note_with_photos_topic_place_and_the_day_it_was_taken(client, app_db, send):
    lat, lon = _latlon(70, 500)
    taken = date.today() - timedelta(days=2)
    r = send(photos=3, lat=str(lat), lon=str(lon), dato=taken.isoformat(), emne="sygdom",
             tekst="Gule pletter")  # fmt: skip
    assert r.status_code == 200 and r.json()["sted"] == "3b"
    with Session(app_db) as db:
        note = db.scalar(select(Notat))
        assert (note.dato, note.emne, note.tekst) == (taken, "sygdom", "Gule pletter")
        assert len(note.fotos) == 3
        assert db.scalar(select(AuditLog).where(AuditLog.handling == "notat_oprettet"))
        ids = [f.id for f in note.fotos]
    page = client.get("/notater?aar=2027").text
    assert all(f"/notater/foto/{i}" in page for i in ids) and "Sygdom" in page
    for i in ids:
        assert client.get(f"/notater/foto/{i}").headers["content-type"] == "image/jpeg"
    assert client.get("/notater/foto/999999").status_code == 404


def test_five_photos_at_most(app_db, send):
    assert send(photos=5).status_code == 200
    r = send(photos=6)
    assert r.status_code == 422 and "højst 5" in r.json()["detail"]
    with Session(app_db) as db:
        assert db.scalar(select(func.count()).select_from(Notat)) == 1


def test_sent_twice_is_one_note_and_nothing_is_lost(app_db, send):
    """The connection dropped before the answer; or text and a photo came after it was sent."""
    uid, first, second = (str(uuid.uuid4()) for _ in range(3))
    a = send(uid, [first])
    b = send(uid, [first, second], tekst="Kom senere", emne="vand")
    assert a.json()["id"] == b.json()["id"]
    c = send(uid, [first])  # an old copy does not empty the text
    assert c.status_code == 200
    with Session(app_db) as db:
        note = db.scalars(select(Notat)).one()
        assert (note.tekst, note.emne) == ("Kom senere", "vand") and len(note.fotos) == 2


def test_refused_with_a_reason(client, app_db, send):
    assert send(bedrift_id="999").status_code == 409  # taken while working in another farm
    assert send(emne="rumskib").status_code == 422
    assert send(photos=0).status_code == 422
    page = client.get("/kamera")
    r = client.post(
        "/api/notater",
        data={"klient_uuid": str(uuid.uuid4()), "bedrift_id": FARM.search(page.text).group(1),
              "aar": "2027", "dato": "2026-12-08"},
        files=[("fotos", (str(uuid.uuid4()), b"not a photo", "image/jpeg"))],
        headers={"x-csrf-token": csrf_from(page)},
    )  # fmt: skip
    assert r.status_code == 422 and "ikke et billede" in r.json()["detail"]
    with Session(app_db) as db:
        assert db.scalar(select(func.count()).select_from(Notat)) == 0


def test_text_and_topic_are_changed_afterwards(client, app_db, send):
    note_id = send().json()["id"]
    page = client.get("/notater?aar=2027")
    token = csrf_from(page)
    form = {"csrf_token": token, "aar": "2027", "tekst": "Det var snegle", "emne": "skadedyr"}
    r = client.post(f"/notater/{note_id}/ret", data=form)
    assert r.status_code == 303
    with Session(app_db) as db:
        note = db.get(Notat, note_id)
        assert (note.tekst, note.emne) == ("Det var snegle", "skadedyr") and note.fotos
        log = db.scalar(select(AuditLog).where(AuditLog.handling == "notat_rettet"))
        assert log.foer["tekst"] == "" and log.efter["tekst"] == "Det var snegle"
    assert client.post("/notater/999999/ret", data=form).status_code == 404


def test_photos_are_deleted_with_the_note_and_hidden_from_other_farms(app_db, send, app_engine):
    from sqlalchemy import text

    from markregister.db import use_farm

    send(photos=2)
    with Session(app_db) as db:
        farm = db.scalar(select(Notat.bedrift_id))
    with Session(app_engine) as db:
        use_farm(db, farm + 1, None)
        assert db.scalar(text("SELECT count(*) FROM notat_foto")) == 0
        use_farm(db, farm, None)
        assert db.scalar(text("SELECT count(*) FROM notat_foto")) == 2
    with Session(app_db) as db:
        notater.delete(db, db.scalar(select(Notat.id)))
        db.commit()
        assert db.scalar(select(func.count()).select_from(NotatFoto)) == 0


def test_the_camera_is_one_tap_away(client, field):  # noqa: F811
    for path in ("/idag", "/drift", "/notater"):
        assert "data-kamera" in client.get(path).text, path
    manifest = client.get("/manifest.webmanifest").json()
    assert "/kamera" in [s["url"] for s in manifest["shortcuts"]]
    assert 'href="/kamera"' in client.get("/offline").text


# --- in the browser, with the real service worker ---


@pytest.fixture
def phone(browser, client, field, user, app_db, tmp_path):  # noqa: F811
    """A phone in 3b, logged in to a running server (localhost counts as secure)."""
    from markregister.main import app

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    url = f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    lat, lon = _latlon(70, 500)
    ctx = browser.new_context(
        viewport={"width": 390, "height": 844}, has_touch=True, permissions=["geolocation"],
        geolocation={"latitude": lat, "longitude": lon, "accuracy": 8}, base_url=url,
    )  # fmt: skip
    page = ctx.new_page()
    page.set_default_timeout(10_000)
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.file = tmp_path / "IMG_1.jpg"
    page.file.write_bytes(_photo(4000, 3000))
    allow_code_reuse(app_db, user)
    page.goto("/login")
    page.fill("input[name=email]", user.email)
    page.fill("input[name=kodeord]", user.password)
    page.click("main form button[type=submit]")
    page.fill("input[name=kode]", code_for(user.secret))
    page.click("main form button[type=submit]")
    page.wait_for_url("**/idag")
    yield page
    ctx.close()
    server.should_exit = True
    thread.join(10)


def shoot(page):
    page.locator("input[data-kamera]").first.set_input_files(page.file)


def wait_notes(app_db, n, seconds=10):
    end = time.time() + seconds
    while time.time() < end:
        with Session(app_db) as db:
            if db.scalar(select(func.count()).select_from(Notat)) == n:
                return
        time.sleep(0.1)
    raise AssertionError(f"not {n} notes")


def waiting(page):
    return page.evaluate("() => window.mrNoter.alle().then((l) => l.length)")


def test_take_photos_write_and_finish(phone, app_db):
    shoot(phone)  # from the top bar of I dag
    phone.wait_for_url("**/kamera")
    draft = phone.locator("#kladde")
    draft.wait_for()
    assert waiting(phone) == 1  # safe on the phone before anything is written
    for n in range(2, 6):
        draft.locator("input[data-kamera]").set_input_files(phone.file)
        phone.wait_for_function(
            "(n) => document.querySelectorAll('#kladde canvas').length === n", arg=n
        )
    assert draft.locator("input[data-kamera]").is_disabled()  # five is the most
    draft.get_by_label("Ukrudt").check()
    draft.locator("textarea").fill("Agertidsel")
    phone.wait_for_function(
        "() => document.querySelector('[data-sted]').textContent.includes('8 m')"
    )
    draft.get_by_role("button", name="Færdig").click()
    phone.get_by_text("Gemt i 3b").wait_for()
    assert waiting(phone) == 0 and phone.errors == []
    with Session(app_db) as db:
        note = db.scalars(select(Notat)).one()
        assert (note.tekst, note.emne, len(note.fotos)) == ("Agertidsel", "ukrudt", 5)
        assert note.dato == date.today() and note.saeson == 2027


def test_without_a_connection_the_photo_waits_and_is_sent_later(phone, app_db):
    phone.wait_for_function("() => caches.match('/kamera').then((r) => !!r)")
    phone.evaluate("() => navigator.serviceWorker.ready")
    phone.wait_for_function("() => !!navigator.serviceWorker.controller")
    phone.context.set_offline(True)
    phone.goto("/kamera")
    shoot(phone)
    phone.locator("#kladde textarea").fill("Vand i hjørnet")
    phone.wait_for_function(
        "() => document.querySelector('[data-sted]').textContent.includes('8 m')"
    )
    phone.get_by_role("button", name="Færdig").click()
    phone.get_by_text("1 notat venter").wait_for()
    phone.goto("/kamera")  # closed and opened again: still there
    phone.get_by_text("1 notat venter").wait_for()
    phone.context.set_offline(False)
    phone.get_by_text("Gemt i 3b").wait_for()
    wait_notes(app_db, 1)
    assert waiting(phone) == 0 and phone.errors == []


def test_a_photo_nobody_wrote_on_is_sent_by_any_page(phone, app_db):
    shoot(phone)
    phone.locator("#kladde").wait_for()
    phone.goto("/idag")
    phone.wait_for_timeout(500)
    wait_notes(app_db, 0)  # still being written on
    phone.goto("/kamera")
    phone.locator("#kladde canvas").wait_for()  # and can be continued
    phone.evaluate(
        "() => window.mrNoter.alle().then(([n]) =>"
        " window.mrNoter.gem({ ...n, rettet: n.rettet - 11 * 60000 }))"
    )
    phone.goto("/idag")
    wait_notes(app_db, 1)


def test_a_photo_can_be_thrown_away(phone, app_db):
    shoot(phone)
    phone.locator("#kladde").wait_for()
    phone.on("dialog", lambda d: d.accept())
    phone.get_by_role("button", name="Kassér").click()
    phone.locator("#kladde").wait_for(state="hidden")
    assert waiting(phone) == 0
    wait_notes(app_db, 0)


def test_another_users_photos_stay_until_that_user_is_back(phone, app_db):
    shoot(phone)
    phone.locator("#kladde").wait_for()
    phone.evaluate(
        "() => window.mrNoter.alle().then(([n]) =>"
        " window.mrNoter.gem({ ...n, klar: true, bruger: '999' }))"
    )
    phone.goto("/kamera")
    phone.get_by_text("en anden bruger eller bedrift").wait_for()
    assert waiting(phone) == 1
    wait_notes(app_db, 0)


def test_a_file_that_is_not_a_photo_says_so(phone, tmp_path):
    phone.goto("/kamera")
    bad = tmp_path / "x.jpg"
    bad.write_bytes(b"not a photo")
    phone.locator("input[data-kamera]").first.set_input_files(bad)
    phone.get_by_text("kan ikke læses som et billede").wait_for()
    assert waiting(phone) == 0
