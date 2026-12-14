"""P11 screenshots: the map beside the tables, key figures in place, Markplan as one page
(DEMO database, fresh; run the app with scripts/demo_server.py as for screenshot_p10.py)."""

import pyotp
from playwright.sync_api import sync_playwright
from screenshot_p10 import OUT, URL, S, add_data, demo_user, seed


def main() -> None:
    seed()
    add_data()
    with demo_user() as u, sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        for label, (w, h), code in (
            ("mobil", (390, 844), lambda: pyotp.TOTP(u.secret).now()),
            ("desktop", (1440, 900), lambda: u.codes[0]),
        ):
            page = browser.new_context(viewport={"width": w, "height": h}).new_page()
            page.goto(f"{URL}/login")
            page.fill("input[name=email]", u.email)
            page.fill("input[name=kodeord]", u.password)
            page.click("main form button[type=submit]")
            page.fill("input[name=kode]", code())
            page.click("main form button[type=submit]")
            page.wait_for_url(f"{URL}/idag")

            def shot(name, page=page, label=label, w=w):
                page.wait_for_timeout(1200)  # map tiles
                overflow = page.evaluate("document.documentElement.scrollWidth - innerWidth")
                assert overflow <= 0, f"{name}: {overflow}px horizontal overflow at {w}px"
                page.screenshot(path=str(OUT / f"{name}-{label}.png"))

            page.goto(f"{URL}/plan/bord?saeson={S}")
            page.wait_for_selector("#kortflade[data-antal]")
            page.locator("#kortflade path.leaflet-interactive").first.click()
            page.locator("select[name^=kode_]").first.select_option(value="3")
            page.wait_for_selector("text=ikke gemt")
            shot("p11-saesonplan")
            page.evaluate("window.scrollTo(0, 500)")
            shot("p11-saesonplan-rullet")
            page.evaluate("window.scrollTo(0, 0)")
            page.click("#kortknap")
            shot("p11-saesonplan-uden-kort")
            page.click("#kortknap")
            page.goto(f"{URL}/plan?aar={S}")
            page.wait_for_selector("#plankort[data-antal]")
            page.locator("#plankort path.leaflet-interactive").first.click()
            shot("p11-markplan")
            page.goto(f"{URL}/plan/trin?saeson={S}")
            shot("p11-oversigt")
            page.goto(f"{URL}/bedrift/kvaelstof?saeson={S}")
            shot("p11-kvaelstof")
            page.goto(f"{URL}/lager")
            shot("p11-lager")
        browser.close()


if __name__ == "__main__":
    main()
