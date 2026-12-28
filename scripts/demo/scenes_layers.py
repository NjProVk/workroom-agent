"""The demo's scene of requests that can be switched off one by one. record.py runs it with the others."""
from __future__ import annotations

from pathlib import Path

from scenes import VIEW_PARK, Scene, last_user, calls_made, other_projects, step
from scenes_beside import ORDER_OLD, SITE_CSS, SITE_HTML, Folder, serve

# The page is drawn anew when a file of it changes, as development servers do.
RELOADS = """<script>
setInterval(async () => { if (await (await fetch("/changed")).text() !== "%s") location.reload(); }, 200);
</script>
"""


class LiveFolder(Folder):
    def do_GET(self):
        changed = str(max(file.stat().st_mtime_ns for file in self.server.folder.iterdir() if file.is_file()))
        if self.path == "/changed":
            body = changed.encode()
        elif self.path.split("?")[0] == "/":
            body = (self.server.folder / "index.html").read_bytes() + (RELOADS % changed).encode()
        else:
            return super().do_GET()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


# Larger letters than in the other clip of this site: the page stands beside the chat here.
LARGER = [("font-size: 50px", "font-size: 62px"), ("width: 600px", "width: 760px"), ("font: 18px/1.55", "font: 23px/1.5"), ("width: 470px", "width: 620px"),
          ("font: 600 14px", "font: 600 20px"), ("font-size: 21px", "font-size: 30px"), ("margin-top: 74px", "margin-top: 44px"), ("width: 270px; height: 270px", "width: 290px; height: 290px")]
SITE = SITE_CSS
for was, now in LARGER:
    ORDER_OLD, SITE = ORDER_OLD.replace(was, now), SITE.replace(was, now)
ORDER_NEW = ORDER_OLD.replace("padding: 9px 16px", "padding: 18px 38px").replace("#b9a58f", "#2f7d4f").replace("600 20px", "600 27px")
BUTTON = '  <button class="order">Order ahead</button>\n'
CARD_OLD = ".card { flex: 1; padding: 18px 22px; border-radius: 12px; background: #fff; box-shadow: 0 1px 3px #0002; }"
CARD_NEW = ".card { flex: 1; padding: 18px 22px; border-radius: 12px; background: #4a3425; color: #fbf3e6; box-shadow: 0 1px 3px #0002; }"
CUP = ".cup { position: absolute;"
OFFER = '  <p class="offer">Every fifth coffee is on us</p>\n'
OFFER_CSS = ".offer { width: 470px; margin: 22px 0 0; padding: 14px 22px; border-radius: 12px; background: #f3cf8b; font-size: 30px; }\n"


class Layers(Scene):
    """Three requests to one page. The second is switched off with its eye and leaves the page, the third stays;
    then it is back, and is said in other words. The page stands in the browser panel, served from the project."""
    settings = {"planning_enabled": False, "plan_read": False, "permission_mode": "acceptEdits", "use_mcp": True, "mcp_enabled": ["browser"],
                "embedded_browser": True, "layers_touched": "keep", "ui_scale": 115}
    title = "Front page of Grain"
    asked = [
        ("button larger", "Make the order button larger and green",
         [step("button", "edit_file", {"path": "style.css", "old_string": ORDER_OLD, "new_string": ORDER_NEW})],
         "The button is larger and green (`style.css`)."),
        ("fifth", "Add: every fifth coffee is on us",
         [step("offer", "edit_file", {"path": "index.html", "old_string": BUTTON, "new_string": BUTTON + OFFER}),
          step("offer-look", "edit_file", {"path": "style.css", "old_string": CUP, "new_string": OFFER_CSS + CUP})],
         "It stands under the button, on a warm ground."),
        ("cards dark", "Make the cards dark, like coffee",
         [step("cards", "edit_file", {"path": "style.css", "old_string": CARD_OLD, "new_string": CARD_NEW})],
         "The three cards are coffee-brown now, with light letters."),
        ("tenth", "Add: every tenth coffee is on us",
         [step("tenth", "edit_file", {"path": "index.html", "old_string": "Every fifth coffee is on us", "new_string": "Every tenth coffee is on us"})],
         "It says so now. The button and the cards stayed as they were."),
    ]

    def answer(self, messages, request):
        if not request.get("tools"):
            return {"text": self.side, "wait": 0.05}
        seen, said = calls_made(messages), last_user(messages)
        for words, _whole, steps, final in reversed(self.asked):
            if words in said:
                return next((move for move in steps if move["tool"]["id"] not in seen), {"text": final})
        return self.final

    def make_projects(self, base: Path):
        project = base / "coffee-site"
        project.mkdir(parents=True, exist_ok=True)
        (project / "index.html").write_text(SITE_HTML, encoding="utf-8", newline="\n")
        (project / "style.css").write_text(SITE, encoding="utf-8", newline="\n")
        self.site = serve(LiveFolder, 5173, folder=project)
        return [("coffee-site", project)] + other_projects(base)

    def close(self):
        self.site.shutdown()

    def ask(self, stage, number, delay):
        stage.click("#prompt")
        stage.type(self.asked[number][1], delay=delay)
        stage.pause(300)
        stage.page.keyboard.press("Enter")
        stage.wait(f"#messages >> text={self.asked[number][3].split('`')[0].strip(' (')}", timeout=120_000)
        stage.wait(f"#messages .layer-card >> nth={number}", timeout=60_000)

    def run(self, stage):
        page = stage.page
        # Before the clip: the page open in the browser panel beside the chat, and the first two requests done.
        page.locator('[data-action="toggle-details"]').first.click()
        page.locator('[data-action="details-tab"][data-tab="browser"]').click()
        page.locator('.browser-panel [data-browser="start"]').first.click()
        stage.wait(".browser-image", timeout=120_000)
        address = page.locator(".browser-url").first
        address.fill(f"http://localhost:{self.site.server_port}/")
        address.press("Enter")
        page.wait_for_function("document.querySelector('.browser-url').value.includes('localhost')")
        page.locator('[data-action="toggle-sidebar"]').first.click()
        page.evaluate("document.documentElement.style.setProperty('--details-width', '640px')")  # as wide as its edge is dragged
        self.ask(stage, 0, 0)
        self.ask(stage, 1, 0)
        page.mouse.move(*VIEW_PARK)
        stage.pause(2000)
        stage.record()
        stage.caption("Two requests are done. One more")
        stage.pause(900)
        self.ask(stage, 2, 26)
        cards = page.locator("#messages .layer-card")
        stage.caption("Under each answer stands its request, with an eye")
        stage.pause(1700)
        # The second request is off: its line and its look leave the files, the dark cards that came after it stay.
        eye = cards.nth(1).locator(".layer-eye")
        eye.scroll_into_view_if_needed()
        stage.pause(500)
        stage.point(eye)
        stage.pause(300)
        stage.caption("Close the eye: only the lines of this request leave the code")
        page.mouse.down()
        page.mouse.up()
        stage.wait("#messages .layer-card.off")
        stage.pause(2600)
        stage.caption("What you asked for after it stays")
        stage.pause(2200)
        stage.caption("Open it, and they are back")
        page.mouse.down()
        page.mouse.up()
        page.locator("#messages .layer-card.off").wait_for(state="detached")
        stage.pause(2200)
        stage.caption("Or say it in other words")
        stage.click(cards.nth(1).locator('[data-action="layer-reword"]'))
        field = stage.wait("#layer-words").first
        stage.pause(400)
        field.press("Control+a")
        stage.type(self.asked[3][1], delay=26)
        stage.pause(500)
        stage.click('[data-action="layer-reword-send"]')
        stage.wait("#messages >> text=stayed as they were", timeout=120_000, within=4)
        stage.caption("Only this request changes")
        page.mouse.move(*VIEW_PARK, steps=12)
        stage.pause(3200)
