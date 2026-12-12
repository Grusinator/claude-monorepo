"""Screenshots of the field page, field list and crop-coloured map (T1.10, T2.1) on a DEMO database.

App on 127.0.0.1:8011, MARKREGISTER_DATABASE_URL at markregister_demo (see CLAUDE.md, "Map").
"""

import sys
from pathlib import Path

import pyotp
from playwright.sync_api import sync_playwright
from shapely.geometry import LineString
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demo_user import demo_user  # noqa: E402

from markregister import afgroeder, marker, omraader, striber  # noqa: E402
from markregister.config import get_settings  # noqa: E402
from markregister.db import get_engine  # noqa: E402
from markregister.models import Aktivitet, Dyrkningsomraade, Mark  # noqa: E402
from tests.geofixtures import X0, Y0, rect  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"
URL = "http://127.0.0.1:8011"


def seed() -> int:
    with Session(get_engine()) as db:
        afgroeder.import_file(db, None)
        db.execute(delete(Aktivitet))  # demo database only; work first, it refers to fields
        db.execute(delete(Mark))
        marker.create_field(db, 2027, "1", "Bakken", rect(-300, 0, 200, 600), confirm_overlap=True)
        v = marker.create_field(db, 2027, "3", "Mosen", rect(0, 0, 240, 600), confirm_overlap=True)
        lines = [LineString([(X0 + x, Y0 - 1), (X0 + x, Y0 + 601)]) for x in (80, 150)]
        omraader.split_field(db, v, "3", lines)
        crops = {
            "3a": (31, "Fuego", None, 50),
            "3b": (1, "Laureate", "Olieræddike", 12),
            "3c": (256, None, None, None),
        }
        for part in db.scalars(
            select(Dyrkningsomraade).where(Dyrkningsomraade.mark_version_id == v.id)
        ):
            k, s, e, r = crops[part.navn]
            striber.set_crop(db, part, striber.CropInput(k, s, e, r))
        first = db.scalar(
            select(Dyrkningsomraade)
            .join(Dyrkningsomraade.mark_version)
            .where(Dyrkningsomraade.navn == "1")
        )
        striber.set_crop(db, first, striber.CropInput(11, "Sheriff"))
        db.commit()
        return v.mark_id


def main() -> None:
    if not get_settings().database_url.rstrip("/").endswith("_demo"):
        raise SystemExit("MARKREGISTER_DATABASE_URL must point at a *_demo database.")
    mark_id = seed()
    with demo_user() as u, sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        for label, (w, h), second in (
            ("mobil", (390, 844), lambda: pyotp.TOTP(u.secret).now()),
            ("desktop", (1280, 800), lambda: u.codes[0]),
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
            for name, path, full in (
                ("t2.1-markside", f"/marker/{mark_id}?saeson=2027", True),
                ("t1.10-markliste", "/marker?saeson=2027", True),
                ("t2.1-kort-afgroeder", "/bedrift/tegn?saeson=2027", False),
            ):
                resp = page.goto(URL + path)
                assert resp is not None and resp.status == 200, (
                    f"{path}: HTTP {resp and resp.status}"
                )
                if "kort" in path:
                    page.wait_for_selector("#kort[data-antal='2']")
                    page.wait_for_timeout(1200)
                overflow = page.evaluate("document.documentElement.scrollWidth - innerWidth")
                assert overflow <= 0, f"{path}: {overflow}px horizontal overflow at {w}px"
                page.screenshot(path=str(OUT / f"{name}-{label}.png"), full_page=full)
                print(OUT / f"{name}-{label}.png")
            ctx.close()
        browser.close()


if __name__ == "__main__":
    main()
