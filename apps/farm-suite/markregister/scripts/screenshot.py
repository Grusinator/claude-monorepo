"""Take documentation screenshots of a running markregister page.

Uses the installed Edge or Chrome (no browser download). Saves a mobile and a desktop
screenshot to docs/screenshots/<name>-mobil.png and <name>-desktop.png.

    uv run python scripts/screenshot.py --url http://localhost:8001/ --name t0.2-forside
"""

import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"
VIEWPORTS = {"mobil": (390, 844), "desktop": (1280, 800)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--channel", default="msedge", help="msedge or chrome")
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel=args.channel)
        for label, (w, h) in VIEWPORTS.items():
            page = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=2)
            page.goto(args.url, wait_until="networkidle")
            path = OUT / f"{args.name}-{label}.png"
            page.screenshot(path=str(path), full_page=True)
            print(path)
            page.close()
        browser.close()


if __name__ == "__main__":
    main()
