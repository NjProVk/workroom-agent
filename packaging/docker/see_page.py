"""The window's page as the container shows it, in the browser of the computer around it: python see_page.py ADDRESS WORDS PICTURE
WORDS have to be on it: a chat of the volume."""
import sys

from playwright.sync_api import sync_playwright

address, words, picture = sys.argv[1:]
with sync_playwright() as playwright:
    browser = playwright.chromium.launch(channel="chrome")
    page = browser.new_context(viewport={"width": 1280, "height": 800}, bypass_csp=True).new_page()
    page.goto(address)
    page.wait_for_function("window.agentSimReady === true", timeout=60_000)
    page.get_by_text(words).first.wait_for(timeout=20_000)
    page.screenshot(path=picture)
    wrong = page.evaluate("window.uiErrors")
    browser.close()
if wrong:
    raise SystemExit(f"The page has errors: {wrong}")
print("The page is there, with the chat of before")
