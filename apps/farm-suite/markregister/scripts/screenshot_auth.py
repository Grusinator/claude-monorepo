"""Screenshots of the login flow (T0.4) against a running app.

Creates a temporary demo user in the app's database (from MARKREGISTER_DATABASE_URL),
walks through login with Playwright on mobile and desktop, and deletes the user again.

    uv run python scripts/screenshot_auth.py --url http://127.0.0.1:8001
"""

import argparse
import sys
from pathlib import Path

import pyotp
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from demo_user import demo_user  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"
VIEWPORTS = {"mobil": (390, 844), "desktop": (1280, 800)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8001")
    ap.add_argument("--channel", default="msedge")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)

    with demo_user() as u:
        run(args, u)


def run(args, u) -> None:
    second_factors = {
        "mobil": lambda: pyotp.TOTP(u.secret).now(),
        "desktop": lambda: u.codes[0],
    }

    def shot(page, name, label):
        path = OUT / f"t0.4-{name}-{label}.png"
        page.screenshot(path=str(path), full_page=True)
        print(path)

    with sync_playwright() as p:
        browser = p.chromium.launch(channel=args.channel)
        for label, (w, h) in VIEWPORTS.items():
            ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=2)
            page = ctx.new_page()
            page.goto(f"{args.url}/")
            assert page.url.endswith("/login"), page.url
            page.fill("input[name=email]", u.email)
            shot(page, "login", label)
            page.fill("input[name=kodeord]", "et forkert kodeord")
            page.click("button[type=submit]")
            shot(page, "login-fejl", label)
            page.fill("input[name=kodeord]", u.password)
            page.click("button[type=submit]")
            page.wait_for_url("**/login/2fa")
            shot(page, "2fa", label)
            page.fill("input[name=kode]", second_factors[label]())
            page.click("button[type=submit]")
            page.wait_for_url(f"{args.url}/")
            shot(page, "forside", label)
            page.goto(f"{args.url}/sessioner")
            shot(page, "sessioner", label)
            ctx.close()
        browser.close()


if __name__ == "__main__":
    main()
