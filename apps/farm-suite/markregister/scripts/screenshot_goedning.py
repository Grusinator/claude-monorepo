"""Screenshots of the fertiliser page and the fertiliser form in the plan (DEMO database, fresh).

Run the app with scripts/demo_server.py and MARKREGISTER_DATABASE_URL at markregister_demo.
"""

import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import pyotp
from playwright.sync_api import sync_playwright
from sqlalchemy import select
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demo_user import demo_user  # noqa: E402
from screenshot_plan import seed  # noqa: E402

from markregister import goedning, inputs  # noqa: E402
from markregister.db import get_engine  # noqa: E402
from markregister.models import Input  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"
URL = "http://127.0.0.1:8011"


def add_fertilisers() -> None:
    with Session(get_engine()) as db:
        ns = db.scalar(select(Input).where(Input.navn == "NS 27-4"))
        for p in goedning.PRESETS:
            if p["navn"] in ("NPK 21-3-10", "Kvæggylle"):
                n, pp, k, s = goedning.form_values(
                    p["type"], str(p["n"]), str(p["p"]), str(p["k"]), str(p["s"])
                )
                inputs.create(
                    db,
                    inputs.parse_form(
                        p["type"],
                        p["navn"],
                        p["enhed"],
                        "",
                        n,
                        pp,
                        k,
                        s,
                        str(p.get("udnyttelse", "")),
                    ),
                )
        db.flush()
        gylle = db.scalar(select(Input).where(Input.navn == "Kvæggylle"))
        npk = db.scalar(select(Input).where(Input.navn == "NPK 21-3-10"))
        goedning.register(
            db, ns.id, date(2026, 11, 20), "koeb", Decimal(4000), "Faktura 2211", None
        )
        goedning.register(
            db, npk.id, date(2026, 11, 20), "koeb", Decimal(1000), "Faktura 2211", None
        )
        goedning.register(
            db, gylle.id, date(2026, 12, 1), "produceret", Decimal(850), "Gyllebeholder 1", None
        )
        db.commit()


def main() -> None:
    seed()
    add_fertilisers()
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

            def shot(name, full=True, page=page, label=label, w=w):
                overflow = page.evaluate("document.documentElement.scrollWidth - innerWidth")
                assert overflow <= 0, f"{name}: {overflow}px horizontal overflow at {w}px"
                page.screenshot(path=str(OUT / f"{name}-{label}.png"), full_page=full)
                print(OUT / f"{name}-{label}.png")

            page.goto(f"{URL}/goedning?saeson=2027")
            page.select_option("#nytype [data-field=standard]", label="Afgasset gylle")
            page.wait_for_timeout(300)
            shot("goedning")
            page.goto(f"{URL}/plan?aar=2027")
            page.wait_for_selector("#plankort[data-antal]")
            page.evaluate(
                "(() => { const p = document.getElementById('plankort').plan;"
                " [...p.areas.values()].filter(a => ['11-0', '12-0'].includes(a.p.navn))"
                ".forEach(a => p.toggle(a.p.id)); })()"
            )
            page.click(".planbar details.dropdown >> nth=0")
            page.click("[data-koersel=goedskning]")
            form = "#form-goedskning"
            page.fill(f"{form} input[name=dato]", "2027-03-20")
            page.select_option(f"{form} select[name=input_id]", label="Kvæggylle · 850 t på lager")
            page.check(f"{form} input[name=maengde_type][value=kg_n]")
            page.fill(f"{form} input[name=dosis]", "100")
            page.wait_for_timeout(400)
            said = page.inner_text(f"{form} [data-field=naering]")
            print(label, said)
            assert "20 t/ha" in said.replace(",00", "")
            page.locator(form).screenshot(path=str(OUT / f"plan-gylle-kg-n-{label}.png"))
            ctx.close()
        browser.close()


if __name__ == "__main__":
    main()
