# /// script
# requires-python = ">=3.12"
# dependencies = ["playwright>=1.50,<2"]
# ///
"""Draw the icon of the documentation's browser tab and the card shown where one of its links is shared.

Both are PNG files: Safari shows no SVG icon before version 26, and X takes no SVG for a card. The card names the
library and carries no result, which would go stale with the defaults. Run
`uv run scripts/visualization/site_images.py` after changing it, with the Chromium of Playwright installed.
"""

from __future__ import annotations

from pathlib import Path

from playwright.sync_api import sync_playwright

STATIC = Path(__file__).resolve().parents[2] / "docs" / "source" / "_static"
ACCENT = "#3a5bc7"  # --rx-accent-9 of custom.css

MARK = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
<rect width="16" height="16" rx="3" fill="{ACCENT}"/><path d="M3.5 3.5h9v2.4H9.25v6.6h-2.5V5.9H3.5z" fill="white"/></svg>"""

PAGE = """<!doctype html><style>
@font-face { font-family: Inter; font-weight: 100 900; src: url("FONT") format("woff2"); }
* { margin: 0; box-sizing: border-box; }
body { background: transparent; font-family: Inter; }
#icon { width: 64px; height: 64px; }
#icon svg, #card svg { display: block; width: 100%; height: 100%; }
#card { width: 1200px; height: 630px; padding: 72px; background: white; color: #1c2024;
        display: flex; flex-direction: column; justify-content: space-between; }
#card i { width: 96px; height: 96px; }
h1 { font-size: 150px; line-height: 1; font-weight: 700; letter-spacing: -.03em; margin-left: -3px; }
h2 { font-size: 54px; line-height: 1.2; font-weight: 600; margin-top: 28px; }
p { font-size: 32px; line-height: 1.4; font-weight: 400; color: #60646c; margin-top: 16px; }
</style>
<div id="icon">MARK</div>
<div id="card"><i>MARK</i><div><h1>TMHP</h1><h2>Thermodynamic Models for Heat Pumps</h2>
<p>Refrigerant cycles of air, water and ground source heat pumps, in Python</p></div></div>"""


def main() -> None:
    font = (STATIC / "fonts" / "InterVariable.woff2").as_uri()
    source = STATIC / "site_images.html"
    source.write_text(PAGE.replace("MARK", MARK).replace("FONT", font), encoding="utf-8")
    try:
        with sync_playwright() as playwright, playwright.chromium.launch() as browser:
            page = browser.new_page(viewport={"width": 1200, "height": 800})
            page.goto(source.as_uri())
            page.evaluate("document.fonts.ready")
            page.locator("#icon").screenshot(path=STATIC / "favicon.png", omit_background=True)
            page.locator("#card").screenshot(path=STATIC / "social-card.png")
    finally:
        source.unlink()


if __name__ == "__main__":
    main()
