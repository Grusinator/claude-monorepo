"""Screenshots of the farm pages (B6, B1, address, fields per season) on a DEMO database.

Run the app with scripts/demo_server.py (fake SGAV and Datafordeler, real orthophoto) and
MARKREGISTER_DATABASE_URL at markregister_demo. The data is the tests' anonymised answers:
CVR 12345678, coordinates moved 130 km south, so the fields do not match the orthophoto.
Fields 15-0 and 15-1 are let out (reported under another CVR).
"""

import sys
from pathlib import Path

import pyotp
from playwright.sync_api import sync_playwright
from sqlalchemy import delete
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demo_user import demo_user  # noqa: E402

from markregister import afgroeder, ejendom  # noqa: E402
from markregister.config import get_settings  # noqa: E402
from markregister.db import get_engine  # noqa: E402
from markregister.models import Aktivitet, FaellesskemaMark, Jordstykke, Mark  # noqa: E402
from tests import fakes  # noqa: E402
from tests.test_ejendom import CVR, KEY, matrikel_transport  # noqa: E402
from tests.test_ejendom_kandidater import field_point  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"
URL = "http://127.0.0.1:8011"


def seed_cached() -> None:
    with Session(get_engine()) as db:
        afgroeder.import_file(db, None)
        for t in (Aktivitet, Jordstykke, FaellesskemaMark, Mark):
            db.execute(delete(t))
        ejendom.set_farm(db, "Demogården", CVR)
        ejendom.fetch_reported(db, CVR, [2026, 2025], fakes.sgav())  # 15-0/15-1 let out
        xy = field_point("15-0")
        ejendom.set_address(db, KEY, fakes.ADDRESS_ID, fakes.dar(xy))
        ejendom.property_from_address(db, KEY, fakes.matrikel())
        db.commit()


def seed_imported() -> None:
    with Session(get_engine()) as db:
        ejendom.import_reported(db, CVR, [2026, 2025])
        ejendom.fetch_parcels(db, KEY, matrikel_transport())
        db.commit()


def main() -> None:
    if not get_settings().database_url.rstrip("/").endswith("_demo"):
        raise SystemExit("MARKREGISTER_DATABASE_URL must point at a *_demo database.")
    seed_cached()
    with demo_user() as u, sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        pages = {}
        for label, (w, h), second in (
            ("mobil", (390, 844), lambda: pyotp.TOTP(u.secret).now()),
            ("desktop", (1280, 800), lambda: u.codes[0]),
        ):
            ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=2)
            page = ctx.new_page()
            page.goto(f"{URL}/login")
            page.fill("input[name=email]", u.email)
            page.fill("input[name=kodeord]", u.password)
            page.click("main form button[type=submit]")
            page.fill("input[name=kode]", second())
            page.click("main form button[type=submit]")
            page.wait_for_url(f"{URL}/bedrift")
            pages[label] = (ctx, page, w)

        def shoot(name, path, full=True, wait=None):
            for label, (_, page, w) in pages.items():
                resp = page.goto(URL + path)
                status = resp and resp.status
                assert status == 200, f"{path}: HTTP {status}"
                if wait:
                    page.wait_for_selector(wait)
                    page.wait_for_timeout(1500)
                overflow = page.evaluate("document.documentElement.scrollWidth - innerWidth")
                assert overflow <= 0, f"{path}: {overflow}px horizontal overflow at {w}px"
                out = OUT / f"{name}-{label}.png"
                page.screenshot(path=str(out), full_page=full)
                print(out)

        shoot("b6-bedrift", "/bedrift", wait="#cvrkort .leaflet-tile-loaded")
        shoot("b1-ejendom-fra-adresse", "/bedrift/ejendom", wait="#ejendomskort[data-antal]")
        shoot(
            "b6-marker-pr-aar",
            "/bedrift/marker?aar=2026",
            full=False,
            wait="#kandidatkort[data-antal]",
        )
        for label, (_, page, _) in pages.items():
            # tap the let-out field 15-0, then add it
            page.evaluate(
                "document.getElementById('kandidatkort').kandidater.getLayers()"
                ".find(l => l.feature.properties.marknr === '15-0').fire('click')"
            )
            page.wait_for_selector(".leaflet-popup button")
            page.screenshot(path=str(OUT / f"b6-marker-pr-aar-popup-{label}.png"))
            page.click(".leaflet-popup button")
            for _ in range(50):  # wait_for_function needs eval, which our CSP forbids
                said = page.evaluate("document.getElementById('kandidatbesked').textContent")
                if "lagt ind som mark" in said or "findes allerede" in said:
                    break
                page.wait_for_timeout(200)
            print(label, said)
            page.wait_for_timeout(800)
            page.screenshot(path=str(OUT / f"b6-marker-pr-aar-lagt-ind-{label}.png"))
            print(OUT / f"b6-marker-pr-aar-lagt-ind-{label}.png")
        shoot("b6-faellesskema-preview", "/bedrift/faellesskema?vis=2026&vis=2025")
        seed_imported()
        shoot("b6-markliste-2026", "/marker?saeson=2026")
        shoot("b1-ejendom", "/bedrift/ejendom", wait="#ejendomskort[data-antal]")
        for _, page, _ in pages.values():  # the fields are drawn on top of the parcels
            assert page.locator("#ejendomskort path.leaflet-interactive").count() > 0
        for ctx, _, _ in pages.values():
            ctx.close()
        browser.close()


if __name__ == "__main__":
    main()
