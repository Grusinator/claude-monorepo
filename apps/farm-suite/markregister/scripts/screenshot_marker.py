"""Screenshots of field import (T1.2) and the field list (T1.6), taken on the DEMO stack.

    docker compose -p mrdemo -f compose.yaml -f tests/compose.demo.yaml up -d --build --wait
    uv run python scripts/screenshot_marker.py

Uses a temporary demo user and docs/demo/demo-marker.zip; never the real database.
"""

import os
import sys
from pathlib import Path

# The demo stack's database, before anything reads the settings.
os.environ["MARKREGISTER_DATABASE_URL"] = (
    "postgresql+psycopg://markregister:markregister@127.0.0.1:5434/markregister"
)

import pyotp  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

sys.path.insert(0, str(Path(__file__).parent))
from demo_user import demo_user  # noqa: E402

APP = Path(__file__).resolve().parents[1]
OUT = APP / "docs" / "screenshots"
DEMO_FILE = APP / "docs" / "demo" / "demo-marker.zip"
URL = "http://127.0.0.1:8011"
VIEWPORTS = {"mobil": (390, 844), "desktop": (1280, 800)}


def main() -> None:
    with demo_user() as u, sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        second = {"mobil": lambda: pyotp.TOTP(u.secret).now(), "desktop": lambda: u.codes[0]}
        for label, (w, h) in VIEWPORTS.items():
            ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=2)
            page = ctx.new_page()

            def shot(name, page=page, label=label):
                path = OUT / f"{name}-{label}.png"
                page.screenshot(path=str(path), full_page=True)
                print(path)

            page.goto(f"{URL}/login")
            page.fill("input[name=email]", u.email)
            page.fill("input[name=kodeord]", u.password)
            page.click("button[type=submit]")
            page.fill("input[name=kode]", second[label]())
            page.click("button[type=submit]")
            page.wait_for_url(f"{URL}/bedrift")
            shot("t1.2-forside")
            page.goto(f"{URL}/marker?saeson=2027")
            if label == "mobil":
                shot("t1.6-markliste-tom")
            page.goto(f"{URL}/marker/import")
            shot("t1.2-upload")
            page.set_input_files("input[name=fil]", str(DEMO_FILE))
            page.click("main form button[type=submit]")
            page.wait_for_url("**/marker/import/*")
            shot("t1.2-forhaandsvisning")
            if label == "mobil":
                page.click("main form[method=post] button.primary")
                page.wait_for_load_state()
                shot("t1.2-resultat")
            page.goto(f"{URL}/marker?saeson=2027")
            shot("t1.6-markliste")
            ctx.close()
        browser.close()


if __name__ == "__main__":
    main()
