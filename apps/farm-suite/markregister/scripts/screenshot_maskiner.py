"""Screenshots of the machines and seed pages, the sowing and tillage forms with a machine and
seed, and carrying out a pass planned on a part (DEMO database, fresh).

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
from screenshot_plan import S, seed  # noqa: E402

from markregister import goedning, maskiner, omraader, plan, saasaed  # noqa: E402
from markregister.db import get_engine  # noqa: E402
from markregister.models import Dyrkningsomraade, MarkVersion  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"
URL = "http://127.0.0.1:8011"


def add_machines_and_seed() -> None:
    with Session(get_engine()) as db:
        for args in (
            ("IH 844", "traktor", "", "", "", "", "1982"),
            ("Kverneland 3-furet", "plov", "1,2", "22", "", "6", ""),
            ("Väderstad Carrier 3 m", "tallerkenharve", "3", "8", "nej", "12", ""),
            ("Stubharve 4 m", "harve", "4", "10", "nej", "10", ""),
            ("Cambridgetromle 6 m", "tromle", "6", "", "nej", "10", ""),
            ("Nordsten 3 m", "saamaskine", "3", "3", "", "7", ""),
            ("Bredsåer Amazone", "goedningsspreder", "12", "", "", "10", ""),
        ):
            maskiner.create(db, maskiner.parse_form(*args))
        barley = saasaed.create(db, saasaed.parse_form(db, "", "1", "Laureate", "48", "95"))
        oats = saasaed.create(db, saasaed.parse_form(db, "", "3", "Symphony", "38", "92"))
        goedning.register(db, barley.id, date(2026, 11, 2), "koeb", Decimal(1200), "DLG", None)
        goedning.register(db, oats.id, date(2026, 11, 2), "produceret", Decimal(600), None, None)
        area = db.scalar(
            select(Dyrkningsomraade)
            .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
            .where(MarkVersion.saeson == S, Dyrkningsomraade.navn == "11-0")
        )
        shape = omraader.to_shape(area.geometri)
        minx, miny, maxx, maxy = shape.bounds
        from shapely.geometry import box

        half = shape.intersection(box(minx, miny, maxx, (miny + maxy) / 2))
        plough = maskiner.active(db)[1]
        plan.plan_work(
            db,
            S,
            [area.id],
            plan.PlannedWork(
                "jordbearbejdning", date(2026, 12, 1), redskab_id=plough.id, flade=half
            ),
            None,
        )
        db.commit()


def main() -> None:
    seed()
    add_machines_and_seed()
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

            page.goto(f"{URL}/maskiner")
            page.click("text=Ret >> nth=1")
            page.wait_for_load_state()
            shot("maskiner")
            page.goto(f"{URL}/saasaed?saeson=2027")
            shot("saasaed")

            page.goto(f"{URL}/plan?aar={S}")
            page.wait_for_selector("#plankort[data-antal]")
            page.evaluate(
                "(() => { const p = document.getElementById('plankort').plan;"
                " [...p.areas.values()].filter(a => ['13-0', '14-0'].includes(a.p.navn))"
                ".forEach(a => p.toggle(a.p.id)); })()"
            )
            page.click(".planbar details.dropdown >> nth=0")
            page.click("[data-koersel=saaning]")
            form = "#form-saaning"
            page.fill(f"{form} input[name=dato]", "2027-04-05")
            page.select_option(f"{form} select[name=redskab_id]", label="Nordsten 3 m")
            page.select_option(f"{form} select[name=input_id]", index=1)
            page.check(f"{form} input[name=maengde_type][value=froe_m2]")
            page.fill(f"{form} input[name=dosis]", "350")
            page.wait_for_timeout(400)
            said = page.inner_text(f"{form} [data-field=naering]")
            print(label, said)
            assert "168" in said, said
            assert page.input_value(f"{form} input[name=sort]") == "Laureate"
            page.locator(form).screenshot(path=str(OUT / f"plan-saaning-froe-{label}.png"))

            page.click(".planbar details.dropdown >> nth=0")
            page.click("[data-koersel=jordbearbejdning]")
            form = "#form-jordbearbejdning"
            page.select_option(f"{form} select[name=redskab_id]", label="Väderstad Carrier 3 m")
            assert page.input_value(f"{form} input[name=dybde_cm]") == "8"
            page.locator(form).screenshot(path=str(OUT / f"plan-maskine-{label}.png"))

            # carry out the pass planned on half of 11-0: the planned part is shown and chosen
            page.goto(f"{URL}/plan?aar={S}")
            page.wait_for_selector("#plankort[data-antal]")
            page.click("[data-udfoer] >> nth=0")
            form = "#form-jordbearbejdning"
            page.wait_for_selector(f"{form}:not([hidden])")
            keep = page.inner_text(f"{form} [data-hvor=behold]")
            assert "Som planlagt: kun en del" in keep, keep
            page.check(f"{form} input[name=hvor][value=del]")
            page.wait_for_timeout(1200)
            chosen = page.inner_text(f"{form} [data-field=udsnit-valgt]")
            print(label, chosen)
            assert chosen.startswith("1 af 2 stykker valgt"), chosen
            page.keyboard.press("Escape")
            shot("plan-udfoer-del", full=False)
            ctx.close()
        browser.close()


if __name__ == "__main__":
    main()
