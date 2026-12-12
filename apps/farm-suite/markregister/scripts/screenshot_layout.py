"""Screenshots of the menu and the wide layout (map beside the tools) on a DEMO database.

Run the app with scripts/demo_server.py and MARKREGISTER_DATABASE_URL at markregister_demo.
"""

import sys
from pathlib import Path

import pyotp
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demo_user import demo_user  # noqa: E402
from screenshot_plan import seed  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"
URL = "http://127.0.0.1:8011"


def main() -> None:
    seed()
    with demo_user() as u, sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        for label, (w, h), scale in (
            ("bred", (2560, 1080), 1),
            ("pc", (1440, 900), 2),
            ("mobil", (390, 844), 2),
        ):
            ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=scale)
            page = ctx.new_page()
            page.goto(f"{URL}/login")
            page.fill("input[name=email]", u.email)
            page.fill("input[name=kodeord]", u.password)
            page.click("main form button[type=submit]")
            # a TOTP code works only once: the other logins use recovery codes
            codes = {"bred": pyotp.TOTP(u.secret).now(), "pc": u.codes[0], "mobil": u.codes[1]}
            page.fill("input[name=kode]", codes[label])
            page.click("main form button[type=submit]")
            page.wait_for_url(f"{URL}/bedrift")
            for name, path, ready in (
                ("layout-oversigt", "/bedrift?aar=2027", "#oversigtskort[data-antal]"),
                ("layout-plan", "/plan?aar=2027", "#plankort[data-antal]"),
                ("layout-markaar", "/bedrift/markaar/2027?kilde=2026", "#markaarkort"),
            ):
                page.goto(URL + path)
                page.wait_for_selector(ready)
                page.wait_for_timeout(1500)
                overflow = page.evaluate("document.documentElement.scrollWidth - innerWidth")
                assert overflow <= 0, f"{path}: {overflow}px horizontal overflow at {w}px"
                page.screenshot(path=str(OUT / f"{name}-{label}.png"))
                print(OUT / f"{name}-{label}.png")
            if label == "mobil":
                page.click("details.menu summary")
                page.wait_for_timeout(300)
                page.screenshot(path=str(OUT / "layout-menu-mobil.png"))
                print(OUT / "layout-menu-mobil.png")
            else:
                assert page.locator(".mainnav a").first.is_visible()
            ctx.close()
        browser.close()


if __name__ == "__main__":
    main()
