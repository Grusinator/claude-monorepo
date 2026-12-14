"""Check in Edge that the map view follows when switching year and page (DEMO database).

Run the app with scripts/demo_server.py and MARKREGISTER_DATABASE_URL at markregister_demo.
"""

import sys
from pathlib import Path

import pyotp
from playwright.sync_api import sync_playwright
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demo_user import demo_user  # noqa: E402
from screenshot_plan import seed  # noqa: E402

from markregister import markaar  # noqa: E402
from markregister.db import get_engine  # noqa: E402
from tests import fakes  # noqa: E402
from tests.test_markaar import wgs_box  # noqa: E402

URL = "http://127.0.0.1:8011"


def center(page, element_id: str, var: str) -> tuple[float, float, int]:
    return tuple(
        page.evaluate(
            f"(() => {{ const m = document.getElementById('{element_id}').{var};"
            " const c = m.getCenter(); return [c.lat, c.lng, m.getZoom()]; })()"
        )
    )


def main() -> None:
    seed()
    with Session(get_engine()) as db:  # a second season to switch to
        geo = markaar.candidates_in_box(db, 2026, 2026, wgs_box(), fakes.sgav())
        markaar.save(
            db, 2026, [f["properties"]["id"] for f in geo["features"]][:5], [], fakes.sgav()
        )
        db.commit()
    with demo_user() as u, sync_playwright() as p:
        page = p.chromium.launch(channel="msedge").new_page(viewport={"width": 390, "height": 844})
        page.goto(f"{URL}/login")
        page.fill("input[name=email]", u.email)
        page.fill("input[name=kodeord]", u.password)
        page.click("main form button[type=submit]")
        page.fill("input[name=kode]", pyotp.TOTP(u.secret).now())
        page.click("main form button[type=submit]")
        page.wait_for_url(f"{URL}/bedrift")
        page.goto(f"{URL}/plan?aar=2027")
        page.wait_for_selector("#plankort[data-antal]")
        page.evaluate(
            "(() => { const p = document.getElementById('plankort').plan;"
            " const a = [...p.areas.values()].find(a => a.p.navn === '15-0');"
            " p.map.setView(a.layer.getBounds().getCenter(), 17); })()"
        )
        page.wait_for_timeout(600)
        before = center(page, "plankort", "plan.map")
        page.select_option("select[name=aar]", "2026")  # autosubmit: the page reloads
        page.wait_for_url("**/plan?aar=2026")
        page.wait_for_selector("#plankort[data-antal]")
        page.wait_for_timeout(800)
        after = center(page, "plankort", "plan.map")
        print("plan 2027:", before, "-> plan 2026:", after)
        assert (
            abs(before[0] - after[0]) < 1e-5
            and abs(before[1] - after[1]) < 1e-5
            and before[2] == after[2]
        )
        page.goto(f"{URL}/bedrift?aar=2026")
        page.wait_for_selector("#oversigtskort[data-antal]")
        page.wait_for_timeout(800)
        overview = center(page, "oversigtskort", "kort")
        print("oversigt 2026:", overview)
        assert abs(overview[0] - after[0]) < 1e-5 and overview[2] == after[2]
        print("ok: the view follows")


if __name__ == "__main__":
    main()
