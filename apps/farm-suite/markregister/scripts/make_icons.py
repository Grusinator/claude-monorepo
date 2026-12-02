"""Render the app icon (static/icons/icon.svg) to the PNG sizes the web manifest needs.

uv run python scripts/make_icons.py
"""

from pathlib import Path

from playwright.sync_api import sync_playwright

ICONS = Path(__file__).resolve().parents[1] / "src" / "markregister" / "web" / "static" / "icons"


def main() -> None:
    svg = (ICONS / "icon.svg").read_text(encoding="utf-8")
    jobs = [("icon-192.png", 192, 0), ("icon-512.png", 512, 0), ("icon-maskable-512.png", 512, 0.1)]
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        for name, size, pad in jobs:
            page = browser.new_page(viewport={"width": size, "height": size})
            inset = int(size * pad)
            page.set_content(
                f"<body style='margin:0;background:#2f5d34'>"
                f"<div style='padding:{inset}px;width:{size - 2 * inset}px;"
                f"height:{size - 2 * inset}px'>{svg}</div></body>"
            )
            page.screenshot(path=str(ICONS / name), omit_background=pad == 0)
            print(ICONS / name)
        browser.close()


if __name__ == "__main__":
    main()
