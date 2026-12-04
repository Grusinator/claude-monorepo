"""Screenshots of the map page (T1.4) against a DEMO database, never the real one.

    # separate demo database in the running DB server + the app on 127.0.0.1:8011, see CLAUDE.md
    uv run python scripts/screenshot_kort.py --url http://127.0.0.1:8011

MARKREGISTER_DATABASE_URL must point at the demo database (the script refuses the real one).
Also checks that the page has no horizontal scrolling at 375 px.
"""

import argparse
import sys
from pathlib import Path

import pyotp
from playwright.sync_api import sync_playwright
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demo_user import demo_user  # noqa: E402

from markregister import marker  # noqa: E402
from markregister.config import get_settings  # noqa: E402
from markregister.db import get_engine  # noqa: E402
from tests.geofixtures import rect  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"
DEMO_FIELDS = [
    ("1", "Bakken", rect(0, 0, 100, 1000)),
    ("2", "Engen", rect(200, 0, 200, 300)),
    ("3", "Mosen", rect(450, 0, 180, 420)),
    ("10", "Kæret", rect(700, 0, 50, 500)),
]


def seed() -> None:
    with Session(get_engine()) as db:
        for nr, navn, geom in DEMO_FIELDS:
            try:
                marker.create_field(db, 2027, nr, navn, geom, confirm_overlap=True)
            except marker.FieldError:
                pass  # already there from an earlier run
        db.commit()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8011")
    args = ap.parse_args()
    if not get_settings().database_url.rstrip("/").endswith("_demo"):
        raise SystemExit("MARKREGISTER_DATABASE_URL must point at a *_demo database.")
    seed()
    with demo_user() as u, sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        for label, (w, h), second in (
            ("mobil", (375, 812), lambda: pyotp.TOTP(u.secret).now()),
            ("desktop", (1280, 800), lambda: u.codes[0]),
        ):
            ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=2)
            page = ctx.new_page()
            page.goto(f"{args.url}/login")
            page.fill("input[name=email]", u.email)
            page.fill("input[name=kodeord]", u.password)
            page.click("main form button[type=submit]")
            page.fill("input[name=kode]", second())
            page.click("main form button[type=submit]")
            page.wait_for_url(f"{args.url}/")
            page.goto(f"{args.url}/bedrift/tegn?saeson=2027")
            page.wait_for_selector("#kort[data-antal='4']")
            labels = page.locator(".marklabel").count()
            overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
            print(f"{label}: {labels} labels, horizontal overflow {overflow}px")
            assert labels == 4 and overflow <= 0
            page.wait_for_timeout(1500)  # let the tiles load
            if get_settings().datafordeler_api_key:
                # The orthophoto comes through the app; check that its tiles really loaded.
                photos = page.evaluate(
                    "[...document.querySelectorAll('img.leaflet-tile')]"
                    ".filter(i => i.src.includes('/kort/luftfoto/') && i.naturalWidth > 0).length"
                )
                print(f"{label}: {photos} orthophoto tiles loaded")
                assert photos > 0
            page.screenshot(path=str(OUT / f"t1.4-kort-{label}.png"))
            # Edit mode: open a field and press "Ret grænse".
            page.locator("path.leaflet-interactive").first.click()
            page.get_by_role("button", name="Ret grænse").click()
            page.wait_for_selector("#ret-panel:not([hidden])")
            page.screenshot(path=str(OUT / f"t1.4-ret-graense-{label}.png"), full_page=True)
            print(OUT / f"t1.4-kort-{label}.png")
            ctx.close()
        browser.close()


if __name__ == "__main__":
    main()
