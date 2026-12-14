"""Screenshots of Drift: planned work, a recording in progress and the covered area at the end
(DEMO database, fresh). The GPS track is played into the page's own position handler.

Run the app with scripts/demo_server.py and MARKREGISTER_DATABASE_URL at markregister_demo.
"""

import json
import sys
from datetime import date
from pathlib import Path

import pyotp
from playwright.sync_api import sync_playwright
from pyproj import Transformer
from sqlalchemy import select
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demo_user import demo_user  # noqa: E402
from screenshot_plan import S, seed  # noqa: E402

from markregister import maskiner, omraader, plan  # noqa: E402
from markregister.db import get_engine  # noqa: E402
from markregister.models import Dyrkningsomraade, MarkVersion  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"
URL = "http://127.0.0.1:8011"
WIDTH = 12


def prepare() -> list[list[float]]:
    """A harrowing of 13-0 planned for today, and a track over about half of it (lat, lon)."""
    with Session(get_engine()) as db:
        harrow = maskiner.create(db, maskiner.parse_form("Stubharve 12 m", "harve", "12", "8"))
        area = db.scalar(
            select(Dyrkningsomraade)
            .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
            .where(MarkVersion.saeson == S, Dyrkningsomraade.navn == "13-0")
        )
        plan.plan_work(
            db,
            S,
            [area.id],
            plan.PlannedWork("jordbearbejdning", date.today(), redskab_id=harrow.id),
            None,
        )
        db.commit()
        minx, miny, maxx, maxy = omraader.to_shape(area.geometri).bounds
    to_wgs = Transformer.from_crs(25832, 4326, always_xy=True)
    path, x, down = [], minx + WIDTH / 2, True
    while x < minx + (maxx - minx) / 2:
        ys = (maxy + 5, miny - 5) if down else (miny - 5, maxy + 5)
        steps = int(abs(ys[1] - ys[0]) // 3)
        path += [(x, ys[0] + (ys[1] - ys[0]) * i / steps) for i in range(steps + 1)]
        x, down = x + WIDTH, not down
    return [list(reversed(to_wgs.transform(px, py))) for px, py in path]


def main() -> None:
    seed()
    track = prepare()
    print("punkter", len(track))
    with demo_user() as u, sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        for label, (w, h), code in (
            ("mobil", (390, 844), lambda: pyotp.TOTP(u.secret).now()),
            ("desktop", (1440, 900), lambda: u.codes[0]),
        ):
            ctx = browser.new_context(
                viewport={"width": w, "height": h},
                device_scale_factor=2,
                permissions=["geolocation"],
                geolocation={"latitude": track[0][0], "longitude": track[0][1], "accuracy": 4},
            )
            page = ctx.new_page()
            page.goto(f"{URL}/login")
            page.fill("input[name=email]", u.email)
            page.fill("input[name=kodeord]", u.password)
            page.click("main form button[type=submit]")
            page.fill("input[name=kode]", code())
            page.click("main form button[type=submit]")
            page.wait_for_url(f"{URL}/bedrift")
            page.goto(f"{URL}/drift?aar={S}")
            page.evaluate("localStorage.clear()")
            page.screenshot(path=str(OUT / f"drift-{label}.png"), full_page=True)
            page.click("[data-start] >> nth=0")
            page.wait_for_timeout(500)
            # play the track: one fix a second, 3 m apart (10.8 km/h)
            t0 = page.evaluate("Date.now()") - len(track) * 1000
            for i in range(0, len(track), 200):  # in chunks, as a phone would over time
                page.evaluate(
                    """([chunk, start, t0]) => {
                      const d = document.getElementById('driftkort').drift;
                      chunk.forEach(([lat, lon], j) => d.onFix({ timestamp: t0 + (start + j) * 1000,
                        coords: { latitude: lat, longitude: lon, accuracy: 4, speed: 3,
                                  heading: 0 } })); }""",
                    [track[i : i + 200], i, t0],
                )
                page.wait_for_timeout(100)
            page.evaluate("document.getElementById('driftkort').drift.upload()")
            page.wait_for_timeout(1500)
            page.screenshot(path=str(OUT / f"drift-optager-{label}.png"), full_page=False)
            page.click("[data-action=stop]")
            page.wait_for_selector("#afslut:not([hidden])")
            for _ in range(40):
                result = page.inner_text("#afslut [data-field=resultat]")
                if result.startswith("Dækket"):
                    break
                page.wait_for_timeout(250)
            print(label, result)
            assert result.startswith("Dækket"), result
            page.wait_for_timeout(800)
            page.screenshot(path=str(OUT / f"drift-faerdig-{label}.png"), full_page=True)
            if label == "desktop":  # save it, and see it in the plan
                page.click("#afslut button[type=submit]")
                page.wait_for_selector("#driftbesked:not([hidden])")
                print(page.inner_text("#driftbesked"))
            else:
                page.once("dialog", lambda d: d.accept())
                page.click("[data-action=kasser]")
                page.wait_for_timeout(800)
            ctx.close()
        browser.close()
    print(json.dumps({"punkter": len(track)}))


if __name__ == "__main__":
    main()
