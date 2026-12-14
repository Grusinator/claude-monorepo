"""Screenshots of "Opret 2028 ud fra 2027" (T1.5, T1.11) on a DEMO database (CLAUDE.md, "Map")."""

import sys
from pathlib import Path

import pyotp
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from demo_user import demo_user  # noqa: E402
from screenshot_markside import OUT, URL, seed  # noqa: E402

from markregister.config import get_settings  # noqa: E402


def main() -> None:
    if not get_settings().database_url.rstrip("/").endswith("_demo"):
        raise SystemExit("MARKREGISTER_DATABASE_URL must point at a *_demo database.")
    seed()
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
            resp = page.goto(f"{URL}/marker?saeson=2027")
            assert resp.status == 200
            page.screenshot(path=str(OUT / f"t1.5-opret-naeste-saeson-{label}.png"), full_page=True)
            if label == "mobil":
                page.click("form.copyyear button[type=submit]")
                page.wait_for_url("**/marker?saeson=2028*")
                assert "marker er oprettet i 2028" in page.content()
                overflow = page.evaluate("document.documentElement.scrollWidth - innerWidth")
                assert overflow <= 0
                page.screenshot(
                    path=str(OUT / "t1.5-naeste-saeson-oprettet-mobil.png"), full_page=True
                )
            ctx.close()
        browser.close()
    print("ok")


if __name__ == "__main__":
    main()
