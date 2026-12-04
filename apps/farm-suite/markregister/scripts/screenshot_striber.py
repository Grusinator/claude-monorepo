"""Browser check + screenshots of splitting a field with a drawn line and merging (T1.9).

Runs against a DEMO database (see CLAUDE.md, "Map"): the app on 127.0.0.1:8011 and
MARKREGISTER_DATABASE_URL pointing at markregister_demo.

    uv run python scripts/screenshot_striber.py
"""

import argparse
import sys
from pathlib import Path

import pyotp
from playwright.sync_api import expect, sync_playwright
from sqlalchemy import delete
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demo_user import demo_user  # noqa: E402

from markregister import marker  # noqa: E402
from markregister.config import get_settings  # noqa: E402
from markregister.db import get_engine  # noqa: E402
from markregister.models import Mark  # noqa: E402
from tests.geofixtures import rect  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"


def seed() -> None:
    with Session(get_engine()) as db:
        db.execute(delete(Mark))  # demo database only (checked in main)
        marker.create_field(db, 2027, "3", "Mosen", rect(0, 0, 240, 600), confirm_overlap=True)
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
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
        page = ctx.new_page()
        page.goto(f"{args.url}/login")
        page.fill("input[name=email]", u.email)
        page.fill("input[name=kodeord]", u.password)
        page.click("main form button[type=submit]")
        page.fill("input[name=kode]", pyotp.TOTP(u.secret).now())
        page.click("main form button[type=submit]")
        page.wait_for_url(f"{args.url}/")
        page.goto(f"{args.url}/bedrift/tegn?saeson=2027")
        page.wait_for_selector("#kort[data-antal='1']")
        page.wait_for_timeout(800)

        field = page.locator("path.leaflet-interactive").first
        field.click()
        page.get_by_role("button", name="Del mark").click()
        expect(page.locator("#del-panel")).to_be_visible()

        # A line from just above the top edge to just below the bottom edge, 35 % across.
        box = field.bounding_box()
        x = box["x"] + box["width"] * 0.35
        page.mouse.click(x, box["y"] - 6)
        page.mouse.dblclick(x, box["y"] + box["height"] + 6)
        expect(page.locator("#del-panel [data-field='striber'] li")).to_have_count(2)
        strips = page.locator("#del-panel [data-field='striber'] li").all_inner_texts()
        print("preview:", strips)
        page.screenshot(path=str(OUT / "t1.9-del-forhaandsvisning-mobil.png"), full_page=True)

        page.get_by_role("button", name="Gem opdeling").click()
        page.wait_for_selector("#kort[data-striber='2']")
        print("saved:", page.locator("#besked").inner_text())
        page.wait_for_timeout(500)
        page.screenshot(path=str(OUT / "t1.9-delt-mobil.png"), full_page=True)

        field.click()
        page.get_by_role("button", name="Flet striber").click()
        expect(page.locator("#flet-panel")).to_be_visible()
        for label in page.locator(".leaflet-overlay-pane path.leaflet-interactive").all()[1:]:
            label.click()
        page.screenshot(path=str(OUT / "t1.9-flet-mobil.png"), full_page=True)
        page.get_by_role("button", name="Flet valgte").click()
        page.wait_for_selector("#kort[data-striber='0']")
        print("merged:", page.locator("#besked").inner_text())
        ctx.close()
        browser.close()


if __name__ == "__main__":
    main()
