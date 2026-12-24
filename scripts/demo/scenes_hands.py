"""The demo's scenes of what is done by hand once, or beside the agent: something shown to the app on a site and done
again by it, a line the agent adds to a file closed to it, a question about anything on the screen. record.py runs them
with the others."""
from __future__ import annotations

import json
import os
import queue
import re
import threading
import time
from datetime import date
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import style
from scenes import VIEW_PARK, Scene, calls_made, other_projects, step
from scenes_beside import serve


# ---------------------------------------------------------------- a supplier's site, on this computer

HOST = "maplepaper.example"
MAIL, PASSWORD = "hello@cornercafe.example", "paper-boat-27"  # of an account that is in this clip alone
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
SHOP_CSS = """* { box-sizing: border-box; }
body { margin: 0; background: #fbf7f1; color: #2b211a; font: 2.1vw/1.45 "Segoe UI", sans-serif; }
header { display: flex; align-items: center; justify-content: space-between; padding: 1.6vw 6vw; background: #8a3b1c; color: #fff; }
header b { font: 700 2.7vw Georgia, serif; }
header span { opacity: .85; }
main { padding: 3vw 6vw; }
h1 { margin: 0 0 2vw; font: 700 4vw/1.1 Georgia, serif; }
form { width: 46vw; margin: 1vw auto; padding: 3vw 4vw; border-radius: 1.4vw; background: #fff; box-shadow: 0 .3vw 1.6vw #0001; }
label { display: block; margin: 1.4vw 0 .5vw; color: #7b6a5c; }
input, select { width: 100%; padding: 1vw 1.3vw; border: .15vw solid #d9ccbd; border-radius: .7vw; background: #fff; color: inherit; font: inherit; }
input:focus, select:focus { border-color: #c4602f; outline: none; }
button, .get { padding: 1vw 2.4vw; border: 0; border-radius: .7vw; background: #c4602f; color: #fff; text-decoration: none; }
button, .get { font: 600 2.1vw "Segoe UI", sans-serif; }
form button { width: 100%; margin-top: 2.4vw; }
.news { display: block; margin-bottom: 2.4vw; padding: 1.3vw 2vw; border-radius: 1vw; background: #f3dfc4; color: #8a3b1c; }
.news { font-weight: 600; text-decoration: none; }
.period { display: flex; align-items: center; gap: 2vw; margin-bottom: 2.2vw; }
.period label { margin: 0; }
.period select { width: 32vw; appearance: none; background: #fff url("ARROW") no-repeat right 1.4vw center / 1.7vw; }
.invoice { display: flex; align-items: center; justify-content: space-between; padding: 1.8vw 2.4vw; border-radius: 1vw; }
.invoice { background: #fff; box-shadow: 0 .2vw 1vw #0001; }
.invoice small { display: block; color: #7b6a5c; font-size: 1.7vw; }
.soon { color: #7b6a5c; }
""".replace("ARROW", "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 10 6'%3E"
                     "%3Cpath d='M1 1l4 4 4-4' fill='none' stroke='%237b6a5c' stroke-width='1.4'/%3E%3C/svg%3E")


def months_back(count: int) -> tuple[int, int]:
    """The year and the month so many months ago."""
    whole = date.today().year * 12 + date.today().month - 1 - count
    return whole // 12, whole % 12 + 1


class Supplier(BaseHTTPRequestHandler):
    """The site of the clip. The agent's browser asks for it through this server as its proxy: the address on screen is
    an example one, and nothing leaves the computer. It answers as a site far away does, not at once (server.far)."""
    def log_message(self, *_args):
        pass

    def do_CONNECT(self):
        self.send_error(502)

    def answer(self, body: bytes, kind="text/html; charset=utf-8", status=200, **headers):
        self.send_response(status)
        for name, value in {"Content-Type": kind, "Content-Length": len(body), "Cache-Control": "no-store", **headers}.items():
            self.send_header(name.replace("_", "-"), str(value))
        self.end_headers()
        self.wfile.write(body)

    def page(self, title, body, account=""):
        self.answer(f'<!doctype html><html lang="en"><meta charset="utf-8"><title>{title}</title><style>{SHOP_CSS}</style>'
                    f"<header><b>Maple Paper</b><span>{account}</span></header><main>{body}</main>".encode())

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        time.sleep(self.server.far)
        self.answer(b"", status=303, Location="/invoices")

    def do_GET(self):
        url = urlsplit(self.path)
        if url.netloc not in {"", HOST}:
            return self.send_error(404)
        time.sleep(self.server.far if url.path != "/" else 0)
        if url.path == "/":
            return self.page("Maple Paper", '<form method="post" action="/login"><h1>Sign in</h1>'
                             '<label for="mail">E-mail</label><input id="mail" name="mail">'
                             '<label for="word">Password</label><input id="word" name="password" type="password"><button>Sign in</button></form>')
        if url.path == "/news":
            return self.page("Gift wrap", "<h1>Gift wrap from recycled paper</h1><p>Twelve patterns, printed with water-based ink. "
                             "In the shop from January.</p>", "Corner Café")
        if url.path == "/invoices":
            return self.page("Invoices", self.invoices(parse_qs(url.query).get("month", [""])[0]), "Corner Café")
        if url.path.startswith("/file/"):
            return self.answer(b"%PDF-1.4\n% " + url.path.encode() + b"\n", "application/pdf",
                               Content_Disposition=f'attachment; filename="invoice-{url.path[6:]}.pdf"')
        self.send_error(404)

    @staticmethod
    def invoices(chosen):
        rows = [(f"{year}-{month:02}", f"{MONTHS[month - 1]} {year}") for year, month in map(months_back, range(6))]
        chosen = chosen or rows[0][0]
        options = "".join(f'<option value="{value}"{" selected" if value == chosen else ""}>{name}</option>' for value, name in rows)
        name = dict(rows)[chosen]
        row = '<p class="soon">This month\'s invoice comes on its last day.</p>' if chosen == rows[0][0] else \
            (f'<div class="invoice"><span><b>Invoice {chosen}</b><small>{name} · 184.20 EUR</small></span>'
             f'<a class="get" href="/file/{chosen}">Download</a></div>')
        return ('<a class="news" href="/news">New: gift wrap from recycled paper</a><h1>Invoices</h1><div class="period">'
                f'<label for="month">Month</label><select id="month" onchange="location=\'/invoices?month=\'+this.value">{options}</select></div>{row}')


def chat(bridge, project: Path, title: str) -> dict:
    """A chat the person has already, with nothing said in it yet."""
    session = bridge.store.create(str(project), bridge.settings.public())
    session.update(title=title, workspace_id=bridge.settings.values["active_workspace"])
    bridge.sessions[session["id"]] = session
    return session


class Panel:
    """The site in the app's browser panel, used as a person uses it. Where an element is on the panel's picture is
    found on the same page drawn once more, aside."""
    def __init__(self, stage, port):
        self.stage, self.page, self.port = stage, stage.page, port
        self.size = stage.page.locator("#browser-tab-content .browser-image").evaluate("(image) => [image.naturalWidth, image.naturalHeight]")
        self.aside = stage.page.context.browser.new_page(viewport={"width": self.size[0], "height": self.size[1]})

    def look(self, path):
        self.aside.goto(f"http://127.0.0.1:{self.port}{path}")

    def spot(self, selector):
        box = self.aside.locator(selector).first.bounding_box()
        image = self.page.locator("#browser-tab-content .browser-image").bounding_box()
        across, down = image["width"] / self.size[0], image["height"] / self.size[1]
        return image["x"] + (box["x"] + min(box["width"] / 2, 220)) * across, image["y"] + (box["y"] + box["height"] / 2) * down

    def click(self, selector, steps=20):
        x, y = self.spot(selector)
        self.page.mouse.move(x, y, steps=steps)
        self.stage.pause(150)
        self.page.mouse.click(x, y)

    def shows(self, words):
        """Until the panel's picture is of a page whose address has these words."""
        started = time.time()
        self.page.wait_for_function("(words) => document.querySelector('#browser-tab-content .browser-url').value.includes(words)", arg=words)
        self.stage.shorten(started, 0.5)


BESIDE_SITE = (1400, 560)  # where the pointer rests: by the site's picture, on nothing
# The window's own part that scrolls, moved until a thing in it ends at this height of the page.
SCROLL = "(part, end) => part.closest('.shown-main').scrollBy({ top: part.getBoundingClientRect().bottom - end, behavior: 'smooth' })"


# ---------------------------------------------------------------- shown once, done from then on

class Actions(Scene):
    """Something done once on a site in the browser panel, written down by the app as steps, put in order, and from then
    on done by the app itself, with no model. The browser is the agent's own (a hidden Chrome), the site is a supplier's
    made up for the clip and served on this computer."""
    name = "Paper invoice"

    def __init__(self):
        self.site = serve(Supplier, far=0)

    def extra_settings(self):
        return {"use_mcp": True, "mcp_enabled": ["browser"], "embedded_browser": True, "schedules_enabled": True}

    def prepare(self, settings, url, base):
        # Settings -> Proxies: the agent's browser goes out through the clip's own server, whatever it asks for.
        settings.values["proxies"] = [{"id": "clip", "name": "clip", "kind": "http", "host": "127.0.0.1", "port": self.site.server_port,
                                       "note": "", "defaults": ["browser"], "enabled": True, "local_port": 0}]

    def make_projects(self, base: Path):
        project = base / "bookkeeping"
        (project / "invoices").mkdir(parents=True, exist_ok=True)
        (project / "expenses.csv").write_text("date,what,amount\n", encoding="utf-8")
        self.folder = project / "invoices"
        return [("bookkeeping", project)] + other_projects(base)

    def ready(self, bridge):
        from PySide6.QtWidgets import QFileDialog
        bridge.lock_desk.secret_desk.save({"name": "Maple Paper", "kind": "password", "source": "kept", "value": PASSWORD})
        chat(bridge, self.folder.parent, "Bookkeeping")
        # The system's own dialog for a folder: a window no recording shows. It says the project's folder.
        self.dialog, QFileDialog.getExistingDirectory = QFileDialog.getExistingDirectory, lambda *_args, **_named: str(self.folder)

    def close(self):
        from PySide6.QtWidgets import QFileDialog
        QFileDialog.getExistingDirectory = self.dialog
        self.site.shutdown()

    def run(self, stage):
        page = stage.page
        # Before the clip: the chat's browser started, the site open in it, the panel in a tab of its own. The side panel
        # stands on the folder the file will come to, and is put away until then.
        page.locator('[data-action="session"]').first.click()
        page.locator('[data-action="toggle-details"]').first.click()
        page.locator('[data-action="details-tab"][data-tab="browser"]').click()
        page.locator('.browser-panel [data-browser="start"]').first.click()
        stage.wait(".browser-image", timeout=120_000)
        address = page.locator(".browser-url").first
        address.fill(f"http://{HOST}/")
        address.press("Enter")
        page.wait_for_function("(host) => document.querySelector('.browser-url').value.includes(host)", arg=HOST)
        stage.pause(1500)
        page.locator('[data-browser="open-page"]').first.click()
        page.locator('[data-action="details-tab"][data-tab="files"]').click()
        page.locator('#details-content [data-action="open-folder"]', has_text="invoices").click()
        stage.wait("#details-content .file-back")
        page.locator('[data-action="toggle-details"]').first.click()
        stage.wait("#browser-tab-content .browser-image")
        page.mouse.move(*BESIDE_SITE)
        stage.pause(1500)
        panel = Panel(stage, self.site.server_port)
        steps = page.locator("#browser-tab-content .shown-steps li")
        year, month = months_back(1)
        stage.record()
        stage.caption("Show it once: press Record")
        stage.pause(1100)
        stage.click("#browser-tab-content .shown-record")
        stage.wait(steps.nth(0))
        stage.caption("Do it as you always do")
        panel.look("/")
        panel.click("#mail")
        stage.type(MAIL, delay=24)
        panel.click("#word", steps=8)
        stage.type(PASSWORD, delay=30)
        panel.click("button", steps=8)
        panel.shows("/invoices")
        stage.pause(200)
        # A click that was not meant, and back again.
        panel.look("/invoices")
        panel.click(".news", steps=14)
        panel.shows("/news")
        stage.caption("A wrong click? Just go back")
        stage.pause(600)
        stage.click('#browser-tab-content [data-browser="back"]', steps=14)
        panel.shows("/invoices")
        stage.caption("Choose the month, take the invoice")
        stage.pause(150)
        panel.click("#month")
        stage.pause(250)
        stage.click(page.locator(".inline-select-menu [role=option]", has_text=f"{MONTHS[month - 1]} {year}"), steps=8)
        panel.shows("month=")
        panel.look(f"/invoices?month={year}-{month:02}")
        stage.pause(100)
        panel.click(".get")
        stage.wait(steps.nth(7))
        stage.caption("Each step is written down in words")
        left, top, width, height = stage.around("#browser-tab-content .shown-side h3, #browser-tab-content .shown-steps")
        stage.focus((left, top, width, height + 60), zoom=1.6)  # the last step above the caption
        stage.pause(1300)
        stage.click('#browser-tab-content [data-shown="stop"]', steps=14)
        # What was written down, put in order: the camera stays on the lower part of the window, and what matters is
        # scrolled into it.
        rows = page.locator(".shown-modal .shown-step")
        stage.wait(rows.nth(7), within=0.4)
        left, top, width, height = stage.around(".shown-modal .shown-main")
        stage.focus((left, top + height - 444, width, 444), zoom=1.7)
        rows.nth(6).evaluate(SCROLL, 725)
        stage.caption("The wrong click is left out, the password stays in Secrets")
        stage.pause(2500)
        stage.caption(f"Not {MONTHS[month - 1]}: always the last month")
        stage.click(rows.nth(6).locator('[data-action="shown-offer"]'))
        stage.pause(1100)
        stage.caption(None)
        page.locator(".shown-modal .shown-foot").evaluate(SCROLL, 700)
        stage.pause(350)
        stage.click("#shown-name", steps=12)
        stage.type(self.name, delay=40)
        stage.click('[data-action="shown-save"]', steps=12)
        # Where the file goes and when, and the first run.
        stage.wait('.shown-modal [data-action="shown-run"]')
        stage.pause(200)
        stage.caption("Where the file goes, and when")
        page.locator("#shown-folder").evaluate(SCROLL, 500)
        stage.pause(500)
        stage.click('.shown-modal [data-action="shown-folder"]', steps=14)
        stage.pause(400)
        stage.click(page.locator("#shown-repeat").locator("xpath=..").locator(".inline-select-trigger"), steps=14)
        stage.pause(300)
        stage.click(page.locator(".inline-select-menu [role=option]", has_text="Every month"), steps=10)
        stage.pause(900)
        self.site.far = 0.8
        stage.focus(None)
        stage.click('.shown-modal [data-action="shown-run"]')
        stage.caption("From now on the app does it by itself, without a model")
        # The run's own tab is in the panel before the window over it goes.
        page.wait_for_function("document.querySelector('#browser-tab-content .browser-tabs').selectedOptions[0]?.text.startsWith('Action')")
        stage.click('.shown-modal [data-action="close-modal"]', steps=8)
        page.mouse.move(*BESIDE_SITE, steps=10)
        stage.wait("#toasts >> text=Done in", timeout=60_000, within=5)
        stage.pause(1000)
        stage.click('[data-action="toggle-details"]')
        came = page.locator("#details-content .file-row", has_text=f"invoice-{year}-{month:02}.pdf")
        stage.wait(came)
        stage.caption("The invoice is in the project, now and every month")
        stage.focus(stage.around(page.locator(".details-tabs").or_(came)), zoom=1.8)
        stage.pause(900)
        stage.stop()


# ---------------------------------------------------------------- a line for a closed file

KEY, SECRET = "made-up-key-0123456789", "[[SECRET:Payments_key]]"  # as it stands in the code, and as a model reads it
PAY_HEAD = f'''"""Take the payment for an order."""
import json
import urllib.request

PAY_KEY = "{KEY}"
'''
PAY_HEAD_NEW = '''"""Take the payment for an order."""
import json
import os
import urllib.request

PAY_KEY = os.environ["PAY_KEY"]
'''
PAY = PAY_HEAD + '''URL = "https://pay.example/v1/charges"


def charge(order, amount):
    body = {"order": order, "amount": amount}
    return urllib.request.Request(
        URL, json.dumps(body).encode(),
        {"Authorization": f"Bearer {PAY_KEY}"})
'''
PAY_TEST = '''import os
import unittest

os.environ["PAY_KEY"] = "for-the-tests"
import pay


class Charge(unittest.TestCase):
    def test_the_key_goes_with_the_request(self):
        sent = pay.charge("A-7", 12.5)
        self.assertEqual(sent.get_header("Authorization"), "Bearer for-the-tests")
'''
ENV = """# this computer only
PORT=8080
DB_PASSWORD=made-up-as-well-42
MAIL_TOKEN=and-this-one-too-7
"""


class EnvLine(Scene):
    """A key taken out of the code by an agent that sees neither the key nor the file it goes to: .env is closed to
    every model (Settings -> Locks), the key is one of the user's own Secrets, and the card shows the line to add."""
    settings = {"planning_enabled": False, "plan_read": False, "permission_mode": "acceptEdits",
                "permission_allow": ["run_command(python -m unittest*)"]}
    title = "Payments of coffee-orders"
    warm = "What does pay.py do?"
    read = step("code", "read_file", {"path": "pay.py"})
    known = {"text": "It makes the request that charges an order: `charge(order, amount)`, sent to `pay.example` with the "
                     "payment key."}
    prompt = "Take the payment key out of pay.py, it belongs in .env"
    steps = [step("look", "read_file", {"path": ".env"}, thinking="What names does .env have already?"),
             {**step("line", "write_file", {"path": ".env", "content": f"PAY_KEY={SECRET}"},
                     thinking="It is closed to me. A line can be added to it unseen, so I give only the new one."), "wait": 2.2},
             step("edit", "edit_file", {"path": "pay.py", "old_string": PAY_HEAD.replace(KEY, SECRET), "new_string": PAY_HEAD_NEW},
                  thinking="Now the code reads it from the environment."),
             step("tests", "run_command", {"cmd_command": "python -m unittest", "description": "Run the tests"})]
    final = {"text": "The key is out of the code: `pay.py` reads `PAY_KEY` from the environment, and the line is in `.env`. The test passes. "
                     "I have seen neither the key nor the rest of that file."}

    def make_projects(self, base: Path):
        project = base / "coffee-orders"
        project.mkdir(parents=True, exist_ok=True)
        for name, text in {"pay.py": PAY, "test_pay.py": PAY_TEST, ".env": ENV, ".gitignore": ".env\n"}.items():
            (project / name).write_text(text, encoding="utf-8", newline="\n")
        self.project, self.told = project, set()
        return [("coffee-orders", project)] + other_projects(base)

    def prepare(self, settings, url, base):
        settings.values["locks_enabled"] = True

    def ready(self, bridge):
        bridge.lock_desk.secret_desk.save({"name": "Payments key", "kind": "token", "source": "kept", "value": KEY})
        bridge.lock_desk.list(self.project).set_rules([{"rule": "/.env", "who": "nobody"}])

    def answer(self, messages, request):
        # What the clip says of every model holds for the clip's own: what it is sent is looked through (run).
        sent = json.dumps(messages)
        self.told |= {value for value in (KEY, "made-up-as-well-42", "and-this-one-too-7") if value in sent}
        if request.get("tools") and self.prompt not in sent:
            return self.known if "code" in calls_made(messages) else self.read
        return super().answer(messages, request)

    def file(self, stage, name):
        """A file of the project in the side panel, in place of the one that is open."""
        stage.click("#details-content .file-back", steps=12)
        stage.click(stage.page.locator("#details-content .file-row", has_text=name), steps=8)
        stage.wait("#details-content .file-back")

    def run(self, stage):
        page = stage.page
        # Before the clip: a chat that has read the code, and the code beside it.
        page.locator("#prompt").fill(self.warm)
        page.keyboard.press("Enter")
        stage.wait("#messages >> text=It makes the request")
        page.locator('[data-action="toggle-details"]').first.click()
        page.locator('[data-action="details-tab"][data-tab="files"]').click()
        page.locator("#details-content .file-row").filter(has_text=re.compile(r"^pay\.py")).click()
        page.mouse.move(*VIEW_PARK)
        left, top, width, _height = stage.around(".details-tabs")
        code = (left, top, width, 450)  # from the panel's tabs down: the whole file stands above the caption
        stage.focus(code, zoom=1.8)
        stage.pause(1500)
        stage.record()
        stage.caption("A key, written right in the code")
        stage.pause(2400)
        stage.focus(None)
        stage.caption("Ask the agent to move it to .env")
        stage.click("#prompt")
        stage.type(self.prompt, delay=26)
        page.keyboard.press("Enter")
        refused = stage.wait(page.locator("#messages .lock-notice", has_text="closed to AI"), within=2.5)
        stage.caption(".env is closed to every model: it cannot look inside")
        stage.focus(refused.last, zoom=1.6)
        add = stage.wait('#question [data-action="answer"][data-value="y"]')
        stage.pause(300)
        stage.caption("It may add a line. You see it whole, the secret by its name")
        stage.focus("#question", zoom=1.6)
        stage.pause(3400)
        stage.click(add)
        stage.caption("Then it changes the code, and runs the test")
        stage.wait("#messages >> text=The key is out of the code", within=4)
        stage.pause(1500)
        stage.focus(code, zoom=1.8)
        stage.pause(400)
        self.file(stage, re.compile(r"^pay\.py"))
        stage.pause(1700)
        self.file(stage, ".env")
        stage.caption("The line is in .env. No model has seen this file")
        stage.pause(2200)
        stage.stop()
        if self.told:
            raise RuntimeError(f"The model was sent {self.told}")


# ---------------------------------------------------------------- a question about the screen

DESKTOP = """<!doctype html><html lang="en"><meta charset="utf-8"><style>
* { box-sizing: border-box; }
body { margin: 0; height: 100vh; overflow: hidden; color: #24303a; font: 13px "Segoe UI", sans-serif;
  background: radial-gradient(900px 620px at 78% 12%, #f1b98a 0, transparent 70%),
    radial-gradient(1100px 800px at 12% 100%, #20485c 0, transparent 70%), linear-gradient(160deg, #35597a, #7a7f9c 60%, #b98b7f); }
.window { position: absolute; overflow: hidden; border-radius: 10px; background: #fff; box-shadow: 0 22px 60px #0007, 0 0 0 1px #0003; }
.title { display: flex; align-items: center; height: 34px; padding-left: 14px; background: #eef1f3; font-weight: 600; }
.title i { flex: 1; }
.title b { width: 44px; color: #55636e; font: 15px "Segoe UI Symbol", sans-serif; text-align: center; }
.tools { display: flex; gap: 22px; padding: 8px 16px; border-bottom: 1px solid #dde3e7; color: #46545f; }
.tools u { padding: 1px 7px; border: 1px solid #ccd4d9; border-radius: 4px; text-decoration: none; }
.line { display: flex; border-bottom: 1px solid #dde3e7; }
.line span { padding: 6px 14px; }
.line span:first-child { width: 74px; border-right: 1px solid #dde3e7; font-weight: 600; }
table { border-collapse: collapse; font-size: 13.5px; }
td, th { min-width: 112px; height: 27px; padding: 0 10px; border: 1px solid #e3e8eb; font-weight: 400; text-align: right; }
tr > :first-child { min-width: 40px; background: #f4f6f7; color: #75838d; text-align: center; }
tr:first-child th { background: #f4f6f7; color: #75838d; text-align: center; }
td:nth-child(2) { text-align: left; }
.head td:nth-child(n + 2) { background: #e2f0ea; font-weight: 600; }
.sum td:nth-child(n + 2) { border-top: 2px solid #4a9b7f; font-weight: 600; }
.chart { position: absolute; right: 22px; top: 176px; width: 250px; height: 214px; padding: 12px 16px; border: 1px solid #d5dce1; }
.chart { border-radius: 6px; background: #fff; }
.chart div { display: flex; align-items: flex-end; gap: 12px; height: 150px; margin-top: 10px; border-bottom: 1px solid #b9c3ca; }
.chart em { flex: 1; border-radius: 3px 3px 0 0; background: #4a9b7f; }
.tasks { position: absolute; inset: auto 0 0; display: flex; align-items: center; justify-content: center; gap: 12px; height: 46px; }
.tasks { background: #16222ce6; }
.tasks s { width: 26px; height: 26px; border-radius: 7px; }
#error .title { background: #fff; }
#error p { display: flex; gap: 18px; margin: 10px 22px; font-size: 15.5px; line-height: 1.5; }
#error p::before { content: "!"; flex: none; width: 42px; height: 42px; border-radius: 50%; background: #cf3f3f; color: #fff; }
#error p::before { font: 700 25px/41px "Segoe UI", sans-serif; text-align: center; }
#error footer { position: absolute; inset: auto 0 0; display: flex; justify-content: flex-end; gap: 10px; padding: 11px 18px; background: #f3f5f6; }
#error footer span { width: 92px; padding: 6px; border: 1px solid #bcc6cc; border-radius: 5px; background: #fff; font-size: 14px; text-align: center; }
</style>
<div class="window" id="tables" style="left: 96px; top: 44px; width: 1130px; height: 664px">
<div class="title">Coffee sales · Tables<i></i><b>–</b><b>□</b><b>×</b></div>
<div class="tools">File <span>Edit</span> <span>Insert</span> <span>Format</span> <span>Data</span> <span>View</span> <u>1.0</u> <u>€</u> <u>Σ</u></div>
<div class="line"><span>E9</span><span>=SUM(E3:E8)</span></div><table>ROWS</table><div class="chart"><b>Cups a month</b><div>BARS</div></div></div>
<div class="window" id="error" style="left: 452px; top: 262px; width: 486px; height: 196px"><div class="title">Tables<i></i><b>×</b></div>
<p><span>“Coffee sales” could not be saved to drive E:<br><b>Error 0x80070070</b></span></p>
<footer><span>Retry</span><span>Cancel</span></footer></div><div class="tasks">TASKS</div></html>"""
CUPS = [("January", 412, 288, 131), ("February", 398, 301, 127), ("March", 455, 334, 149), ("April", 471, 352, 158),
        ("May", 503, 377, 166), ("June", 528, 391, 183)]
WIDE, HIGH = 1440, 810  # the screen, as large as the recorder's pictures


def desktop() -> str:
    """A screen with somebody's program on it and its error over it: made up, as is all it says."""
    def row(number, cells, kind=""):
        return f'<tr class="{kind}">' + "".join(f"<td>{cell}</td>" for cell in [number, *cells, *[""] * (10 - len(cells))]) + "</tr>"
    totals = [sum(cups[at] for cups in CUPS) for at in (1, 2, 3)]
    rows = ["<tr>" + "".join(f"<th>{letter}</th>" for letter in ["", *"ABCDEFGHIJ"]) + "</tr>", row(1, []),
            row(2, ["Month", "Espresso", "Flat white", "Filter", "All"], "head"),
            *(row(number, [*cups, sum(cups[1:])]) for number, cups in enumerate(CUPS, 3)),
            row(9, ["Total", *totals, sum(totals)], "sum"), *(row(number, []) for number in range(10, 22))]
    bars = "".join(f'<em style="height: {sum(cups[1:]) / 11.5:.0f}%"></em>' for cups in CUPS)
    tasks = "".join(f'<s style="background: {colour}"></s>' for colour in ("#4fb58d", "#e6a04e", "#6e9fe0", "#d8716a", "#9a86d6"))
    return DESKTOP.replace("ROWS", "".join(rows)).replace("BARS", bars).replace("TASKS", tasks)


class Desk:
    """The made-up screen, the app's own windows over it (Qt's, drawn into memory and never shown) and the pointer, put
    together picture by picture. Qt's windows belong to its thread: what the scene does to them is done there (tick)."""

    ARROW = ((0, 0), (0, 19), (5, 14.5), (8.5, 22), (12, 20.4), (8.6, 13), (15, 13))  # as on the page (cursor.js)

    def __init__(self, bridge, folder: Path, font: str):
        from PySide6.QtCore import QTimer
        self.asks, self.folder, self.font, self.waiting = bridge.screen, folder, font, queue.SimpleQueue()
        self.screen = self.window = self.shots = None  # the screen as it is; the app's window over it, once it is there
        self.pointer, self.cross, self.pressed, self.drawn = (1180, 640), False, 0.0, 0.0
        self.timer = QTimer()
        self.timer.timeout.connect(self.tick)
        self.timer.start(20)

    def tick(self):
        while not self.waiting.empty():
            work, told, done = self.waiting.get()
            try:
                told.append((work(), None))
            except Exception as exc:  # told to the scene, which waits for it
                told.append((None, exc))
            done.set()
        if self.shots is not None and time.time() - self.drawn >= 0.08:
            self.drawn = time.time()
            path = self.folder / f"{len(self.shots):05d}.jpg"
            self.picture().save(str(path), "JPG", 95)
            self.shots.append((self.drawn, path))

    def do(self, work):
        """What work() says on the thread of Qt's windows."""
        told, done = [], threading.Event()
        self.waiting.put((work, told, done))
        if not done.wait(30):
            raise RuntimeError("Qt's thread did not answer")
        value, wrong = told[0]
        if wrong is not None:
            raise wrong
        return value

    # The picture --------------------------------------------------------------------------------------------------
    def now(self):
        """The screen with the time on its clock, written as the app writes it under a message."""
        from PySide6.QtCore import QRect, Qt
        from PySide6.QtGui import QColor, QFont, QPainter
        image = self.screen.copy()
        painter = QPainter(image)
        painter.setPen(QColor("#e4eaee"))
        painter.setFont(QFont(self.font, 10))
        painter.drawText(QRect(WIDE - 140, HIGH - 46, 120, 46), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, time.strftime("%I:%M %p"))
        painter.end()
        return image

    def picture(self):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
        image = self.now()
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.asks.layer is not None and not self.asks.layer.over:
            painter.drawPixmap(0, 0, self.asks.layer.sheets[0].grab())
        if self.asks.card is not None and self.asks.card.isVisible():
            painter.drawPixmap(self.asks.card.pos(), self.asks.card.grab())
        if self.window is not None:
            painter.drawImage(0, 0, self.window)
        x, y = self.pointer
        ring = (time.time() - self.pressed) / 0.45
        if ring < 1:
            painter.setPen(QPen(QColor(122, 162, 255, round(255 * (1 - ring))), 2))
            painter.setBrush(QColor(122, 162, 255, round(56 * (1 - ring))))
            painter.drawEllipse(QPointF(x, y), 16 + 13 * ring, 16 + 13 * ring)
        if self.cross:
            for colour, width in ((QColor(0, 0, 0, 190), 4), (QColor("#fff"), 1.6)):
                painter.setPen(QPen(colour, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
                painter.drawLine(QPointF(x - 12, y), QPointF(x + 12, y))
                painter.drawLine(QPointF(x, y - 12), QPointF(x, y + 12))
        else:
            painter.setPen(QPen(QColor("#111"), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.setBrush(QColor("#fff"))
            painter.drawPolygon(QPolygonF([QPointF(x + left, y + top) for left, top in self.ARROW]))
        painter.end()
        return image

    def framed(self, page: bytes, at):
        """The app's page in a window of its own over the screen."""
        from PySide6.QtCore import QPointF, QRectF, Qt
        from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath
        image = QImage.fromData(page)
        whole = QImage(self.screen.size(), QImage.Format.Format_ARGB32_Premultiplied)
        whole.fill(Qt.GlobalColor.transparent)
        area = QRectF(at[0], at[1] - 32, image.width(), image.height() + 32)
        painter = QPainter(whole)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        for spread in range(30, 0, -3):
            painter.setBrush(QColor(0, 0, 0, 7))
            painter.drawRoundedRect(area.adjusted(-spread, 12 - spread, spread, 12 + spread), 10 + spread, 10 + spread)
        shape = QPainterPath()
        shape.addRoundedRect(area, 10, 10)
        painter.setClipPath(shape)
        painter.fillRect(area, QColor("#18181b"))
        painter.drawImage(QPointF(*at), image)
        painter.setPen(QColor("#b4b4bd"))
        painter.setFont(QFont(self.font, 10, QFont.Weight.DemiBold))
        painter.drawText(QRectF(area.x() + 14, area.y(), 300, 32), Qt.AlignmentFlag.AlignVCenter, "Workroom Agent")
        painter.drawText(QRectF(area.right() - 130, area.y(), 116, 32), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, "–    □    ×")
        painter.end()
        return whole

    # The hand -----------------------------------------------------------------------------------------------------
    def move(self, x, y, seconds=0.5):
        """The pointer goes there, and the layer hears of it as it would of a mouse."""
        (left, top), started = self.pointer, time.time()
        share = 0.0
        while share < 1:
            share = min(1.0, (time.time() - started) / seconds)
            eased = style.ease(share)
            place = (left + (x - left) * eased, top + (y - top) * eased)
            self.do(lambda place=place: self.at(place))
            time.sleep(0.02)

    def at(self, place):
        self.pointer = place
        self.mouse("MouseMove")

    def mouse(self, kind):
        from PySide6.QtCore import QEvent, QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        from PySide6.QtWidgets import QApplication
        layer = self.asks.layer
        if layer is not None and not layer.over:
            button, place = Qt.MouseButton.NoButton if kind == "MouseMove" else Qt.MouseButton.LeftButton, QPointF(*self.pointer)
            QApplication.sendEvent(layer.sheets[0], QMouseEvent(getattr(QEvent.Type, kind), place, place, button, button,
                                                                Qt.KeyboardModifier.NoModifier))

    def press(self):
        """A click on the layer."""
        self.pressed = time.time()
        self.do(lambda: (self.mouse("MouseButtonPress"), self.mouse("MouseButtonRelease")))

    def button(self, words):
        """A button of the card: the pointer goes to it, and it is pressed."""
        from PySide6.QtCore import QPoint
        from PySide6.QtWidgets import QPushButton
        found = []

        def where():
            card = self.asks.card
            found.append(next(one for one in card.findChildren(QPushButton) if one.isVisible() and one.text() == words))
            corner = card.pos() + found[0].mapTo(card, QPoint(0, 0))
            return corner.x() + found[0].width() / 2, corner.y() + found[0].height() / 2
        self.move(*self.do(where))
        time.sleep(0.2)
        self.pressed = time.time()
        time.sleep(0.12)
        self.do(found[0].click)

    def write(self, text, pace=0.045):
        """Typed into the card's field, letter by letter."""
        from PySide6.QtTest import QTest
        for letter in text:
            self.do(lambda letter=letter: QTest.keyClicks(self.asks.card.focusWidget(), letter))
            time.sleep(pace)


class Tray:
    """What the app has of its tray here: the one way from the card to the window."""
    def __init__(self, bridge):
        self.bridge = bridge

    def page(self, command):
        self.bridge.page_command(command)

    def message(self, *_args):
        pass

    def show_window(self):
        pass


class Screen(Scene):
    """A key in any program, a click on what is not clear, a question and its answer right there, then the same as a chat.
    The layer, the card and the chat are the app's own. Never the real screen nor the real key: the screen is a picture
    made for the clip, and the key is not asked of the system, only what it calls is called."""
    clip = {"width": 1200, "fps": 10, "bare": True}
    settings = {"screen_key": "", "planning_enabled": False}
    title = ""
    question = "Is my work lost?"
    final = {"wait": 1.0, "text": "No, not while the program stays open. **Drive E: is full**, that is what `0x80070070` means.\n\n"
                                  "- Press **Cancel** and save it to another drive.\n- Or free some space on E: and press **Retry**."}
    more = "What takes the most space on E:?"
    WINDOW = (150, 46)  # where the app's page lies on the screen, and how large it is
    PAGE = {"width": 1150, "height": 706}

    def ready(self, bridge):
        from PySide6.QtCore import QRect
        from PySide6.QtGui import QFont, QGuiApplication
        from PySide6.QtWidgets import QApplication
        from sim_gui import screen_card, screen_layer
        from sim_gui.services import model_sight, screen_key, screen_pick
        if QGuiApplication.platformName() != "offscreen":
            raise RuntimeError("Qt would show its windows on the real screen: record with QT_QPA_PLATFORM=offscreen")

        class Screens:
            """What the card asks Qt of the screens, answered for the made-up one."""
            platformName, clipboard = QGuiApplication.platformName, QGuiApplication.clipboard

            @staticmethod
            def availableGeometry():
                return QRect(0, 0, WIDE, HIGH - 46)

            @classmethod
            def screenAt(cls, _point):
                return cls
            primaryScreen = screenAt
        nobody = lambda *_args, **_more: None  # noqa: E731
        self.kept = [(module, name, getattr(module, name)) for module, name in (
            (screen_pick, "shots"), (screen_pick, "windows"), (screen_pick, "way"), (screen_pick, "in_game"), (screen_key, "windows"),
            (screen_key, "x11"), (screen_card, "QGuiApplication"), (screen_layer, "forward"), (model_sight, "sees"))]
        screen_pick.shots, screen_pick.windows, screen_pick.way, screen_pick.in_game = self.shots, nobody, lambda *_args: "layer", nobody
        screen_key.windows = screen_key.x11 = nobody
        screen_card.QGuiApplication, model_sight.sees = Screens, lambda *_args, **_more: True
        screen_layer.forward = lambda window: window.activateWindow()
        family = {"nt": "Segoe UI"}.get(os.name, "DejaVu Sans")  # as the system's own windows have it
        QApplication.setFont(QFont(family))
        bridge.screen.tray, bridge.screen.taken = Tray(bridge), ""
        self.desk = Desk(bridge, bridge.settings.directory.parent / "frames", family)

    def close(self):
        self.desk.timer.stop()
        for module, name, value in self.kept:
            setattr(module, name, value)

    def shots(self):
        """In place of a picture of the real screen."""
        from PySide6.QtCore import QRect
        from sim_gui.services.screen_pick import Found, Shot
        return [Shot.of(QRect(0, 0, WIDE, HIGH), self.desk.now(), [Found(area, title, []) for title, area in self.windows])]

    def draw(self, stage):
        """The made-up screen, and where its windows are, the front one first."""
        from PySide6.QtGui import QImage
        aside = stage.page.context.browser.new_page(viewport={"width": WIDE, "height": HIGH})
        aside.set_content(desktop())
        self.windows = [(title, tuple(round(aside.locator(name).bounding_box()[side]) for side in ("x", "y", "width", "height")))
                        for name, title in (("#error", "Tables"), ("#tables", "Coffee sales · Tables"))]
        picture = aside.screenshot()
        aside.close()
        self.desk.folder.mkdir(parents=True, exist_ok=True)
        self.desk.do(lambda: setattr(self.desk, "screen", QImage.fromData(picture).convertToFormat(QImage.Format.Format_RGB32)))

    def app(self, stage):
        """The app's window as it is now, on the made-up screen."""
        page = stage.page.screenshot(type="jpeg", quality=95)
        self.desk.do(lambda: setattr(self.desk, "window", self.desk.framed(page, self.WINDOW)))

    def run(self, stage):
        page, desk, asks = stage.page, self.desk, self.desk.asks
        page.set_viewport_size(self.PAGE)
        page.add_style_tag(content="#demo-cursor { display: none !important; }")  # the desk draws the pointer
        self.draw(stage)
        [error, tables] = [area for _title, area in self.windows]
        desk.do(lambda: setattr(desk, "shots", stage.frames.shots))
        stage.caption("An error, and no idea what it means")
        stage.pause(2200)
        stage.caption("Press Ctrl+Alt+S, in any program")
        stage.pause(1500)
        # What the key calls. From here the app's own words stand at the bottom, so the clip has none there.
        desk.do(asks.begin)
        self.until(lambda: asks.layer is not None)
        stage.caption(None)
        desk.cross = True
        desk.move(tables[0] + 190, tables[1] + 540, 0.8)
        stage.pause(1100)
        stage.focus((error[0], error[1] - 50, 960, 420), zoom=1.45)  # the error and the card to come; the layer's words are below
        desk.move(error[0] + 210, error[1] + 120, 0.9)
        stage.caption("Click a window, or drag over a piece")
        stage.pause(1500)
        desk.cross = False
        desk.press()
        self.until(lambda: asks.card is not None)
        stage.caption("Ask in your own words")
        stage.pause(700)
        desk.write(self.question)
        stage.pause(350)
        desk.button("Ask")
        started = time.time()
        self.until(lambda: asks.card.answer.isVisible())
        stage.shorten(started, 1.6)
        stage.caption("The answer is written right there")
        started = time.time()
        self.until(lambda: not asks.timer.isActive())
        stage.shorten(started, 2.5)
        stage.pause(3200)
        desk.button("Continue in the chat")
        started = time.time()
        stage.wait("#messages >> text=Drive E: is full")
        page.wait_for_timeout(600)
        page.locator("#messages .message.user").first.evaluate("(message) => message.scrollIntoView({ block: 'start' })")
        page.wait_for_timeout(200)
        self.app(stage)
        stage.shorten(started, 0.4)
        stage.focus(None)
        stage.caption("Need more? It goes on as a chat")
        stage.pause(1700)
        left, top, width, height = stage.around("#messages, #composer")
        stage.focus((left + self.WINDOW[0], top + self.WINDOW[1], width, height), zoom=1.5)
        desk.move(self.WINDOW[0] + 560, self.WINDOW[1] + 590, 0.8)
        desk.pressed = time.time()
        page.locator("#prompt").focus()  # the click itself is drawn by the desk
        for letter in self.more:
            page.keyboard.type(letter)
            self.app(stage)
        stage.pause(1500)
        desk.do(lambda: setattr(desk, "shots", None))

    def until(self, check, seconds=60):
        """Until this is so of Qt's windows."""
        ended = time.time() + seconds
        while not self.desk.do(lambda: bool(check())):
            if time.time() > ended:
                raise RuntimeError("The card did not come to it")
            time.sleep(0.03)


HANDS = {"actions": Actions, "envline": EnvLine, "screen": Screen}
