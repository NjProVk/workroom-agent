"""The demo's scenes of what is done by hand once, or beside the agent: something shown to the app on a site and done
again by it. record.py runs them with the others."""
from __future__ import annotations

import json
import re
import time
from datetime import date
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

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
button, .get { padding: 1vw 2.4vw; border: 0; border-radius: .7vw; background: #c4602f; color: #fff; font: 600 2.1vw "Segoe UI", sans-serif; text-decoration: none; }
form button { width: 100%; margin-top: 2.4vw; }
.news { display: block; margin-bottom: 2.4vw; padding: 1.3vw 2vw; border-radius: 1vw; background: #f3dfc4; color: #8a3b1c; font-weight: 600; text-decoration: none; }
.period { display: flex; align-items: center; gap: 2vw; margin-bottom: 2.2vw; }
.period label { margin: 0; }
.period select { width: 32vw; appearance: none; background: #fff url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 10 6'%3E%3Cpath d='M1 1l4 4 4-4' fill='none' stroke='%237b6a5c' stroke-width='1.4'/%3E%3C/svg%3E") no-repeat right 1.4vw center / 1.7vw; }
.invoice { display: flex; align-items: center; justify-content: space-between; padding: 1.8vw 2.4vw; border-radius: 1vw; background: #fff; box-shadow: 0 .2vw 1vw #0001; }
.invoice small { display: block; color: #7b6a5c; font-size: 1.7vw; }
.soon { color: #7b6a5c; }
"""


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
            return self.page("Maple Paper", '<form method="post" action="/login"><h1>Sign in</h1><label for="mail">E-mail</label><input id="mail" name="mail">'
                             '<label for="word">Password</label><input id="word" name="password" type="password"><button>Sign in</button></form>')
        if url.path == "/news":
            return self.page("Gift wrap", "<h1>Gift wrap from recycled paper</h1><p>Twelve patterns, printed with water-based ink. In the shop from January.</p>", "Corner Café")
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
            f'<div class="invoice"><span><b>Invoice {chosen}</b><small>{name} · 184.20 EUR</small></span><a class="get" href="/file/{chosen}">Download</a></div>'
        return ('<a class="news" href="/news">New: gift wrap from recycled paper</a><h1>Invoices</h1>'
                f'<div class="period"><label for="month">Month</label><select id="month" onchange="location=\'/invoices?month=\'+this.value">{options}</select></div>{row}')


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
    known = {"text": "It makes the request that charges an order: `charge(order, amount)`, sent to `pay.example` with the payment key."}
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


HANDS = {"actions": Actions, "envline": EnvLine}
