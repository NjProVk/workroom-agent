"""More of the demo's scenes: the first-run setup, a scheme of agents run from its canvas, a
webhook task whose push is approved from a phone (ntfy), a webhook that runs a scheme, a
scheme whose blocks each get only some tools (the researcher has the internet, the coder does not),
and deep research with its brief. record.py runs them with the others."""
from __future__ import annotations

import html
import json
import os
import re
import subprocess
import socket
import sys
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from scenes import (CLI_NEW, CLI_OLD, TABLE_NEW, TABLE_OLD, TESTS_NEW, TESTS_OLD, VIEW_PARK, Scene, calls_made, csv2md,
                    last_user, other_projects, step)

MODEL = "coder-30b-q4_k_m"


# ---------------------------------------------------------------- the first run

class Setup(Scene):
    """A fresh install: the language, the look and the size, the model server it finds on this
    computer, the folder, and the first task, all in half a minute."""
    theme = "dark"
    prompt = "What does this project do?"
    title = "About csv2md"
    plan_text = {"text": "<plan>\n1. Look at the files, then answer in a few lines.\n</plan>"}
    steps = [step("listing", "list_directory", {"path": "."}, thinking="A quick look at the files first.")]
    final = {"thinking": "A CLI for CSV to Markdown; a table of the files says it best.",
             "text": "**csv2md** prints a CSV file as a Markdown table.\n\n| file | what it does |\n|---|---|\n"
                     "| `csv2md/table.py` | reads the rows, pads the columns |\n| `csv2md/cli.py` | the command line |\n"
                     "| `tests/test_table.py` | its tests |"}

    def extra_settings(self):
        return {"ollama_host": "", "model": "", "setup_done": False}

    def prepare(self, settings, url, base):
        # The demo's model server stands in for llama.cpp; nothing else answers on this computer.
        from sim_gui.services import providers
        providers.PRESETS = [{**row, "url": url} if row["id"] == "llamacpp" else row
                             for row in providers.PRESETS if row["id"] == "llamacpp" or not row.get("local")]
        # The computer a model is picked for is made up too, and nothing of this one's is found on it.
        from sim_gui.services import model_catalog
        from sim_gui.services.own_model import hardware
        gigabyte = 2 ** 30
        hardware.detect = lambda: {
            "os": "windows", "arch": "x64", "processor": "x64", "unified": False, "memory": {"total": 32 * gigabyte, "free": 21 * gigabyte},
            "cards": [{"vendor": "nvidia", "name": "GeForce RTX 4070", "driver": "580.88", "memory": 12 * gigabyte,
                       "used": gigabyte, "compute": 8.9}]}
        hardware.places = lambda: [{"folder": "D:\\Workroom Agent", "free": 412 * gigabyte}]
        hardware.free_space = lambda folder: 412 * gigabyte
        model_catalog.find_programs = lambda engine, given="": {"found": []}
        model_catalog.gguf_files = lambda roots, limit=0: []

    def run(self, stage):
        page = stage.page
        stage.wait(".setup-modal")
        stage.record()
        stage.caption("First run: three short steps")
        stage.pause(1100)
        for code in ("es", "zh", "de", "en"):
            stage.click(f'[data-action="setup-language"][data-code="{code}"]', steps=10, before=80)
            stage.pause(520)
        stage.caption("Fifteen languages, light or dark")
        stage.click('[data-action="setup-theme"][data-theme="light"]', steps=12)
        stage.pause(700)
        stage.click('[data-action="setup-theme"][data-theme="dark"]', steps=10)
        stage.pause(500)
        # The size, tried on: the whole window grows at once, then back to as it was.
        stage.caption("As large as is comfortable to read")
        larger = '[data-action="setup-size"][data-key="ui_scale"][data-step="10"]'
        smaller = '[data-action="setup-size"][data-key="ui_scale"][data-step="-10"]'
        for _ in range(3):
            stage.click(larger, steps=10, before=60)
            stage.pause(450)
        stage.pause(1100)
        for _ in range(3):
            stage.click(smaller, steps=8, before=60)
            stage.pause(300)
        # The pressed button is held under the pointer; once that leaves it, the window stands as it will.
        page.mouse.move(*VIEW_PARK, steps=10)
        stage.pause(500)
        stage.click('[data-action="setup-next"]')
        stage.wait(".own-card >> text=To download")
        stage.wait(".setup-server.chosen")
        stage.caption("A model of your own, picked for this computer: one button")
        stage.focus(".own-card", zoom=1.5)
        stage.pause(2800)
        stage.caption("…or the model server you already run: it is found")
        shown = "(selector) => document.querySelector(selector).scrollIntoView({ block: 'end', behavior: 'smooth' })"
        page.evaluate(shown, ".setup-columns")
        stage.pause(500)
        stage.focus(".setup-columns", zoom=1.45)
        stage.pause(1700)
        stage.caption("…or a cloud: paste a key, it checks it")
        stage.click('[data-action="setup-cloud"][data-id="openrouter"]')
        page.evaluate(shown, ".setup-cloud-form")
        stage.pause(2200)
        stage.click('[data-action="setup-server"][data-id="llamacpp"]')
        stage.pause(700)
        stage.focus(None)
        stage.click('[data-action="setup-next"]')
        stage.caption("Where the agent works: your project")
        stage.pause(1500)
        stage.click('[data-action="setup-next"]')
        stage.caption("Ready in half a minute")
        stage.pause(1500)
        stage.click('[data-action="setup-finish"]')
        page.locator(".setup-modal").wait_for(state="detached")
        stage.caption("And the first task")
        stage.click("#prompt")
        stage.type(self.prompt, delay=30)
        page.keyboard.press("Enter")
        stage.wait("#messages >> text=prints a CSV file", within=4)
        page.mouse.move(*VIEW_PARK, steps=10)
        stage.pause(2600)
        stage.stop()


# ---------------------------------------------------------------- a scheme of agents

def block_of(messages):
    """The scheme block a request comes from: its system prompt names it."""
    for row in messages:
        found = re.search(r'you are its block "([^"]+)"', str(row.get("content") or ""))
        if found:
            return found.group(1)
    return ""


def handoff(**data):
    return "\n<handoff>" + json.dumps(data) + "</handoff>"


class Schemes(Scene):
    """A team drawn on a canvas: a link's condition in the user's own words, the reviewer on a model
    and temperature of its own, and a run in which the main block sends the work back once."""
    settings = {"planning_enabled": False, "plan_read": False, "permission_mode": "acceptEdits"}
    task = "Add an --align option so number columns can be right-aligned"
    words = "The plan names the files to change, and each step is small"

    question = "Should --align also take c for centred columns, or only l and r?"
    reply = "Only l and r: centred columns are not part of this task."

    def prepare(self, settings, url, base):
        # Settings -> Other models: another provider for the reviewer (the demo's server stands in for it).
        settings.save({"external_agents": [{"id": "review-model", "name": "OpenRouter · Qwen3 Coder", "host": url,
                                            "model": "qwen/qwen3-coder", "api_provider": "auto"}]})

    def make_projects(self, base: Path):
        return [("csv2md", csv2md(base / "csv2md"))] + other_projects(base)

    def answer(self, messages, request):
        if "you handed your work to asks you]" in last_user(messages):
            return {"thinking": "My plan names l and r only.", "text": self.reply, "wait": 3.0}
        if not request.get("tools"):
            return {"text": "csv2md: --align", "wait": 0.05}
        block, seen = block_of(messages), calls_made(messages)
        rounds = sum("<feedback" in str(row.get("content") or "") for row in messages if row.get("role") == "user")
        if block == "Planner":
            if "plan-read" not in seen:
                return step("plan-read", "read_file", {"path": "csv2md/table.py"}, thinking="What render() does now.")
            return {"thinking": "Two files and a test; each step is small.",
                    "text": "1. `render(rows, align)`: `rjust` where align has `r`, a `:` at the end of its rule.\n"
                            "2. `--align` in `cli.py`.\n3. A test." +
                            handoff(confident=True, route="Coder", output="Plan: render(rows, align) in table.py; "
                                    "--align in cli.py; a test in tests/test_table.py.")}
        if block == "Coder":
            # Reads only: the scheme's flow is what this clip shows, not approvals in the blocks' chats.
            moves = [step("ask-planner", "ask_previous_block", {"question": self.question},
                          thinking="The plan does not say whether centred columns are wanted; the planner knows."),
                     step("read-table", "read_file", {"path": "csv2md/table.py"}, thinking="Where render() pads the cells."),
                     step("read-cli", "read_file", {"path": "csv2md/cli.py"})]
            if rounds:
                moves = [step("read-tests", "read_file", {"path": "tests/test_table.py"}, thinking="The test the reviewer asked for.")]
            for move in moves:
                if move["tool"]["id"] not in seen:
                    return move
            return {"text": ("Added the test for `--align`." if rounds else "`--align` is in `render()` and the CLI.") +
                    handoff(confident=True, output="table.py and cli.py changed" + ("; tests/test_table.py has the new test" if rounds else ""))}
        if block == "Reviewer":
            reviewed = sum("<handoff>" in str(row.get("content") or "") for row in messages if row.get("role") == "assistant")
            if not reviewed:
                return {"thinking": "The code is right, but nothing tests the new rule.",
                        "text": "The change is right, but there is no test for it." +
                        handoff(done=False, back_to="Coder", context="keep", feedback="Add a test for --align: a right-aligned "
                                "column and the colon in its rule.")}
            return {"thinking": "Now it is tested.", "text": "Reviewed: the code and its test are in order." +
                    handoff(done=True, output="--align works and is tested.")}
        return super().answer(messages, request)

    def run(self, stage):
        page = stage.page
        stage.record()
        stage.caption("Schemes: a team of agents you draw")
        stage.pause(500)
        stage.link("schemes-open")
        canvas = page.locator("#scheme-canvas")
        blocks = canvas.locator(".scheme-block:not(.scheme-finish)")
        stage.wait(blocks.nth(2))
        stage.pause(1500)
        # The planner's line to the coder: when, in the user's own words.
        stage.caption("Say in your own words when the work moves on")
        # A point on the line itself (a straight line has no height, so it is not "visible" to a locator).
        spot = page.evaluate("""() => { const line = document.querySelector('#scheme-canvas .scheme-link[data-link] path.hit');
          const at = line.getPointAtLength(line.getTotalLength() * 0.4), m = line.getScreenCTM();
          return [at.x * m.a + at.y * m.c + m.e, at.x * m.b + at.y * m.d + m.f]; }""")
        page.mouse.move(*spot, steps=22)
        stage.pause(180)
        page.mouse.click(*spot)
        stage.focus("#scheme-inspector", zoom=1.7)
        words = page.locator('[data-scheme-field="link.words"]')
        stage.click(words)
        page.keyboard.press("Control+A")
        stage.type(self.words, delay=26)
        stage.pause(1100)
        stage.focus(None)
        # The reviewer: a model of another provider and a temperature of its own.
        stage.caption("Each block: its own provider, model, temperature, tools")
        stage.click(blocks.nth(2).locator(".scheme-block-head"))
        stage.click(".scheme-advanced summary")
        stage.focus("#scheme-inspector", zoom=1.7)
        stage.point('[data-scheme-field="adv.profile"]')
        page.locator('[data-scheme-field="adv.profile"]').select_option("review-model")
        stage.pause(800)
        stage.click('[data-scheme-field="adv.sampling.temperature"]')
        stage.type("0.2", delay=120)
        stage.pause(1000)
        stage.focus(None)
        # The run: nothing chosen, so each block's colour shows how its turn went.
        corner = canvas.bounding_box()
        page.mouse.move(corner["x"] + 60, corner["y"] + 50, steps=12)
        page.mouse.click(corner["x"] + 60, corner["y"] + 50)
        stage.caption("Run it: each block hands its work on")
        stage.click("#scheme-task")
        stage.type(self.task, delay=24)
        stage.click('[data-action="scheme-run"]')
        # The coder asks the planner: the run strip says who asks whom.
        stage.wait(page.locator("#scheme-runs small", has_text="Coder → Planner"), timeout=120_000, within=5)
        stage.caption("A block can ask the one before it; you, if that one cannot say")
        stage.focus(stage.around("#scheme-canvas .scheme-block, #scheme-runs .scheme-live"), zoom=1.5)
        stage.pause(1800)
        stage.focus(None)
        stage.wait(".scheme-block.main.unsure", within=3)
        stage.caption("The main block sends it back until it is right")
        stage.pause(600)
        stage.wait(".scheme-run.done", within=4)
        stage.caption("Done: the Finish card turns green")
        stage.focus(".scheme-finish", zoom=1.5)
        page.mouse.move(*VIEW_PARK, steps=10)
        stage.pause(2600)
        stage.focus(None)
        stage.pause(900)
        stage.stop()


# ---------------------------------------------------------------- a webhook, answered from a phone

SCRAPER_OLD = 'published = datetime.strptime(raw, "%d.%m.%Y")'
SCRAPER = f'''"""Fetch the price list and keep it as CSV."""
from datetime import datetime


def parse_date(raw):
    {SCRAPER_OLD}
    return published.date().isoformat()
'''
SCRAPER_NEW = 'published = datetime.fromisoformat(raw[:10])'
LOG = """2026-11-28 03:00:02 nightly scrape started
Traceback (most recent call last):
  File "scraper.py", line 6, in parse_date
    published = datetime.strptime(raw, "%d.%m.%Y")
ValueError: time data '2026-11-28T03:00:00Z' does not match format '%d.%m.%Y'
"""


def git(folder, *args):
    subprocess.run(["git", *args], cwd=folder, check=True, capture_output=True)


class Ntfy(BaseHTTPRequestHandler):
    """A stand-in ntfy server: what the app publishes, and the answers a phone's buttons publish."""
    def log_message(self, *_args):
        pass

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        self.server.posts.append(data)
        self.server.asked += bool(data.get("actions"))  # cards with buttons, answered or not
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"id": "x"}')

    def do_GET(self):
        lines, self.server.replies = self.server.replies, []
        self.send_response(200)
        self.end_headers()
        self.wfile.write("\n".join(json.dumps({"id": str(time.time()), "event": "message", "message": line})
                                   for line in lines).encode())


PHONE = r"""(posts) => {
  let phone = document.getElementById('demo-phone');
  if (!phone) {
    phone = document.createElement('div');
    phone.id = 'demo-phone';
    phone.innerHTML = '<div class="bar"><span>9:41</span><span>ntfy</span><span>●●●</span></div><div class="list"></div>';
    const style = document.createElement('style');
    style.textContent = `#demo-phone{position:fixed;right:26px;top:92px;width:292px;height:560px;z-index:9999;border-radius:40px;
      background:#0b0b0f;border:9px solid #26262c;box-shadow:0 30px 80px #000a;font:14px/1.35 "Segoe UI",system-ui,sans-serif;color:#eee;overflow:hidden}
      #demo-phone .bar{display:flex;justify-content:space-between;padding:12px 22px 8px;font-weight:600;color:#bbb;font-size:12px}
      #demo-phone .list{display:flex;flex-direction:column;gap:10px;padding:8px 12px}
      #demo-phone .note{background:#1c1c22;border-radius:16px;padding:11px 13px}
      #demo-phone .note.new{animation:demo-in .35s ease}
      #demo-phone .note b{display:block;font-size:13px;margin-bottom:3px}
      #demo-phone .note p{margin:0;color:#c9c9d1;font-size:12.5px;white-space:pre-wrap;max-height:380px;overflow:hidden}
      #demo-phone .acts{display:flex;gap:8px;margin-top:9px}
      #demo-phone .acts button{flex:1;border:0;border-radius:10px;padding:8px;font:inherit;font-weight:600;background:#2c2c35;color:#fff}
      #demo-phone .acts button:first-child{background:#c46c4b}
      @keyframes demo-in{from{transform:translateY(-12px);opacity:0}to{transform:none;opacity:1}}`;
    document.head.append(style);
    document.body.append(phone);
  }
  // Only notifications that came since the last drawing slide in; the others stay put.
  const list = phone.querySelector('.list');
  const seen = Number(phone.dataset.seen || 0);
  phone.dataset.seen = posts.length;
  list.innerHTML = posts.map((post, number) => [post, number]).slice(-4).reverse().map(([post, number]) =>
    `<div class="note${number >= seen ? " new" : ""}"><b>${post.title}</b><p>${String(post.message).replace(/\*\*/g, "")}</p>${(post.actions || []).length ? `<div class="acts">${post.actions.map((act) =>
      `<button data-reply="${act.body}">${act.label}</button>`).join('')}</div>` : ''}</div>`).join('');
}"""


class Automation(Scene):
    """A webhook starts the agent: it reads the failing log that came with it, fixes the scraper,
    and asks before pushing; the question reaches a phone through ntfy and is answered there."""
    settings = {"planning_enabled": False, "plan_read": False}
    message = "The nightly scrape failed. Fix it and push the fix."

    def make_projects(self, base: Path):
        project = base / "price-scraper"
        project.mkdir(parents=True, exist_ok=True)
        (project / "scraper.py").write_text(SCRAPER, encoding="utf-8")
        remote = base / "remote.git"
        subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
        git(project, "init", "-q", "-b", "main")
        git(project, "-c", "user.name=Demo", "-c", "user.email=demo@example.com", "add", ".")
        git(project, "-c", "user.name=Demo", "-c", "user.email=demo@example.com", "commit", "-q", "-m", "Scraper")
        git(project, "remote", "add", "origin", str(remote))
        git(project, "push", "-q", "origin", "main")
        self.project = project
        return [("price-scraper", project)] + other_projects(base)

    def prepare(self, settings, url, base):
        self.ntfy = ThreadingHTTPServer(("127.0.0.1", 0), Ntfy)
        self.ntfy.posts, self.ntfy.replies, self.ntfy.asked = [], [], 0
        threading.Thread(target=self.ntfy.serve_forever, daemon=True).start()

    def ready(self, bridge):
        bridge.channels.save({"kind": "ntfy", "name": "Phone", "events": ["approval", "question", "webhook"],
                              "config": {"server": f"http://127.0.0.1:{self.ntfy.server_port}", "topic": "workroom-demo",
                                         "answers": True, "priority": "normal"}})
        with socket_free() as port:
            pass
        bridge.webhooks.configure({"enabled": True, "host": "127.0.0.1", "port": port})
        made = bridge.webhooks.save({"name": "Nightly scraper", "project": str(self.project), "permission_mode": "default",
                                     "git": "none", "notify": True,
                                     "instructions": "A failed nightly run: find the cause in the log, fix it, commit, push."})
        self.hook, self.token, self.port = made["id"], made["token"], port

    def answer(self, messages, request):
        if not request.get("tools"):
            return {"text": "Nightly scraper fix", "wait": 0.05}
        seen = calls_made(messages)
        log = re.search(r"([^\s`'\"]*incoming[^\s`'\"]*scrape\.log)", json.dumps(messages))
        moves = [step("read-log", "read_file", {"path": log.group(1).replace("\\\\", "/") if log else ".workroom/incoming/scrape.log"},
                      thinking="The log came with the webhook; what failed?"),
                 step("fix", "edit_file", {"path": "scraper.py", "old_string": SCRAPER_OLD, "new_string": SCRAPER_NEW},
                      thinking="The site sends ISO dates now; parse them."),
                 step("push", "run_command", {"cmd_command": 'git commit -am "Parse the ISO dates the site sends now" && git push origin main'},
                      thinking="Commit and push; this asks first.")]
        for move in moves:
            if move["tool"]["id"] not in seen:
                return move
        return {"text": "Fixed: the site sends ISO dates now (`2026-11-28T03:00:00Z`), and `parse_date()` reads them. "
                        "Committed and **pushed to main**."}

    def phone(self, stage):
        stage.page.evaluate(PHONE, self.ntfy.posts)

    def run(self, stage):
        page = stage.page
        stage.record()
        stage.caption("A webhook starts the agent: CI, cron, any script")
        stage.click('[data-action="settings"]')
        stage.click('[data-action="settings-tab"][data-tab="webhooks"]')
        stage.pause(700)
        stage.focus("#settings-main", zoom=1.35)
        stage.pause(1000)
        page.locator("#settings-main .channel-row", has_text="Nightly scraper").evaluate(
            "(row) => row.scrollIntoView({ block: 'center', behavior: 'smooth' })")
        stage.pause(1900)
        stage.focus(None)
        page.keyboard.press("Escape")
        page.locator(".modal").wait_for(state="detached")
        self.phone(stage)
        stage.pause(600)
        # The call from outside: the message and the failing log.
        body = json.dumps({"message": self.message, "files": [{"name": "scrape.log", "content": LOG}]}).encode()
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}/hooks/{self.hook}", data=body, method="POST",
                                         headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"})
        urllib.request.urlopen(request, timeout=10).read()
        row = stage.wait(page.locator(".session-row", has_text="Nightly"))
        stage.pause(500)
        stage.click(row)
        stage.caption("It reads the log that came with it, and fixes the code")
        # The edit, then the push: each asks first, and the card reaches the phone.
        for answered, caption in enumerate(("It asks before changing your code — on your phone",
                                            "…and before it pushes")):
            asked = time.time()
            while time.time() < asked + 90 and self.ntfy.asked <= answered:
                stage.pause(300)
            stage.shorten(asked, 3.5)
            self.phone(stage)
            stage.caption(caption)
            stage.focus("#demo-phone", zoom=1.8)
            stage.pause(1700)
            button = page.locator("#demo-phone .note").first.locator("button").first
            reply = button.get_attribute("data-reply")
            stage.click(button)
            self.ntfy.replies.append(reply)
            # As ntfy does ("clear"): an answered notification loses its buttons.
            for post in self.ntfy.posts:
                if any(act.get("body") == reply for act in post.get("actions") or []):
                    post["actions"] = []
            self.phone(stage)
            stage.pause(700)
            stage.focus(None)
            stage.pause(500)
        stage.wait("#messages >> text=pushed to main", timeout=60_000)
        deadline = time.time() + 30
        # The note that the agent finished, with its answer.
        while time.time() < deadline and not any("pushed to main" in str(post.get("message", "")) for post in self.ntfy.posts):
            stage.pause(300)
        self.phone(stage)
        stage.caption("Done: pushed, and your phone knows")
        page.mouse.move(*VIEW_PARK, steps=8)
        stage.pause(3000)
        stage.stop()


class socket_free:
    """A free local port, for the webhook server."""
    def __enter__(self):
        import socket
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        return self.sock.getsockname()[1]

    def __exit__(self, *args):
        self.sock.close()


# ---------------------------------------------------------------- a webhook that runs a scheme

PARSER_OLD = 'published = datetime.strptime(raw, "%d.%m.%Y")'
PARSER = f'''"""Read the shop's price feed and print it as rows."""
import json
import sys
from datetime import datetime


def parse_date(raw):
    {PARSER_OLD}
    return published.date().isoformat()


def main():
    with open("feed.json", encoding="utf-8") as feed:
        rows = [(row["name"], parse_date(row["date"]), row["price"]) for row in json.load(feed)]
    if "--check" in sys.argv:
        print(f"{{len(rows)}} rows parsed")
        return
    for name, date, price in rows:
        print(f"{{date}}  {{name:<14}} {{price:>8.2f}}")


if __name__ == "__main__":
    main()
'''
PARSER_NEW = 'published = datetime.fromisoformat(raw[:10])  # the feed sends 2026-12-04T03:00:00Z now'
FEED = [{"name": name, "date": "2026-12-04T03:00:00Z", "price": price} for name, price in (
    ("Flat white", 3.6), ("Croissant", 2.1), ("Espresso", 2.4), ("Cheesecake", 4.9), ("Bagel", 2.8), ("Green tea", 2.2),
    ("Muffin", 2.5), ("Latte", 3.9), ("Brownie", 3.1), ("Cappuccino", 3.7), ("Lemonade", 3.3), ("Toast", 2.6))]
DEPLOY = '''"""Put the parser back on the server."""
import shutil
from pathlib import Path

shutil.copy2("parser.py", Path(__file__).resolve().parent.parent / "server" / "parser.py")
print("parser.py is on the server again")
'''

SERVER = r"""(lines) => {
  let box = document.getElementById('demo-server');
  if (lines === null) { box?.remove(); return; }
  if (!box) {
    box = document.createElement('div');
    box.id = 'demo-server';
    const style = document.createElement('style');
    style.textContent = `#demo-server{position:fixed;left:290px;bottom:128px;width:640px;z-index:9999;pointer-events:none;border-radius:14px;background:#0c0c0f;
      border:1px solid #2d2d35;box-shadow:0 24px 60px #000c;font:15px/1.6 "Cascadia Code",Consolas,monospace;color:#d4d4d8;overflow:hidden}
      #demo-server .head{padding:10px 14px;background:#18181d;color:#b4b4bf;font:600 14px "Segoe UI",system-ui,sans-serif}
      #demo-server pre{margin:0;padding:12px 14px;white-space:pre-wrap}
      #demo-server .bad{color:#f87171}#demo-server .ok{color:#34d399}#demo-server .dim{color:#8b8b96}
      #demo-server.new{animation:demo-up .35s ease}@keyframes demo-up{from{transform:translateY(12px);opacity:0}to{transform:none;opacity:1}}`;
    document.head.append(style);
    document.body.append(box);
    box.classList.add('new');
  }
  box.innerHTML = '<div class="head">your server · price-parser</div><pre>' +
    lines.map(([kind, text]) => `<span class="${kind}">${text}</span>`).join('\n') + '</pre>';
}"""


class OnCall(Scene):
    """A webhook runs a scheme: the parser on a server crashes and posts its log; the scheme's fixer
    mends it, its main block reviews the fix, the parser runs as the check, and the scheme pushes,
    puts the parser back on the server and tells the phone. The server's terminal and the phone are
    drawn over the clip; what they show happened (the parser's own output, what ntfy received)."""
    settings = {"planning_enabled": False, "plan_read": False}
    clip = {"width": 1200, "fps": 8}
    message = "parser.py crashed on the server"

    def make_projects(self, base: Path):
        project = base / "price-parser"
        project.mkdir(parents=True, exist_ok=True)
        (project / "parser.py").write_text(PARSER, encoding="utf-8")
        (project / "feed.json").write_text(json.dumps(FEED, indent=1), encoding="utf-8")
        (project / "deploy.py").write_text(DEPLOY, encoding="utf-8")
        remote = base / "remote.git"
        subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
        git(project, "init", "-q", "-b", "main")
        git(project, "-c", "user.name=Demo", "-c", "user.email=demo@example.com", "add", ".")
        git(project, "-c", "user.name=Demo", "-c", "user.email=demo@example.com", "commit", "-q", "-m", "Parser")
        git(project, "remote", "add", "origin", str(remote))
        git(project, "push", "-q", "origin", "main")
        # The server: the same parser and the feed whose dates it cannot read any more.
        self.server = base / "server"
        self.server.mkdir()
        for name in ("parser.py", "feed.json"):
            (self.server / name).write_bytes((project / name).read_bytes())
        self.project = project
        return [("price-parser", project)] + other_projects(base)

    def prepare(self, settings, url, base):
        self.ntfy = ThreadingHTTPServer(("127.0.0.1", 0), Ntfy)
        self.ntfy.posts, self.ntfy.replies, self.ntfy.asked = [], [], 0
        threading.Thread(target=self.ntfy.serve_forever, daemon=True).start()

    def ready(self, bridge):
        bridge.channels.save({"kind": "ntfy", "name": "Phone", "events": ["webhook", "workflow"],
                              "config": {"server": f"http://127.0.0.1:{self.ntfy.server_port}", "topic": "workroom-demo",
                                         "answers": False, "priority": "normal"}})
        scheme = bridge.schemes.save({
            "name": "Fix the parser", "project": str(self.project), "unattended": True, "permission_mode": "acceptEdits",
            "done_when": "The parser reads the feed again and the fix is the cause, not a workaround.",
            "blocks": [{"id": "fixer", "name": "Fixer", "start": True, "tools": "all", "x": 40, "y": 80,
                        "prompt": "Find the cause in the log that came with the call and fix the parser."},
                       {"id": "reviewer", "name": "Reviewer", "main": True, "tools": "read", "x": 330, "y": 80,
                        "prompt": "Check the fix: is it the cause, and is it small?"}],
            "links": [{"from": "fixer", "to": "reviewer", "kind": "always"}],
            "checks": {"commands": ["python parser.py --check"], "on_fail": "fixer"},
            "after": {"notify": True, "git": "push", "commands": ["python deploy.py"]}})
        with socket_free() as port:
            pass
        bridge.webhooks.configure({"enabled": True, "host": "127.0.0.1", "port": port})
        made = bridge.webhooks.save({"name": "Parser on the server", "scheme": scheme["id"], "notify": True,
                                     "instructions": "The parser on the server crashed; its log is attached."})
        self.hook, self.token, self.port = made["id"], made["token"], port
        # The crash as the server's own parser prints it.
        crash = subprocess.run([sys.executable, "parser.py"], cwd=self.server, capture_output=True, text=True)
        self.log = crash.stderr
        self.error = crash.stderr.strip().splitlines()[-1]

    def answer(self, messages, request):
        if not request.get("tools"):
            return {"text": "Parser fix", "wait": 0.05}
        block, seen = block_of(messages), calls_made(messages)
        if block == "Fixer":
            log = re.search(r"([^\s`'\"]*incoming[^\s`'\"]*parser\.log)", json.dumps(messages))
            moves = [step("read-log", "read_file", {"path": log.group(1).replace("\\\\", "/") if log else ".workroom/incoming/parser.log"},
                          thinking="What failed on the server?"),
                     step("read-parser", "read_file", {"path": "parser.py"}, thinking="parse_date() expects 04.12.2026."),
                     step("fix", "edit_file", {"path": "parser.py", "old_string": PARSER_OLD, "new_string": PARSER_NEW},
                          thinking="The feed sends ISO dates now; read them.")]
            for move in moves:
                if move["tool"]["id"] not in seen:
                    return move
            return {"text": "The feed sends ISO dates now; `parse_date()` reads them." +
                    handoff(confident=True, output="parse_date() reads the ISO dates the feed sends now.")}
        if block == "Reviewer":
            if "review" not in seen:
                return {**step("review", "read_file", {"path": "parser.py"}, thinking="Is the fix the cause, and small?"), "wait": 5.0}
            return {"thinking": "One line, and it is the cause.", "text": "The fix is the cause and it is one line." +
                    handoff(done=True, output="Fixed: the feed's dates are ISO now and the parser reads them.")}
        return super().answer(messages, request)

    def draw(self, stage, lines):
        stage.page.evaluate(SERVER, None if lines is None else [[kind, html.escape(text)] for kind, text in lines])

    def open_schemes(self, stage):
        page = stage.page
        stage.link("schemes-open")
        canvas = page.locator("#scheme-canvas")
        stage.wait(canvas.locator(".scheme-finish"))
        return canvas

    def chain(self, stage, canvas):
        """The camera on the three cards, near enough to read them."""
        stage.focus(canvas.locator('.scheme-block[data-block="reviewer"]'), zoom=1.55)

    def run(self, stage):
        # The camera goes from one thing to the next without pulling back in between: each move
        # repaints the whole picture, so fewer moves keep the GIF small.
        page = stage.page
        stage.record()
        # What is set up beforehand: the scheme, block by block, and the webhook that runs it.
        canvas = self.open_schemes(stage)
        stage.caption("A scheme for the night: two agents, then the Finish card")
        self.chain(stage, canvas)
        stage.pause(2600)
        stage.click(canvas.locator('.scheme-block[data-block="fixer"] .scheme-block-head'))
        prompt = page.locator('[data-scheme-field="block.prompt"]')
        stage.caption("Fixer: finds the cause in the log and fixes the code")
        stage.focus(prompt, zoom=1.9)
        stage.pause(2300)
        stage.click(canvas.locator('.scheme-block[data-block="reviewer"] .scheme-block-head'))
        stage.caption("Reviewer, the main block: checks the fix, read-only tools")
        stage.pause(2300)
        stage.click(canvas.locator(".scheme-finish .scheme-block-head"))
        checks = page.locator('[data-scheme-field="checks.commands"]')
        checks.scroll_into_view_if_needed()
        stage.caption("Done only when the parser runs: else back to the fixer")
        stage.focus(checks, zoom=1.9)
        stage.pause(2500)
        after = page.locator('[data-scheme-field="after.commands"]')
        after.scroll_into_view_if_needed()
        stage.caption("Then: push, put it back on the server, tell your phone")
        stage.focus(after, zoom=1.7)
        stage.pause(2500)
        stage.focus(None)
        stage.pause(500)
        page.keyboard.press("Escape")
        page.locator(".modal").wait_for(state="detached")
        stage.click('[data-action="settings"]')
        stage.click('[data-action="settings-tab"][data-tab="webhooks"]')
        row = page.locator("#settings-main .channel-row", has_text="Parser on the server")
        row.scroll_into_view_if_needed()
        stage.caption("The parser's webhook runs this scheme")
        stage.focus(row, zoom=1.9)
        stage.pause(2400)
        stage.focus(None)
        stage.pause(500)
        page.keyboard.press("Escape")
        page.locator(".modal").wait_for(state="detached")
        # Night: the parser crashes and its error handler posts the log.
        stage.focus(None)
        PhoneOnly.draw(stage, self.ntfy.posts)
        self.draw(stage, [("dim", "$ python parser.py"), ("bad", self.error)])
        stage.caption("3 a.m.: the parser on your server crashes")
        stage.pause(2200)
        body = json.dumps({"message": self.message, "files": [{"name": "parser.log", "content": self.log}]}).encode()
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}/hooks/{self.hook}", data=body, method="POST",
                                         headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"})
        urllib.request.urlopen(request, timeout=10).read()
        self.draw(stage, [("dim", "$ python parser.py"), ("bad", self.error),
                          ("dim", "→ POST /hooks/… parser.log   (the webhook “Parser on the server”)")])
        stage.caption("…and its error handler posts the log to the webhook")
        stage.pause(2000)
        # The run, watched on the canvas.
        canvas = self.open_schemes(stage)
        self.draw(stage, None)  # the server's terminal comes back with the fixed parser's output
        stage.wait(canvas.locator(".scheme-block.running"), timeout=120_000, within=2)
        PhoneOnly.draw(stage, self.ntfy.posts)
        stage.caption("The scheme starts: the fixer reads the log")
        self.chain(stage, canvas)
        stage.pause(1800)
        stage.wait(canvas.locator('.scheme-block[data-block="fixer"].sure'), timeout=120_000, within=3)
        # What the fixer changed: its chat, and the file's diff.
        page.evaluate("() => document.getElementById('demo-phone')?.remove()")
        stage.click(canvas.locator('.scheme-block[data-block="fixer"] .scheme-open'))
        handed = page.locator("#messages blockquote", has_text="ISO dates").last
        stage.wait(handed)
        stage.caption("The fixer's chat: the log read, the code fixed, the work handed on")
        stage.focus(handed, zoom=1.6)
        stage.pause(2600)
        stage.click('[data-action="view-session-changes"]')
        stage.click(page.locator('[data-action="open-session-diff"]', has_text="parser.py"))
        line = page.locator("text=fromisoformat").first
        stage.wait(line, timeout=30_000)
        stage.caption("The cause: the feed sends ISO dates now. One line fixed")
        stage.focus(line, zoom=1.7)
        stage.pause(3000)
        # Back to the canvas: the reviewer, then the check and what comes after.
        canvas = self.open_schemes(stage)
        PhoneOnly.draw(stage, self.ntfy.posts)
        stage.caption("The reviewer checks the fix")
        self.chain(stage, canvas)
        stage.pause(2000)
        stage.wait(canvas.locator(".scheme-block.main.sure"), timeout=120_000, within=2.5)
        stage.caption("The parser runs as the check; then push and deploy")
        checked = time.time()
        while time.time() < checked + 90 and not any("Fix the parser" in str(post.get("title", "")) for post in self.ntfy.posts):
            stage.pause(300)
        stage.shorten(checked, 3)
        rows = subprocess.run([sys.executable, "parser.py"], cwd=self.server, capture_output=True, text=True).stdout.splitlines()
        self.draw(stage, [("dim", "deploy.py: parser.py is on the server again"), ("dim", "$ python parser.py"),
                          *[("ok", row) for row in rows[:3]], ("dim", f"… {len(rows)} rows")])
        stage.caption("Back on the server: the parser reads the feed again")
        stage.focus("#demo-server", zoom=1.45)
        stage.pause(2600)
        PhoneOnly.draw(stage, self.ntfy.posts)
        stage.caption("Your phone: what broke, the check, the push, the deploy")
        stage.focus("#demo-phone", zoom=1.7)
        page.mouse.move(*VIEW_PARK, steps=8)
        stage.pause(3800)
        stage.stop()


# ---------------------------------------------------------------- what each block may use

FORECAST_OLD = '''API = "https://api.weather.example/v1/forecast"


def forecast(city):
    query = urllib.parse.urlencode({"city": city, "units": "metric"})
    with urllib.request.urlopen(f"{API}?{query}") as answer:
        data = json.load(answer)
    return f"{city}: {data['temp']}°C, {data['summary']}"'''
FORECAST_NEW = FORECAST_OLD.replace("/v1/", "/v2/").replace('"metric"', '"si"').replace("data['temp']", "data['temperature_c']")
FORECAST = f'''"""Today's forecast for a city, from the weather service."""
import json
import sys
import urllib.parse
import urllib.request

{FORECAST_OLD}


if __name__ == "__main__":
    print(forecast(sys.argv[1] if len(sys.argv) > 1 else "Lisbon"))
'''
DOCS = """<!doctype html><html><head><title>Weather service · Forecast API v2</title></head><body><main>
<h1>Forecast API v2</h1>
<p>v1 stops answering on 2026-12-11. Move to v2 before then.</p>
<h2>Request</h2><pre>GET https://api.weather.example/v2/forecast?city=Lisbon&amp;units=si</pre>
<p><code>units</code>: <code>si</code> (was <code>metric</code> in v1) or <code>us</code>.</p>
<h2 id="response">Response</h2><pre>{"temperature_c": 17.5, "summary": "Light rain"}</pre>
<p><code>temperature_c</code> replaces v1's <code>temp</code>. <code>summary</code> is unchanged.</p>
<h2>Privacy</h2><p>Only the city is sent. Requests are not logged or stored.</p>
</main></body></html>"""


class Docs(BaseHTTPRequestHandler):
    """The weather service's documentation, served on this computer for the clip."""
    def log_message(self, *_args):
        pass

    def do_GET(self):
        body = DOCS.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Access(Scene):
    """Each block gets only what it needs: the researcher has the internet (the network MCP, only its
    http_request), the coder has no MCP and a few tools of its own, and asks the researcher what it
    cannot look up. The network server is the real one that comes with the app; the docs it reads
    are a page served on this computer."""
    clip = {"width": 1200, "fps": 8}
    task = "Move forecast.py to the weather service's API v2: v1 stops on Friday."
    question = "Does v2 still return `summary`, or was it renamed like `temp`?"

    def extra_settings(self):
        return {"planning_enabled": False, "plan_read": False, "use_mcp": True, "mcp_enabled": ["network"],
                # The researcher reads web pages without a question each time; nothing else is allowed.
                "mcp_approvals": [{"server": "network", "tool": "http_request"}]}

    def make_projects(self, base: Path):
        project = base / "weather-cli"
        project.mkdir(parents=True, exist_ok=True)
        (project / "forecast.py").write_text(FORECAST, encoding="utf-8")
        self.project = project
        return [("weather-cli", project)] + other_projects(base)

    def prepare(self, settings, url, base):
        self.docs = ThreadingHTTPServer(("127.0.0.1", 0), Docs)
        threading.Thread(target=self.docs.serve_forever, daemon=True).start()
        self.docs_url = f"http://127.0.0.1:{self.docs.server_port}/docs/forecast/v2"
        # The network tools keep to the internet unless an address of this computer is let in: the
        # clip's docs service is one, for this recording (the engines inherit it, and pass it on).
        self.allowed = os.environ.get("AGENT_WEB_ALLOW_HOSTS")
        os.environ["AGENT_WEB_ALLOW_HOSTS"] = f"127.0.0.1:{self.docs.server_port}"

    def close(self):
        if self.allowed is None:
            os.environ.pop("AGENT_WEB_ALLOW_HOSTS", None)
        else:
            os.environ["AGENT_WEB_ALLOW_HOSTS"] = self.allowed
        self.docs.shutdown()

    def ready(self, bridge):
        # The block editor lists an MCP server's tools as the app has seen them: ask the network
        # server that comes with the app for its own list, as a first chat would.
        import asyncio
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        from sim_gui.services.mcp import bundled_servers

        config = bundled_servers()["network"]

        async def tools():
            params = StdioServerParameters(command=config["command"], args=config["args"], env=config["env"])
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    return [{"name": tool.name, "description": tool.description or ""} for tool in (await session.list_tools()).tools]

        bridge.tool_cache.setdefault("mcp", {})["network"] = {"status": "ready", "error": "", "tools": asyncio.run(tools())}
        names = [row["name"] for row in bridge.tool_cache["mcp"]["network"]["tools"]]
        bridge.schemes.save({
            "name": "API upgrade", "project": str(self.project), "permission_mode": "acceptEdits",
            "done_when": "forecast.py uses API v2 as its docs say, and nothing else leaves the project.",
            "blocks": [{"id": "researcher", "name": "Researcher", "start": True, "tools": "read", "x": 40, "y": 80, "mcp": True,
                        "prompt": "You have the internet. Read the service's current docs, check what data leaves the "
                                  "project and whether that is safe, and answer the coder's questions.",
                        "advanced": {"mcp_servers": ["network"],
                                     "mcp_tools_off": [f"network/{name}" for name in names if name != "http_request"]}},
                       {"id": "coder", "name": "Coder", "tools": "chosen", "x": 330, "y": 80, "mcp": False,
                        "tool_list": ["read_file", "edit_file", "grep_search", "ask_previous_block"],
                        "prompt": "Change the code. You have no internet: ask the researcher for docs and data."},
                       {"id": "reviewer", "name": "Reviewer", "main": True, "tools": "read", "x": 620, "y": 80,
                        "prompt": "Check the change against what the researcher found."}],
            "links": [{"from": "researcher", "to": "coder", "kind": "always"}, {"from": "coder", "to": "reviewer", "kind": "always"}],
            "after": {"notify": False, "git": "none", "commands": []}})

    def answer(self, messages, request):
        if not request.get("tools"):
            return {"text": "forecast.py: API v2", "wait": 0.05}
        block, seen = block_of(messages), calls_made(messages)
        if block == "Researcher":
            if "you handed your work to asks you]" in last_user(messages):
                if "docs-again" not in seen:
                    return {**step("docs-again", "http_request", {"method": "GET", "url": self.docs_url + "#response"},
                                   thinking="The response fields, in the docs themselves."), "wait": 2.5}
                return {"thinking": "The docs say summary is unchanged.",
                        "text": "`summary` stays as it was: only `temp` became `temperature_c` (docs, Response).", "wait": 3.0}
            if "docs" not in seen:
                return step("docs", "http_request", {"method": "GET", "url": self.docs_url},
                            thinking="The service's current docs first.")
            return {"thinking": "v2: new path, units=si, temperature_c. Only the city leaves the project.",
                    "text": "API v2: `/v2/forecast`, `units=si`, and `temp` is `temperature_c`. Only the city is sent, "
                            "and the service keeps no logs: safe." +
                    handoff(confident=True, output="API v2: GET /v2/forecast?city=…&units=si; temp is temperature_c now. "
                                                   "Only the city leaves the project; the service logs nothing.")}
        if block == "Coder":
            moves = [step("read", "read_file", {"path": "forecast.py"}, thinking="Where the v1 call is."),
                     step("ask", "ask_previous_block", {"question": self.question},
                          thinking="The handoff names temp only, and I have no internet to check the rest."),
                     step("edit", "edit_file", {"path": "forecast.py", "old_string": FORECAST_OLD, "new_string": FORECAST_NEW},
                          thinking="The path, units=si and temperature_c; summary stays.")]
            for move in moves:
                if move["tool"]["id"] not in seen:
                    return move
            return {"text": "forecast.py calls API v2 now." +
                    handoff(confident=True, output="forecast.py: /v2/forecast, units=si, temperature_c; summary unchanged.")}
        if block == "Reviewer":
            if "review" not in seen:
                return {**step("review", "read_file", {"path": "forecast.py"}, thinking="Against the researcher's findings."), "wait": 1.5}
            return {"thinking": "It matches the docs the researcher read.", "text": "It matches the v2 docs." +
                    handoff(done=True, output="forecast.py is on API v2, as its docs say.")}
        return super().answer(messages, request)

    def run(self, stage):
        page = stage.page
        # Before the clip: the app learns its built-in tools once (Settings -> Built-in tools), as the
        # block editor asks, so a block can choose among them.
        page.locator('[data-action="settings"]').click()
        page.locator('[data-action="settings-tab"][data-tab="builtins"]').click()
        page.locator("#settings-main .catalog-list", has_text="read_file").wait_for(timeout=120_000)
        page.keyboard.press("Escape")
        page.locator(".modal").wait_for(state="detached")
        stage.record()
        stage.link("schemes-open")
        canvas = page.locator("#scheme-canvas")
        stage.wait(canvas.locator(".scheme-finish"))
        scheme = canvas.locator(".scheme-block, .scheme-finish")  # the camera shows all of it, never half a card
        # While it runs, the run's own card at the bottom (where it is now) is in sight with the blocks.
        running = page.locator("#scheme-canvas .scheme-block, #scheme-canvas .scheme-finish, #scheme-runs .scheme-live, #scheme-runs .scheme-run")
        stage.pause(300)
        stage.caption("Three agents, each with only what it needs")
        stage.focus(stage.around(scheme), zoom=1.5)
        stage.pause(2600)
        # The researcher: the internet, and of the network server's tools only http_request.
        stage.click(canvas.locator('.scheme-block[data-block="researcher"] .scheme-block-head'))
        mcp = page.locator("#scheme-inspector .scheme-mcp").first
        mcp.scroll_into_view_if_needed()
        stage.caption("Researcher: the internet — the network MCP, only its http_request")
        stage.focus(mcp, zoom=1.9)
        stage.pause(3000)
        # The coder: no MCP, a few tools of its own.
        stage.click(canvas.locator('.scheme-block[data-block="coder"] .scheme-block-head'))
        chosen = page.locator("#scheme-inspector .scheme-tool-list").first
        chosen.scroll_into_view_if_needed()
        stage.caption("Coder: no internet, no MCP — files and a question to the researcher")
        stage.focus(chosen, zoom=1.7)
        stage.pause(3000)
        # The task is typed and the run started with the whole window in sight, then the camera
        # moves in on the scheme while it runs.
        stage.focus(None)
        corner = canvas.bounding_box()
        page.mouse.move(corner["x"] + 60, corner["y"] + 50, steps=12)
        page.mouse.click(corner["x"] + 60, corner["y"] + 50)
        stage.caption("Run it")
        stage.click("#scheme-task")
        stage.type(self.task, delay=22)
        stage.click('[data-action="scheme-run"]')
        stage.wait("#scheme-runs .scheme-live")
        stage.pause(300)
        stage.focus(stage.around(running), zoom=1.5)
        stage.wait(canvas.locator('.scheme-block[data-block="researcher"].sure'), timeout=120_000, within=4)
        stage.caption("The researcher reads the current docs online and hands on")
        stage.pause(1400)
        stage.wait(page.locator("#scheme-runs small", has_text="Coder → Researcher"), timeout=120_000, within=2)
        stage.caption("The coder has no internet: it asks the researcher")
        stage.pause(2600)
        stage.wait(".scheme-run.done", timeout=120_000, within=3)
        stage.caption("The researcher looks it up and answers; the coder finishes")
        stage.pause(2200)
        # The researcher's chat: the pages it read, and its answer to the coder.
        stage.click(canvas.locator('.scheme-block[data-block="researcher"] .scheme-open'))
        answered = page.locator("#messages p", has_text="stays as it was").last
        stage.wait(answered)
        stage.caption("The researcher's answer to the coder, from the docs it read")
        stage.focus(answered, zoom=1.9)
        stage.pause(3000)
        stage.link("schemes-open")
        stage.wait(canvas.locator(".scheme-finish"))
        stage.pause(300)
        stage.caption("Done: the coder never had the internet")
        stage.focus(stage.around(running), zoom=1.5)
        page.mouse.move(*VIEW_PARK, steps=8)
        stage.pause(2800)
        stage.stop()


class PhoneOnly:
    """The phone of the ntfy scenes, drawn with what ntfy received so far."""
    @staticmethod
    def draw(stage, posts):
        stage.page.evaluate(PHONE, posts)


# ---------------------------------------------------------------- research: the brief, then the web

PAGE_EXCEL, PAGE_PYTHON, PAGE_RFC = ("http://example.org/csv/excel-utf8-bom", "http://example.com/python/utf-8-sig",
                                     "http://example.net/formats/rfc4180-notes")
WEB_PAGES = {
    PAGE_EXCEL: ("Excel and the UTF-8 byte order mark", [
        "When you save a sheet as “CSV UTF-8 (Comma delimited)”, Excel writes three bytes, EF BB BF, at the very "
        "start of the file. They are the UTF-8 byte order mark. Excel uses the mark to tell a UTF-8 file from one in "
        "the system's own code page.",
        "A program that reads the file as plain UTF-8 gets the mark as an invisible character, U+FEFF, glued to the "
        "first field of the first row. The first column's name stops matching: it is no longer “fruit”, it is the "
        "mark followed by “fruit”."]),
    PAGE_PYTHON: ("Python codecs: utf-8 and utf-8-sig", [
        "Python has two codecs for UTF-8. “utf-8” decodes the bytes as they are, so a byte order mark at the start "
        "of a file comes through as the character U+FEFF.",
        "“utf-8-sig” skips the mark when the file starts with one, and reads a file without it exactly as “utf-8” "
        "does. The csv module works on the text it is given and does not look at encodings, so the mark is dealt "
        "with where the file is opened: open(path, newline=\"\", encoding=\"utf-8-sig\")."]),
    PAGE_RFC: ("Notes on RFC 4180", [
        "RFC 4180 describes the fields, quotes and line breaks of a CSV file. It says nothing about a byte order "
        "mark, so readers differ: some strip it, some keep it as part of the first field."]),
}
WEB_SNIPPETS = {PAGE_EXCEL: "Excel writes three bytes, EF BB BF, at the very start of a “CSV UTF-8” file…",
                PAGE_PYTHON: "“utf-8-sig” skips the mark when the file starts with one…",
                PAGE_RFC: "RFC 4180 says nothing about a byte order mark, so readers differ…"}


class Web(BaseHTTPRequestHandler):
    """The web of the research clip, on this computer: a search service that answers as a SearXNG
    does, and the three pages it finds. The pages have example addresses; the engine asks for them
    through this server as its proxy, so nothing leaves the computer."""
    def log_message(self, *_args):
        pass

    def do_GET(self):
        if self.path.startswith("/search"):
            query = urllib.parse.unquote_plus(urllib.parse.urlsplit(self.path).query).lower()
            found = [PAGE_PYTHON, PAGE_EXCEL] if "python" in query else [PAGE_RFC, PAGE_PYTHON] if "rfc" in query else [PAGE_EXCEL, PAGE_RFC]
            kind, body = "application/json", json.dumps({"results": [
                {"title": WEB_PAGES[url][0], "url": url, "content": WEB_SNIPPETS[url]} for url in found]})
        elif self.path in WEB_PAGES:
            title, paragraphs = WEB_PAGES[self.path]
            kind = "text/html; charset=utf-8"
            body = (f"<!doctype html><html><head><title>{html.escape(title)}</title></head><body><article><h1>{html.escape(title)}</h1>"
                    + "".join(f"<p>{html.escape(text)}</p>" for text in paragraphs) + "</article></body></html>")
        else:
            self.send_error(404)
            return
        data = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class Research(Scene):
    """Deep research: the agent shows a brief before it searches (how it understood the question, what
    it will find out, where it searches) and waits; then several queries at once on the user's own
    search service, pages read as text, findings noted with quotes the app checks, and an answer that
    cites what was read. The search service and the pages are served on this computer (Web)."""
    prompt = "Files saved from Excel show a stray character before the first header in csv2md. Find out why and how to fix it."
    side = "csv2md: a stray character from Excel"
    title = "A stray character from Excel"
    steps = [
        step("brief", "research_brief", {
            "question": "Why csv2md prints a stray character before the first header of a CSV file saved from Excel, and the right fix.",
            "subquestions": ["What Excel writes at the start of a “CSV UTF-8” file",
                             "How Python reads that mark, and what the csv module does with it",
                             "A fix that keeps files without the mark working"],
            "queries": ["excel csv utf-8 first column stray character", "python csv utf-8-sig", "rfc 4180 byte order mark"],
            "assumptions": "I take it the files are UTF-8, not UTF-16."},
            thinking="A question for the web. First the brief: what I understood and what I will find out."),
        {**step("search", "web_search", {"queries": ["excel csv utf-8 first column stray character", "python csv utf-8-sig",
                                                     "rfc 4180 byte order mark"]},
                thinking="Agreed. Three queries at once."), "wait": 1.0},
        {**step("read", "read_pages", {"urls": [PAGE_EXCEL, PAGE_PYTHON], "focus": "byte order mark first field"},
                thinking="Two pages say what Excel writes and how Python reads it. I'll read both."), "wait": 1.5},
        {**step("note-1", "research_note", {
            "fact": "Excel's “CSV UTF-8” format starts the file with the three bytes EF BB BF, the UTF-8 byte order mark.",
            "url": PAGE_EXCEL, "quote": "Excel writes three bytes, EF BB BF, at the very start of the file"},
            thinking="The cause, with the page's own words."), "wait": 1.5},
        {**step("note-2", "research_note", {
            "fact": "The utf-8-sig codec drops the mark when a file starts with one and reads other files as utf-8 does.",
            "url": PAGE_PYTHON, "quote": "“utf-8-sig” skips the mark when the file starts with one"}), "wait": 1.0},
    ]
    final = {"wait": 1.4, "thinking": "Both notes have their quotes checked. The cause and a one-line fix.",
             "text": "**Why.** Excel's “CSV UTF-8” format starts the file with a byte order mark, the bytes `EF BB BF` [1]. "
                     "csv2md opens the file as `utf-8`, which keeps the mark as an invisible character in front of the "
                     "first header [2].\n\n"
                     "**Fix.** Open the file with `encoding=\"utf-8-sig\"` in `read_rows()`: it drops the mark when there "
                     "is one and reads files without it as before [2].\n\n"
                     "**Sources**\n"
                     f"1. Excel and the UTF-8 byte order mark — {PAGE_EXCEL}\n"
                     f"2. Python codecs: utf-8 and utf-8-sig — {PAGE_PYTHON}"}

    def __init__(self):
        self.web = ThreadingHTTPServer(("127.0.0.1", 0), Web)
        threading.Thread(target=self.web.serve_forever, daemon=True).start()
        self.environment = {}

    def extra_settings(self):
        address = f"http://127.0.0.1:{self.web.server_port}"
        return {"planning_enabled": False, "plan_read": False, "deep_research": True,
                # The user's own service answers every query; no built-in one is asked.
                "research_services": [{"id": "s-searxng", "name": "My SearXNG", "about": "my own search", "role": "general",
                                       "kind": "auto", "enabled": True, "rate": 600,
                                       "url": address + "/search?q={query}&format=json"}],
                "research_profiles": [{"id": "general", "services": []}]}

    def prepare(self, settings, url, base):
        # The engine starts with this environment: pages are asked for through the clip's own server.
        import os
        for name, value in (("HTTP_PROXY", f"http://127.0.0.1:{self.web.server_port}"), ("NO_PROXY", "127.0.0.1,localhost")):
            self.environment[name] = os.environ.get(name)
            os.environ[name] = value

    def close(self):
        import os
        for name, value in self.environment.items():
            os.environ.pop(name, None) if value is None else os.environ.__setitem__(name, value)
        self.web.shutdown()

    def run(self, stage):
        page = stage.page
        stage.record()
        stage.caption("Research: a question that needs sources")
        stage.pause(600)
        stage.click("#prompt")
        stage.type(self.prompt, delay=20)
        stage.pause(300)
        page.keyboard.press("Enter")
        start = stage.wait('#question [data-action="research-brief-answer"]', within=4)
        stage.pause(350)
        stage.caption("First a brief: what it understood and what it will find out")
        stage.focus("#question", zoom=1.3)
        stage.pause(4200)
        stage.caption("Pick a depth, write what to change, or start")
        stage.click('#question [data-action="research-brief-depth"][data-depth="quick"]')
        stage.pause(1100)
        stage.click(start)
        stage.focus(None)
        stage.caption("Several queries at once, on your own search service")
        calls = page.locator(".tool-sequence > summary").last
        stage.wait(calls)
        stage.pause(300)
        stage.click(calls, before=120)
        page.mouse.move(*VIEW_PARK, steps=12)
        stage.wait('#messages >> text=read_pages')
        stage.caption("Pages are read as text, several at a time")
        stage.wait('#messages >> text=research_note')
        stage.caption("Findings are noted with quotes, and the app checks each quote")
        stage.wait('#messages >> text=Sources')
        stage.pause(500)
        stage.caption("The answer cites the pages it read")
        stage.focus(page.locator("#messages article.message.assistant").last, zoom=1.2)
        stage.pause(4200)
        stage.focus(None)
        page.mouse.move(*VIEW_PARK, steps=10)
        stage.pause(900)
        stage.stop()


# ---------------------------------------------------------------- model servers started from the app

TOOLS = "C:\\Tools"
MODELS = "C:\\models"
SERVER_MODELS = {
    "llamacpp": [
        {"value": MODELS + "\\Qwen3-Coder-30B-A3B-Instruct-GGUF\\Qwen3-Coder-30B-A3B-Instruct-Q4_K_M.gguf",
         "label": "Qwen3-Coder-30B-A3B-Instruct-Q4_K_M", "size": 18_556_682_240, "where": "Qwen3-Coder-30B-A3B-Instruct-GGUF", "vision": ""},
        {"value": MODELS + "\\Qwen3-VL-8B-Instruct-GGUF\\Qwen3-VL-8B-Instruct-Q8_0.gguf", "label": "Qwen3-VL-8B-Instruct-Q8_0",
         "size": 8_709_513_216, "where": "Qwen3-VL-8B-Instruct-GGUF",
         "vision": MODELS + "\\Qwen3-VL-8B-Instruct-GGUF\\mmproj-Qwen3-VL-8B-Instruct-F16.gguf"},
        {"value": MODELS + "\\gemma-3-12b-it-GGUF\\gemma-3-12b-it-Q4_K_M.gguf", "label": "gemma-3-12b-it-Q4_K_M",
         "size": 7_300_574_464, "where": "unsloth/gemma-3-12b-it-GGUF", "vision": ""}],
    "strata": [{"value": "qwen4-35b-a3b-ud-q6_k_xl", "label": "qwen4-35b-a3b-ud-q6_k_xl"},
               {"value": "unsloth-ud-iq3_xxs", "label": "qwen3.8-flash-next-unsloth-ud-iq3_xxs"}],
}
SERVER_PROGRAMS = {"llamacpp": TOOLS + "\\llama.cpp\\llama-server.exe", "strata": TOOLS + "\\Strata\\bin\\strata.cmd"}


class Servers(Scene):
    """A model server started from the app: the engine and a ready setting, the program found on this
    computer, a model picked from the ones already here (its vision file with it), Strata's own name for
    its model, then the server started and watched until it answers. What the computer has is a stand-in
    (no real folders on screen), and so is the server (stand_in_server.py)."""
    theme = "dark"
    clip = {"width": 1200, "fps": 9}

    def prepare(self, settings, url, base):
        from sim_gui.services import model_catalog, model_servers

        def catalog(engine, program="", folders=None, fresh=False):
            found = [SERVER_PROGRAMS[engine]] if engine in SERVER_PROGRAMS else []
            return {"engine": engine, "program": program, "resolved": program if program in found else "", "found": found,
                    "models": SERVER_MODELS.get(engine, []), "error": ""}

        def pick(program, identifier):
            time.sleep(1.6)  # Strata is asked: a moment, as it takes
            return {"ok": True, "family": "qwen4-35b-a3b", "build": "UD-Q6_K_XL", "title": "Qwen Qwen4-35B-A3B UD-Q6_K_XL",
                    "download_gb": 0, "download": "Nothing to download: the model is already on this computer.", "folder": ""}
        model_catalog.catalog = catalog
        model_catalog.strata_program = lambda given="": SERVER_PROGRAMS["strata"]
        model_catalog.strata_pick = pick
        model_servers.gpu_memory = lambda: [{"name": "RTX 4090", "used": 1840, "total": 24564}]

    def ready(self, bridge):
        # The profile's own command would start a real Strata; a small server of the scene's own stands in for it: it
        # answers after a while, so the card goes from starting to ready as it would.
        start = bridge.servers.start
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]

        def stand_in(profile):
            return start({**profile, "command": f'"{sys.executable}" "{Path(__file__).with_name("stand_in_server.py")}" {port}',
                          "url": f"http://127.0.0.1:{port}/v1", "stop_command": "", "ready_command": ""})
        bridge.servers.start = stand_in

    @staticmethod
    def look(stage, target, zoom=1.6):
        """The camera on a part of the form, scrolled into sight first (the form scrolls inside Settings).
        It frames the form's whole width at the part's height: nothing is cut at the sides, and between
        parts the camera only moves up and down."""
        part = stage.page.locator(target).first
        part.scroll_into_view_if_needed()
        stage.pause(250)
        box, form = part.bounding_box(), stage.page.locator("#server-editor").bounding_box()
        stage.focus((form["x"], box["y"], form["width"], box["height"]), zoom=zoom)

    def pick(self, stage, select, text):
        """An option of one of Settings' lists, chosen as a person does: the list opened, the line clicked."""
        stage.click(stage.page.locator(select).locator("xpath=..").locator(".inline-select-trigger"))
        stage.pause(1000)
        stage.click(stage.page.locator(".inline-select-menu button", has_text=text).first, steps=14)

    def run(self, stage):
        page = stage.page
        stage.click('[data-action="settings"]')
        stage.wait("#settings-main")
        stage.click('[data-action="settings-tab"][data-tab="servers"]')
        stage.click('[data-action="settings-maximize"]')
        stage.record()
        stage.caption("Settings → Model servers: a server started by the app")
        stage.pause(1200)
        stage.click('[data-action="server-new"]')
        stage.wait("#server-editor")
        stage.wait("[data-server-program-note]:not([hidden])")
        stage.caption("A ready setting for the engine")
        self.look(stage, ".server-presets")
        stage.pause(1300)
        stage.click('[data-preset="parallel"]', steps=14)
        stage.pause(900)
        stage.click('[data-preset="agent"]', steps=12)
        stage.pause(700)
        stage.caption("Its program, found on this computer")
        self.look(stage, "#server-field-program")
        stage.pause(1700)
        stage.focus(None)
        stage.caption("A model already here; its vision file comes with it")
        self.pick(stage, "#server-catalog", "Qwen3-VL-8B")
        page.wait_for_function("document.querySelector('[data-server-field=\"vision\"]').value.includes('mmproj')")
        self.look(stage, "#server-field-vision")
        stage.pause(1500)
        stage.focus(None)
        stage.caption("The context, and the command as it will run")
        stage.click('[data-action="server-context"][data-value="65536"]', steps=14)
        self.look(stage, "#server-preview")
        stage.pause(2200)
        stage.focus(None)
        stage.caption("Strata: its own models, by its own name")
        self.pick(stage, "#server-engine", "Strata")
        stage.wait("#server-catalog")
        stage.pause(800)
        self.pick(stage, "#server-catalog", "qwen4-35b-a3b")
        stage.wait("[data-server-strata-field] small >> text=Asking Strata")
        self.look(stage, "[data-server-strata-field]")
        stage.wait("[data-server-strata-field] small >> text=Strata: Qwen")
        stage.pause(1400)
        self.look(stage, "#server-preview")
        stage.pause(2000)
        stage.focus(None)
        stage.click("#server-name")
        stage.type("Qwen4 on Strata", delay=45)
        stage.click('[data-action="server-done"]')
        card = page.locator(".server-card").first
        stage.wait(card)
        stage.caption("Started, and watched until it answers")
        stage.click(card.locator('[data-action="server-start"]'))
        stage.wait(card.locator('[data-server-state] >> text=ready'), timeout=30_000)
        stage.focus(card, zoom=1.5)
        stage.pause(2600)
        stage.focus(None)
        page.mouse.move(*VIEW_PARK, steps=8)
        stage.pause(600)
        stage.stop()


MORE = {"setup": Setup, "schemes": Schemes, "automation": Automation, "oncall": OnCall, "access": Access,
        "research": Research, "servers": Servers}
