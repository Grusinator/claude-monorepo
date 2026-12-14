"""Screenshots of the page "Andre midler" and the lime form in the plan (DEMO database, fresh).

Run the app with scripts/demo_server.py and MARKREGISTER_DATABASE_URL at markregister_demo.
"""

import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import pyotp
from playwright.sync_api import sync_playwright
from sqlalchemy import delete
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demo_user import demo_user  # noqa: E402
from screenshot_plan import S, seed  # noqa: E402

from markregister import goedning, midler  # noqa: E402
from markregister.db import get_engine  # noqa: E402
from markregister.models import Input  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"
URL = "http://127.0.0.1:8011"


def add_products() -> None:
    with Session(get_engine()) as db:
        db.execute(delete(Input).where(Input.type == "kalk"))  # the plan demo's plain "Kalk"
        made = [
            midler.create(db, midler.parse_form(*args))
            for args in (
                ("kalk", "Kalkstensmel", "t", "80", "CaCO₃", "", "Faxe, 0-2 mm"),
                ("kalk", "Dolomitkalk bigbag", "stk", "10", "Mg", "600", ""),
                (
                    "andet",
                    "Haveaffaldskompost",
                    "m3",
                    "60",
                    "tørstof",
                    "650",
                    "Fra genbrugspladsen",
                ),
            )
        ]
        goedning.register(db, made[0].id, date(2026, 10, 1), "koeb", Decimal(30), None, None)
        goedning.register(db, made[1].id, date(2026, 10, 1), "koeb", Decimal(8), None, None)
        goedning.register(db, made[2].id, date(2026, 11, 1), "koeb", Decimal(120), None, None)
        db.commit()


def main() -> None:
    seed()
    add_products()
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
            page.wait_for_url(f"{URL}/bedrift")
            page.goto(f"{URL}/midler?saeson={S}")
            overflow = page.evaluate("document.documentElement.scrollWidth - innerWidth")
            assert overflow <= 0, f"{overflow}px horizontal overflow at {w}px"
            page.screenshot(path=str(OUT / f"midler-{label}.png"), full_page=True)
            page.goto(f"{URL}/plan?aar={S}")
            page.wait_for_selector("#plankort[data-antal]")
            page.evaluate(
                "(() => { const p = document.getElementById('plankort').plan;"
                " [...p.areas.values()].filter(a => ['13-0'].includes(a.p.navn))"
                ".forEach(a => p.toggle(a.p.id)); })()"
            )
            page.click(".planbar details.dropdown >> nth=0")
            page.click("[data-koersel=kalkning]")
            form = "#form-kalkning"
            page.fill(f"{form} input[name=dato]", "2027-03-01")
            page.select_option(
                f"{form} select[name=input_id]", label="Kalkstensmel · 30 t på lager"
            )
            page.fill(f"{form} input[name=dosis]", "2")
            page.wait_for_timeout(400)
            said = page.inner_text(f"{form} [data-field=naering]")
            print(label, said)
            assert "1.600,00 kg CaCO₃ pr. ha" in said, said
            page.locator(form).screenshot(path=str(OUT / f"plan-kalk-{label}.png"))
            print(OUT / f"midler-{label}.png")
            ctx.close()
        browser.close()


if __name__ == "__main__":
    main()
