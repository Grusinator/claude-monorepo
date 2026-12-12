"""Screenshots of the farm overview and the field-year editor on a DEMO database.

Run the app with scripts/demo_server.py (fake SGAV and Datafordeler, real orthophoto) and
MARKREGISTER_DATABASE_URL at markregister_demo. Anonymised test data: CVR 12345678, fields moved
130 km south, 15-0 and 15-1 reported by another farm (let out).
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
from tests.test_ejendom_kandidater import field_point  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"
URL = "http://127.0.0.1:8011"


def seed() -> None:
    with Session(get_engine()) as db:
        afgroeder.import_file(db, None)
        for t in (Aktivitet, Jordstykke, FaellesskemaMark, Mark):
            db.execute(delete(t))
        ejendom.set_farm(db, "Demogården", fakes.OWN)
        ejendom.set_address(db, "demo", fakes.ADDRESS_ID, fakes.dar(field_point("13-0")))
        db.commit()


def wait_text(page, element_id: str, *texts: str) -> str:
    """Poll (wait_for_function needs eval, which our CSP forbids)."""
    for _ in range(60):
        said = page.evaluate(f"document.getElementById('{element_id}').textContent")
        if any(t in said for t in texts):
            return said
        page.wait_for_timeout(200)
    raise AssertionError(f"#{element_id}: {said!r}")


def main() -> None:
    if not get_settings().database_url.rstrip("/").endswith("_demo"):
        raise SystemExit("MARKREGISTER_DATABASE_URL must point at a *_demo database.")
    seed()
    with demo_user() as u, sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        for label, (w, h), second in (
            ("mobil", (390, 844), lambda: pyotp.TOTP(u.secret).now()),
            ("desktop", (1280, 900), lambda: u.codes[0]),
        ):
            if label == "desktop":
                seed()  # start again, so both sizes show the same steps
            ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=2)
            page = ctx.new_page()
            page.goto(f"{URL}/login")
            page.fill("input[name=email]", u.email)
            page.fill("input[name=kodeord]", u.password)
            page.click("main form button[type=submit]")
            page.fill("input[name=kode]", second())
            page.click("main form button[type=submit]")
            page.wait_for_url(f"{URL}/bedrift")

            def shot(name, full=False, page=page, label=label, w=w):
                overflow = page.evaluate("document.documentElement.scrollWidth - innerWidth")
                assert overflow <= 0, f"{name}: {overflow}px horizontal overflow at {w}px"
                page.screenshot(path=str(OUT / f"{name}-{label}.png"), full_page=full)
                print(OUT / f"{name}-{label}.png")

            page.goto(f"{URL}/bedrift")
            shot("markaar-oversigt-tom")
            page.goto(f"{URL}/bedrift/markaar/ny")
            shot("markaar-ny")
            page.click("#nytaar button[type=submit]")
            page.wait_for_selector("#markaarkort[data-antal]")
            page.wait_for_timeout(1200)
            shot("markaar-editor", full=True)
            page.click(".filters summary")
            page.click("#vaelgcvr")  # the own CVR is filled in: select all its fields
            wait_text(page, "valgtinfo", "10 marker valgt")
            page.evaluate(
                "[...document.getElementById('markaarkort').kandidater.values()]"
                ".find(x => x.p.marknr === '15-0').layer.fire('click')"
            )
            said = wait_text(page, "valgtinfo", "11 marker valgt")  # only 15-0, not 15-1
            print(label, said)
            page.wait_for_timeout(1200)
            shot("markaar-editor-valgt", full=True)
            page.click("#gemmarkaar")
            print(label, wait_text(page, "markaarbesked", "Lagt ind"))
            page.goto(f"{URL}/bedrift")
            page.wait_for_selector("#oversigtskort[data-antal]")
            page.wait_for_timeout(1500)
            shot("markaar-oversigt", full=True)
            ctx.close()
        browser.close()


if __name__ == "__main__":
    main()
