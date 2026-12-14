"""Screenshots of the planning page on a DEMO database (anonymised test fields as season 2027).

Run the app with scripts/demo_server.py and MARKREGISTER_DATABASE_URL at markregister_demo.
"""

import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import pyotp
from playwright.sync_api import sync_playwright
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demo_user import demo_user  # noqa: E402

from markregister import afgroeder, ejendom, inputs, markaar, plan, striber  # noqa: E402
from markregister.config import get_settings  # noqa: E402
from markregister.db import get_engine  # noqa: E402
from markregister.models import (  # noqa: E402
    Aktivitet,
    Dyrkningsomraade,
    FaellesskemaMark,
    Input,
    Jordstykke,
    Mark,
    MarkVersion,
)
from tests import fakes  # noqa: E402
from tests.test_markaar import wgs_box  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"
URL = "http://127.0.0.1:8011"
S = 2027


def seed() -> None:
    with Session(get_engine()) as db:
        afgroeder.import_file(db, None)
        for t in (Aktivitet, Jordstykke, FaellesskemaMark, Mark, Input):
            db.execute(delete(t))
        ejendom.set_farm(db, "Demogården", fakes.OWN)
        geo = markaar.candidates_in_box(db, S, 2026, wgs_box(), fakes.sgav())
        markaar.save(db, S, [f["properties"]["id"] for f in geo["features"]], [], fakes.sgav())
        ns = inputs.create(db, inputs.parse_form("goedning", "NS 27-4", "kg", "", "27", "", ""))
        inputs.create(db, inputs.parse_form("kalk", "Kalk", "t", "", "", "", ""))

        def ids(*names):
            return list(
                db.scalars(
                    select(Dyrkningsomraade.id)
                    .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
                    .where(MarkVersion.saeson == S, Dyrkningsomraade.navn.in_(names))
                )
            )

        plan.set_crop(db, S, ids("13-0", "14-0"), striber.CropInput(1, "Laureate"))
        plan.plan_work(
            db,
            S,
            ids("13-0", "14-0"),
            plan.PlannedWork("jordbearbejdning", date(2027, 3, 25), redskab="Plov", dybde_cm=22),
            None,
        )
        plan.plan_work(
            db,
            S,
            ids("13-0"),
            plan.PlannedWork(
                "goedskning", date(2027, 4, 10), input_id=ns.id, dosis_pr_ha=Decimal(300)
            ),
            None,
        )
        plan.plan_work(
            db, S, ids("13-0", "14-0"), plan.PlannedWork("hoest", date(2027, 8, 12)), None
        )
        db.commit()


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
            ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=2)
            page = ctx.new_page()
            page.goto(f"{URL}/login")
            page.fill("input[name=email]", u.email)
            page.fill("input[name=kodeord]", u.password)
            page.click("main form button[type=submit]")
            page.fill("input[name=kode]", second())
            page.click("main form button[type=submit]")
            page.wait_for_url(f"{URL}/bedrift")

            def shot(name, full=True, page=page, label=label, w=w):
                overflow = page.evaluate("document.documentElement.scrollWidth - innerWidth")
                assert overflow <= 0, f"{name}: {overflow}px horizontal overflow at {w}px"
                page.screenshot(path=str(OUT / f"{name}-{label}.png"), full_page=full)
                print(OUT / f"{name}-{label}.png")

            page.goto(f"{URL}/plan?aar={S}")
            page.wait_for_selector("#plankort[data-antal]")
            page.wait_for_timeout(1500)
            shot("plan", full=False)

            def select(*names, page=page):
                page.evaluate(
                    "(names) => { const p = document.getElementById('plankort').plan;"
                    " [...p.areas.values()].filter(a => names.includes(a.p.navn))"
                    ".forEach(a => p.toggle(a.p.id)); }",
                    list(names),
                )

            # fertiliser on a selection: the menu "Kørsel", then the form with kg N worked out
            select("15-0", "15-1")
            page.click(".planbar details.dropdown >> nth=0")
            page.wait_for_timeout(300)
            shot("plan-menu", full=False)
            page.click("[data-koersel=goedskning]")
            form = "#form-goedskning"
            page.fill(f"{form} input[name=dato]", "2027-04-15")
            page.select_option(f"{form} select[name=input_id]", label="NS 27-4")
            page.fill(f"{form} input[name=dosis]", "250")
            page.wait_for_timeout(300)
            shot("plan-goedning")
            # only a part: a line across the chosen areas, then tap one piece
            page.check(f"{form} input[name=hvor][value=del]")
            for _ in range(30):
                if page.evaluate("!!document.getElementById('plankort').plan.slicer()"):
                    break
                page.wait_for_timeout(200)
            page.wait_for_timeout(800)
            page.evaluate(
                "(() => { const p = document.getElementById('plankort').plan;"
                " const a = [...p.areas.values()].find(a => a.p.navn === '15-0');"
                " const b = a.layer.getBounds(); const lat = (b.getNorth() + b.getSouth()) / 2;"
                " const w = b.getWest() - 0.002, e = b.getEast() + 0.002;"
                " const line = L.polyline([[lat, w], [lat, e]]); line.addTo(p.map);"
                " p.map.fire('pm:create', { layer: line, shape: 'Line' }); })()"
            )
            for _ in range(30):
                n = page.evaluate(
                    "(document.getElementById('plankort').plan.slicer()"
                    " || {pieces: []}).pieces.length"
                )
                if n > 1:
                    break
                page.wait_for_timeout(200)
            page.evaluate(
                "document.getElementById('plankort').plan.slicer().pieces[0].layer.fire('click')"
            )
            page.wait_for_timeout(600)
            shot("plan-kun-en-del", full=False)
            page.click(f"{form} button[type=submit]")
            page.wait_for_load_state("load")
            page.wait_for_selector("#plankort[data-antal]")
            page.wait_for_timeout(800)
            assert "kun en del" in page.content()
            # split an area (until it is sown): the menu "Opdeling"
            select("16-0")
            page.click(".planbar details.dropdown >> nth=1")
            page.click('[data-panel="del"]')
            page.wait_for_timeout(800)
            page.evaluate(
                "(() => { const p = document.getElementById('plankort').plan;"
                " const a = [...p.areas.values()].find(a => a.p.navn === '16-0');"
                " const b = a.layer.getBounds(); const lat = (b.getNorth() + b.getSouth()) / 2;"
                " const w = b.getWest() - 0.001, e = b.getEast() + 0.001;"
                " const line = L.polyline([[lat, w], [lat, e]]); line.addTo(p.map);"
                " p.map.fire('pm:create', { layer: line, shape: 'Line' }); })()"
            )
            page.wait_for_selector('[data-action="gem-deling"]:not([disabled])')
            page.wait_for_timeout(600)
            shot("plan-del")
            if label == "mobil":
                # carry out a planned task, then correct it: a new version
                page.goto(f"{URL}/plan?aar={S}")
                page.click("[data-udfoer] >> nth=0")
                page.wait_for_selector("form.koersel:not([hidden])")
                page.wait_for_timeout(300)
                page.locator("form.koersel:not([hidden])").screenshot(
                    path=str(OUT / "plan-udfoer-mobil.png")
                )
                page.click("form.koersel:not([hidden]) button[type=submit]")
                page.wait_for_load_state("load")
                page.wait_for_selector("[data-rettelse]")
                page.click("[data-rettelse] >> nth=0")
                page.wait_for_selector("form.koersel:not([hidden])")
                page.fill("form.koersel:not([hidden]) input[name=dybde_cm]", "18")
                page.fill("form.koersel:not([hidden]) input[name=grund]", "Plovede kun 18 cm")
                page.locator("form.koersel:not([hidden])").screenshot(
                    path=str(OUT / "plan-rettelse-mobil.png")
                )
                page.click("form.koersel:not([hidden]) button[type=submit]")
                page.wait_for_load_state("load")
                page.wait_for_selector(".badge")
                page.wait_for_timeout(800)
                shot("plan-historik")
            ctx.close()
        browser.close()


if __name__ == "__main__":
    main()
