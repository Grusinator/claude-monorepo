"""P10 screenshots: farming form, machines with ha/hour and diesel, the field plan with locks and
assumed figures, the nitrogen curve page with a fit, and the templates (DEMO database, fresh).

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
from screenshot_plan import S, seed  # noqa: E402

from markregister import marker, maskiner  # noqa: E402
from markregister.db import get_engine  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"
URL = "http://127.0.0.1:8011"
POINTS = "0; 3,1\n40; 4,0\n80; 4,9\n120; 5,6\n160; 5,9\n200; 6,0\n240; 5,9"


def add_data() -> None:
    with Session(get_engine()) as db:
        marker.default_farm(db).dyrkningsformer = ["oekologisk"]
        if maskiner.active(db):  # already there from an earlier run
            db.commit()
            return
        for args in (
            ("IH 844", "traktor", "", "", "", "", "1982"),
            ("Kverneland 3-furet", "plov", "1,2", "22", "", "6", "", "450", "0,6", "14", ""),
            ("Stubharve 4 m", "harve", "4", "10", "nej", "10", ""),
            ("Mejetærsker (maskinstation)", "mejetaersker", *[""] * 8, "1.100"),
        ):
            maskiner.create(db, maskiner.parse_form(*args))
        db.commit()


def main() -> None:
    seed()
    add_data()
    with demo_user() as u, sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        for label, (w, h), code in (
            ("mobil", (390, 844), lambda: pyotp.TOTP(u.secret).now()),
            ("desktop", (1440, 900), lambda: u.codes[0]),
        ):
            ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=2)
            page = ctx.new_page()
            page.goto(f"{URL}/login")
            page.fill("input[name=email]", u.email)
            page.fill("input[name=kodeord]", u.password)
            page.click("main form button[type=submit]")
            page.fill("input[name=kode]", code())
            page.click("main form button[type=submit]")
            page.wait_for_url(f"{URL}/idag")

            def shot(name, full=True, page=page, label=label, w=w):
                overflow = page.evaluate("document.documentElement.scrollWidth - innerWidth")
                assert overflow <= 0, f"{name}: {overflow}px horizontal overflow at {w}px"
                page.screenshot(path=str(OUT / f"{name}-{label}.png"), full_page=full)
                print(OUT / f"{name}-{label}.png")

            page.goto(f"{URL}/bedrift/oplysninger")
            form_shot = OUT / f"p10-dyrkningsform-{label}.png"
            page.locator("#dyrkningsform").screenshot(path=str(form_shot))
            page.goto(f"{URL}/maskiner")
            shot("p10-maskiner")
            page.goto(f"{URL}/bedrift/markplan?saeson={S}")
            shot("p10-markplan")
            page.goto(f"{URL}/viden/kvaelstofkurver?afgroede=vinterhvede&form=oeko")
            shot("p10-kvaelstofkurve-antaget")
            page.fill("textarea[name=punkter]", POINTS)
            page.fill("input[name=note]", "Eksempel")
            page.click("button[value=vis]")
            page.wait_for_load_state()
            assert "R²" in page.content()
            shot("p10-kvaelstofkurve-tilpasset")
            page.goto(f"{URL}/plan/trin?saeson={S}")
            shot("p10-trin")
            page.click("button[value=lav]")
            page.wait_for_selector("text=kørsler lavet")
            if page.locator("button[value='godkend:1']").count():
                page.click("button[value='godkend:1']")
                page.wait_for_selector("text=er godkendt")
            shot("p10-trin-lavet", full=False)
            page.goto(f"{URL}/plan/bord?saeson={S}")
            page.locator("tr.panelrow summary").first.click()
            first = page.locator("select[name^=kode_]").first
            first.select_option(value="3")
            page.wait_for_selector("text=ikke gemt")
            page.locator("tr.panelrow summary").first.click()
            shot("p10-bord")
            page.click("button[value=foreslaa]")
            page.wait_for_selector("text=Forslag fra beregneren")
            page.locator("text=Forslag fra beregneren").scroll_into_view_if_needed()
            shot("p10-bord-forslag", full=False)
            page.goto(f"{URL}/plan/skabeloner")
            page.click("main .workcard details >> nth=0")
            shot("p10-skabeloner", full=False)
            page.goto(f"{URL}/plan/saeson?saeson={S}")
            shot("p10-saesonplan", full=False)
            page.goto(f"{URL}/plan/behov?aar={S}")
            shot("p10-behov", full=False)
        browser.close()


if __name__ == "__main__":
    main()
