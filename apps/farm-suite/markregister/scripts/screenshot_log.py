"""Browser check + screenshots of registering field work on a phone (T3.1, T4.1, T4.6), DEMO db.

App on 127.0.0.1:8011, MARKREGISTER_DATABASE_URL at markregister_demo (CLAUDE.md, "Map").
Fills in a sowing at 375 px, checks there is no horizontal scrolling, and that it is saved.
"""

import sys
from pathlib import Path

import pyotp
from playwright.sync_api import sync_playwright
from sqlalchemy import delete
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).parent))
from demo_user import demo_user  # noqa: E402
from screenshot_markside import OUT, URL, seed  # noqa: E402

from markregister import inputs  # noqa: E402
from markregister.config import get_settings  # noqa: E402
from markregister.db import get_engine  # noqa: E402
from markregister.models import Aktivitet, Input  # noqa: E402


def seed_inputs() -> None:
    with Session(get_engine()) as db:
        db.execute(delete(Aktivitet))
        db.execute(delete(Input))
        for t, navn, extra in [
            ("froe", "Hestebønner Fuego", {}),
            ("froe", "Vårbyg Laureate", {}),
            ("goedning", "NPK 21-3-10", {"n": "21", "p": "3", "k": "10"}),
            ("kalk", "Jordbrugskalk", {}),
        ]:
            inputs.create(db, inputs.parse_form(t, navn, "", **extra))
        db.commit()


def no_overflow(page, where):
    overflow = page.evaluate("document.documentElement.scrollWidth - innerWidth")
    assert overflow <= 0, f"{where}: {overflow}px horizontal overflow"


def main() -> None:
    if not get_settings().database_url.rstrip("/").endswith("_demo"):
        raise SystemExit("MARKREGISTER_DATABASE_URL must point at a *_demo database.")
    seed()
    seed_inputs()
    with demo_user() as u, sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        ctx = browser.new_context(viewport={"width": 375, "height": 812}, device_scale_factor=2)
        page = ctx.new_page()
        page.goto(f"{URL}/login")
        page.fill("input[name=email]", u.email)
        page.fill("input[name=kodeord]", u.password)
        page.click("main form button[type=submit]")
        page.fill("input[name=kode]", pyotp.TOTP(u.secret).now())
        page.click("main form button[type=submit]")
        page.wait_for_url(f"{URL}/bedrift")

        page.goto(f"{URL}/log/ny?saeson=2027")
        no_overflow(page, "trin 1")
        page.screenshot(path=str(OUT / "t4.1-trin1-mobil.png"), full_page=True)
        page.check("input[name=type][value=saaning]")
        page.select_option("select[name=mark]", label="3 · Mosen")
        page.click("main form button[type=submit]")
        page.wait_for_selector("input[name=dato]")
        page.uncheck("input[name=omraade] >> nth=2")  # sow 3a and 3b, not the clover grass 3c
        page.select_option("select[name=afgroede_kode]", label="Hestebønner (31)")
        page.fill("input[name=sort]", "Fuego")
        page.fill("input[name=udsaed_maengde]", "220")
        page.fill("input[name=raekkeafstand]", "50")
        page.select_option("select[name=input_id] >> nth=0", label="Hestebønner Fuego (kg)")
        page.fill("input[name=dosis] >> nth=0", "220")
        no_overflow(page, "trin 2")
        page.screenshot(path=str(OUT / "t4.1-saaning-mobil.png"), full_page=True)
        page.click("main form button.primary")
        page.wait_for_selector("text=Gemt")
        assert "9,00 ha" in page.content(), "3a + 3b = 4,80 + 4,20 ha"
        page.screenshot(path=str(OUT / "t4.1-gemt-mobil.png"), full_page=True)

        page.goto(f"{URL}/log?saeson=2027")
        no_overflow(page, "log")
        assert "Hestebønner Fuego: 220 kg/ha · i alt 1.980 kg" in page.content()
        page.screenshot(path=str(OUT / "t4.1-log-mobil.png"), full_page=True)
        page.goto(f"{URL}/inputs")
        no_overflow(page, "inputs")
        page.screenshot(path=str(OUT / "t3.1-inputs-mobil.png"), full_page=True)
        ctx.close()
        browser.close()
    print("ok")


if __name__ == "__main__":
    main()
