"""The demo's scenes of what the app does beside a usual turn: places of a page pointed at. record.py runs
them with the others."""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from scenes import (CLI_NEW, CLI_OLD, TABLE_NEW, TABLE_OLD, TESTS_NEW, TESTS_OLD, VIEW_PARK, Hero, Scene, other_projects, step,
                    todos)


# ---------------------------------------------------------------- a site of the user's own, on this computer

SITE_CSS = """body { margin: 0; background: #fbf7f0; color: #241a12; font: 18px/1.55 Georgia, serif; }
header { display: flex; justify-content: space-between; padding: 22px 64px; }
nav a { margin-left: 28px; color: inherit; text-decoration: none; font-size: 16px; }
main { position: relative; padding: 34px 64px; }
h1 { width: 600px; margin: 14px 0 18px; font-size: 50px; line-height: 1.12; }
.lead { width: 470px; margin: 0 0 26px; color: #6a5a4c; }

.order {
  padding: 9px 16px;
  border: 0;
  border-radius: 6px;
  background: #b9a58f;
  color: #fff;
  font: 600 14px "Segoe UI", sans-serif;
}

.cards { display: flex; gap: 20px; margin-top: 74px; }
.card { flex: 1; padding: 18px 22px; border-radius: 12px; background: #fff; box-shadow: 0 1px 3px #0002; }
.card h3 { margin: 0; font-size: 21px; }
.card small { color: #8b7a6a; }
.cup { position: absolute; right: 90px; top: 30px; width: 270px; height: 270px; border-radius: 50%; background: #ead9c4; }
"""
SITE_HTML = """<!doctype html>
<html lang="en">
<title>Grain · coffee</title>
<link rel="stylesheet" href="style.css">
<header><b>Grain</b><nav><a href="#">Menu</a><a href="#">About</a><a href="#">Find us</a></nav></header>
<main>
  <div class="cup"></div>
  <h1>We make coffee and it will be waiting for you</h1>
  <p class="lead">We roast on Wednesdays and brew every day. Order ahead and pick it up on your way.</p>
  <button class="order">Order ahead</button>
  <section class="cards">
    <div class="card"><h3>Espresso</h3><small>dense, with chocolate</small></div>
    <div class="card"><h3>Flat white</h3><small>soft, never bitter</small></div>
    <div class="card"><h3>Filter</h3><small>light, of the week's roast</small></div>
  </section>
</main>
</html>
"""


class Folder(BaseHTTPRequestHandler):
    """A project's folder as its own development server shows it."""
    def log_message(self, *_args):
        pass

    def do_GET(self):
        name = self.path.split("?")[0].strip("/") or "index.html"
        file = self.server.folder / name
        if not file.is_file():
            return self.send_error(404)
        body = file.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/css" if name.endswith(".css") else "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def serve(handler, port=0, **state):
    """A small server of the clip's own, at the port asked for or, when somebody has it, at any."""
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    except OSError:
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    for name, value in state.items():
        setattr(server, name, value)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


# ---------------------------------------------------------------- pointing at a page

ORDER_OLD = """  padding: 9px 16px;
  border: 0;
  border-radius: 6px;
  background: #b9a58f;
  color: #fff;
  font: 600 14px "Segoe UI", sans-serif;
"""
ORDER_NEW = """  padding: 15px 30px;
  border: 0;
  border-radius: 8px;
  background: #2f7d4f;
  color: #fff;
  font: 600 19px "Segoe UI", sans-serif;
"""
TITLE_OLD = "<h1>We make coffee and it will be waiting for you</h1>"
TITLE_NEW = "<h1>Your coffee is ready</h1>"


class Point(Scene):
    """Places of a page pointed at in the browser panel, a few words at each, all of them sent as one
    message; after the turn the answer shows each place before and after. The browser is the agent's own
    (a hidden Chrome), the site is served from the project's folder on this computer."""
    settings = {"planning_enabled": False, "plan_read": False, "permission_mode": "acceptEdits", "use_mcp": True,
                "mcp_enabled": ["browser"], "embedded_browser": True, "point_edit": True}
    title = "Front page of Grain"
    steps = [step("button", "edit_file", {"path": "style.css", "old_string": ORDER_OLD, "new_string": ORDER_NEW},
                  thinking="The first place is .order in style.css: more padding, larger letters, a green of the page's own warmth."),
             step("headline", "edit_file", {"path": "index.html", "old_string": TITLE_OLD, "new_string": TITLE_NEW},
                  thinking="The second is the headline in index.html.")]
    final = {"thinking": "Both places are changed.",
             "text": "Both are done: the button is larger and green (`style.css`), and the headline says it in four words (`index.html`)."}

    def make_projects(self, base: Path):
        project = base / "coffee-site"
        project.mkdir(parents=True, exist_ok=True)
        (project / "index.html").write_text(SITE_HTML, encoding="utf-8", newline="\n")
        (project / "style.css").write_text(SITE_CSS, encoding="utf-8", newline="\n")
        self.site = serve(Folder, 5173, folder=project)
        return [("coffee-site", project)] + other_projects(base)

    def close(self):
        self.site.shutdown()

    def spot(self, stage, words, tag):
        """Where the middle of a site's element is on the panel's picture: the site drawn once more, aside."""
        if not hasattr(self, "aside"):
            view = stage.page.locator(".browser-image").first
            size = view.evaluate("(image) => [image.naturalWidth, image.naturalHeight]")
            self.aside = stage.page.context.browser.new_page(viewport={"width": size[0], "height": size[1]})
            self.aside.goto(f"http://localhost:{self.site.server_port}/")
            self.size = size
        box = self.aside.locator(tag, has_text=words).first.bounding_box()
        layer = stage.page.locator("#browser-tab-content .point-layer").bounding_box()
        across, down = layer["width"] / self.size[0], layer["height"] / self.size[1]
        return layer["x"] + (box["x"] + min(box["width"] / 2, 260)) * across, layer["y"] + (box["y"] + box["height"] / 2) * down

    def point(self, stage, words, tag, note):
        page = stage.page
        x, y = self.spot(stage, words, tag)
        page.mouse.move(x, y, steps=26)
        stage.wait(".point-hover bdi")
        stage.pause(700)
        page.mouse.click(x, y)
        field = stage.wait(".point-editor textarea").first
        stage.pause(350)
        stage.type(note, delay=38)
        stage.pause(700)
        field.press("Enter")
        stage.pause(500)

    def run(self, stage):
        page = stage.page
        # Before the clip: the chat's browser started, the site open in it, the panel in a tab of its own.
        page.locator('[data-action="toggle-details"]').first.click()
        page.locator('[data-action="details-tab"][data-tab="browser"]').click()
        page.locator('.browser-panel [data-browser="start"]').first.click()
        stage.wait(".browser-image", timeout=120_000)
        address = page.locator(".browser-url").first
        address.fill(f"http://localhost:{self.site.server_port}/")
        address.press("Enter")
        page.wait_for_function("document.querySelector('.browser-url').value.includes('localhost')")
        stage.pause(1500)
        page.locator('[data-browser="open-page"]').first.click()
        stage.wait("#browser-tab-content .browser-image")
        page.locator('[data-action="toggle-details"]').first.click()  # one view of the browser is enough
        page.mouse.move(900, 740)
        stage.pause(1800)
        stage.record()
        stage.caption("Your page in the agent's browser")
        stage.pause(1500)
        stage.click("#browser-tab-content .point-toggle")
        stage.caption("Point at what should change, and say how")
        stage.pause(400)
        self.point(stage, "Order ahead", "button", "Larger, and green")
        self.point(stage, "We make coffee", "h1", "Shorter: Your coffee is ready")
        stage.caption("All the places go as one message")
        stage.pause(700)
        stage.click('#browser-tab-content [data-point="send"]')
        stage.pause(700)
        stage.click("#code-tab")
        stage.wait("#messages .points-sent")
        stage.caption("The agent finds each place in the code")
        stage.wait("#messages >> text=in four words", timeout=120_000, within=5)
        after = stage.wait("#messages .point-pair", timeout=60_000, within=2)
        stage.pause(900)
        stage.caption("Under the answer: each place before and after")
        page.mouse.move(*VIEW_PARK, steps=10)
        after.first.evaluate("(pair) => pair.parentElement.parentElement.scrollIntoView({ block: 'center', behavior: 'smooth' })")
        stage.pause(600)
        stage.focus(stage.around(after), zoom=1.45)
        stage.pause(3600)
        stage.focus(None)
        stage.caption("And the page itself")
        stage.click('.surface-tab.browser-tab, [data-action="browser-tab"]')
        stage.wait("#browser-tab-content .browser-image")
        page.mouse.move(900, 740, steps=10)
        stage.pause(2600)
        stage.stop()


# ---------------------------------------------------------------- the guide's first picture

class Home(Scene):
    """No clip: one picture of a chat at rest, its last turn done, with the activity panel beside it."""
    settings = {"permission_mode": "bypassPermissions", "plan_read": False}
    paced = True
    steps = [step("todo-1", "todo_write", todos("completed", "completed", "in_progress")),
             step("edit-table", "edit_file", {"path": "csv2md/table.py", "old_string": TABLE_OLD, "new_string": TABLE_NEW}),
             step("edit-cli", "edit_file", {"path": "csv2md/cli.py", "old_string": CLI_OLD, "new_string": CLI_NEW}),
             step("edit-tests", "edit_file", {"path": "tests/test_table.py", "old_string": TESTS_OLD, "new_string": TESTS_NEW}),
             step("run-tests", "run_command", {"cmd_command": "python -m unittest -v", "description": "Run all the tests"}),
             step("todo-2", "todo_write", todos("completed", "completed", "completed"))]
    final = Hero.final

    def run(self, stage):
        page = stage.page
        page.locator("#prompt").click()
        page.keyboard.type(Hero.prompt)
        page.keyboard.press("Enter")
        stage.wait("#messages >> text=4 tests pass")
        page.locator('[data-action="toggle-details"]').first.click()
        page.locator('[data-action="details-tab"][data-tab="activity"]').click()
        stage.pause(2500)
        stage.shot("home")


BESIDE = {"point": Point, "home": Home}
