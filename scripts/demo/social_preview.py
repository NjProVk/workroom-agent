"""The repository's social preview (Settings -> General -> Social preview on GitHub): 1280x640.

    .venv\\Scripts\\python.exe scripts\\demo\\social_preview.py          # docs/media/social-preview.png

The real interface is drawn from the page tests' fixture (English, dark, at twice the pixels): the
welcome screen, and the scheme canvas for the chain of agents. social_preview.html lays them out
beside the name and the line about the app, and the page is photographed at 1280x640. GitHub has no
API for the picture: upload the file by hand.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUT = ROOT / "docs" / "media" / "social-preview.png"
sys.path.insert(0, str(ROOT / "tests"))

from PIL import Image  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from test_frontend import launch  # noqa: E402

# The fixture's own chat has a Russian title; the picture shows an English one.
ENGLISH = ("Object.assign(window.__fixture.settings, {language: 'en', theme: 'dark'});"
           "window.__fixture.session.title = 'Add search across the project';")
SHAPE = 240 / 1940  # of the strip that holds the chain in social_preview.html


def chain(page):
    """Planner -> Coder -> Reviewer -> Finish on the canvas, with a little air, at twice the pixels."""
    boxes = [row.bounding_box() for row in page.locator("#scheme-canvas .scheme-block").all()]
    left, right = min(box["x"] for box in boxes) - 14, max(box["x"] + box["width"] for box in boxes) + 14
    middle = (min(box["y"] for box in boxes) + max(box["y"] + box["height"] for box in boxes)) / 2
    half = (right - left) * SHAPE / 2
    return tuple(round(2 * value) for value in (left, middle - half, right, middle + half))


def shots(browser, folder: Path):
    # Reduced motion: the still logo, so the picture comes out the same every time.
    context = browser.new_context(viewport={"width": 1440, "height": 860}, device_scale_factor=2, bypass_csp=True,
                                  reduced_motion="reduce")
    translations = {path.stem: json.loads(path.read_text(encoding="utf-8"))
                    for path in (ROOT / "sim_gui" / "frontend" / "locales").glob("*.json")}
    context.add_init_script("window.__fixtureTranslations = " + json.dumps(translations))
    context.add_init_script(path=str(ROOT / "tests" / "ui_fixture.js"))
    context.add_init_script(ENGLISH)
    page = context.new_page()
    page.goto((ROOT / "sim_gui" / "frontend" / "index.html").as_uri())
    page.wait_for_function("window.agentSimReady === true")
    page.wait_for_timeout(400)
    page.screenshot(path=str(folder / "home.png"))
    # The sidebar may have folded the link into its menu: pressed all the same.
    page.locator('.sidebar [data-action="schemes-open"]').evaluate("(link) => link.click()")
    page.wait_for_timeout(300)
    if page.locator('[data-action="scheme-maximize"]').count():
        page.locator('[data-action="scheme-maximize"]').click()
    page.locator('[data-action="scheme-zoom-fit"]').click()
    page.wait_for_timeout(400)
    page.screenshot(path=str(folder / "schemes.png"))
    Image.open(folder / "schemes.png").crop(chain(page)).save(folder / "chain.png")
    context.close()


def main():
    with tempfile.TemporaryDirectory() as temporary, sync_playwright() as pw:
        folder = Path(temporary)
        browser = launch(pw, args=["--allow-file-access-from-files"])
        shots(browser, folder)
        html = (HERE / "social_preview.html").read_text(encoding="utf-8")
        html = html.replace("BRAND/", (ROOT / "sim_gui" / "frontend" / "brand").as_uri() + "/")
        html = html.replace("SHOTS/", folder.as_uri() + "/")
        (folder / "preview.html").write_text(html, encoding="utf-8")
        page = browser.new_page(viewport={"width": 1280, "height": 640})
        page.goto((folder / "preview.html").as_uri())
        page.wait_for_timeout(500)
        page.screenshot(path=str(OUT))
        browser.close()
    print(f"{OUT.relative_to(ROOT)}: {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
