"""Screenshots of every screen for the README and report. Needs the app running on port 8000 and Microsoft Edge.

  python scripts/screenshots.py [--ask "question"]

Uses the "Looks diversified" sample: eight well-known stocks in six sectors that still share hidden risks.
"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/screenshots"
URL = "http://localhost:8000"
SAMPLE = "Looks diversified"
SCREENS = [("overview", "/"), ("hidden-links", "/links"), ("risk", "/risk"), ("funds", "/funds"), ("trust", "/trust")]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    ask = sys.argv[sys.argv.index("--ask") + 1] if "--ask" in sys.argv else None
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge", headless=True)
        for theme in ("light", "dark"):
            page = b.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=1.5, color_scheme=theme)
            page.goto(URL)
            page.get_by_text(SAMPLE, exact=True).click()
            page.wait_for_load_state("networkidle")
            for name, path in SCREENS if theme == "light" else SCREENS[:2]:
                page.goto(URL + path)
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(1200)
                page.screenshot(path=OUT / f"{name}{'' if theme == 'light' else '-dark'}.png", full_page=name in ("trust",))
                print("saved", name, theme)
            if ask and theme == "light":
                page.goto(URL + "/ask")
                page.wait_for_load_state("networkidle")
                page.get_by_role("textbox").first.fill(ask)
                page.keyboard.press("Enter")
                page.wait_for_selector("text=/Every sentence checked|Checked;|Declined|Advice question/", timeout=300_000)
                page.wait_for_timeout(800)
                page.screenshot(path=OUT / "ask.png")
                print("saved ask")
            page.close()
        b.close()


if __name__ == "__main__":
    main()
