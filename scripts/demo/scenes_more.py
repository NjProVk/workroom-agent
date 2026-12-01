"""More of the demo's scenes: the first-run setup, a scheme of agents run from its canvas, and a
webhook task whose push is approved from a phone (ntfy). record.py runs them with the others."""
from __future__ import annotations

import json
import re
import subprocess
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from scenes import (CLI_NEW, CLI_OLD, TABLE_NEW, TABLE_OLD, TESTS_NEW, TESTS_OLD, VIEW_PARK, Scene, calls_made, csv2md,
                    last_user, other_projects, step)

MODEL = "coder-30b-q4_k_m"


# ---------------------------------------------------------------- the first run

class Setup(Scene):
    """A fresh install: the language and the look, the model server it finds on this computer, the
    folder, and the first task, all in half a minute."""
    theme = "dark"
    prompt = "What does this project do?"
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
        stage.click('[data-action="setup-next"]')
        stage.wait(".setup-server.chosen")
        stage.caption("It finds the model server on this computer")
        stage.focus(".setup-columns", zoom=1.45)
        stage.pause(1900)
        stage.caption("…or a cloud: paste a key, it checks it")
        stage.click('[data-action="setup-cloud"][data-id="openrouter"]')
        stage.pause(1500)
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
        stage.wait("#messages >> text=prints a CSV file")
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
        stage.click('[data-action="schemes-open"]')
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
        stage.wait(page.locator("#scheme-runs small", has_text="Coder → Planner"), timeout=120_000)
        stage.caption("A block can ask the one before it; you, if that one cannot say")
        stage.focus(blocks.nth(0), zoom=1.5)
        stage.pause(1800)
        stage.focus(None)
        stage.wait(".scheme-block.main.unsure")
        stage.caption("The main block sends it back until it is right")
        stage.pause(600)
        stage.wait(".scheme-run.done")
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
SCRAPER_NEW = 'published = datetime.fromisoformat(raw[:10])  # the site sends 2026-11-28 now'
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
    style.textContent = `#demo-phone{position:fixed;right:26px;bottom:22px;width:292px;height:560px;z-index:9999;border-radius:40px;
      background:#0b0b0f;border:9px solid #26262c;box-shadow:0 30px 80px #000a;font:14px/1.35 "Segoe UI",system-ui,sans-serif;color:#eee;overflow:hidden}
      #demo-phone .bar{display:flex;justify-content:space-between;padding:12px 22px 8px;font-weight:600;color:#bbb;font-size:12px}
      #demo-phone .list{display:flex;flex-direction:column;gap:10px;padding:8px 12px}
      #demo-phone .note{background:#1c1c22;border-radius:16px;padding:11px 13px}
      #demo-phone .note.new{animation:demo-in .35s ease}
      #demo-phone .note b{display:block;font-size:13px;margin-bottom:3px}
      #demo-phone .note p{margin:0;color:#c9c9d1;font-size:12.5px;white-space:pre-wrap;max-height:110px;overflow:hidden}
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
        stage.pause(2200)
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
            deadline = time.time() + 90
            while time.time() < deadline and self.ntfy.asked <= answered:
                stage.pause(300)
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


MORE = {"setup": Setup, "schemes": Schemes, "automation": Automation}
