"""The demo's scenes of what a person keeps in the app: the servers it works with, what it watches for them, what it
remembers. record.py runs them with the others."""
from __future__ import annotations

import json
import os
import time
import urllib.request
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit

from scenes import (CLI_NEW, CLI_OLD, TABLE_NEW, TABLE_OLD, TESTS_NEW, TESTS_OLD, VIEW_PARK, Scene, calls_made, last_user, other_projects,
                    step)
from scenes_beside import serve


# ---------------------------------------------------------------- nothing leaves this computer

class Outside(BaseHTTPRequestHandler):
    """The way out of these clips: a proxy on this computer that lets nobody through and notes who was asked for."""
    def log_message(self, *_args):
        pass

    def refuse(self):
        self.server.asked.append(f"{self.command} {self.path}")
        self.send_error(403)

    do_GET = do_POST = do_HEAD = do_CONNECT = refuse


class Indoors(Scene):
    """A scene whose addresses look like real ones while a stand-in answers for each. What the app or an engine would ask
    of the internet beside them goes to Outside, and the log says what it was."""
    def __init__(self):
        self.outside, self.environment = serve(Outside, asked=[]), {}
        way = f"http://127.0.0.1:{self.outside.server_port}"
        for name, value in (("HTTP_PROXY", way), ("HTTPS_PROXY", way), ("NO_PROXY", "127.0.0.1,localhost")):
            self.environment[name] = os.environ.get(name)
            os.environ[name] = value

    @staticmethod
    def way_out():
        """The app's opener keeps the proxies it was made with: made anew, it goes by those of now."""
        from sim_gui.services import providers
        providers.KEYED = urllib.request.build_opener(providers._NoRedirect)

    def prepare(self, settings, url, base):
        self.way_out()

    def close(self):
        for name, value in self.environment.items():
            os.environ.pop(name, None) if value is None else os.environ.__setitem__(name, value)
        self.way_out()
        self.outside.shutdown()
        print("asked of the internet, and refused:", ", ".join(sorted(set(self.outside.asked))) or "nothing")


# ---------------------------------------------------------------- saved connections

CLOUDS = {"openrouter.ai": ("OpenRouter", "https://openrouter.ai/api/v1", "openrouter",
                            ["qwen/qwen3-coder", "deepseek/deepseek-v3.2", "google/gemma-3-27b-it", "z-ai/glm-4.6"]),
          "api.anthropic.com": ("Claude", "https://api.anthropic.com/v1", "anthropic",
                                ["claude-sonnet-5-6", "claude-haiku-5-5", "claude-opus-5-6"])}


class Connections(Indoors):
    """Three saved connections: the model of this computer and two clouds. One press switches between them in Settings; a
    chat takes a model of another one for itself alone, from the menu under its message field. The clouds' addresses are
    their own, and the clip's model server answers for both: the lists of models are given here, and the engine of a chat
    with a cloud's model is started with the server's address in its place."""
    settings = {"planning_enabled": False, "plan_read": False, "permission_mode": "bypassPermissions", "change_card": False}
    paced = True
    task = "Add an --align option to csv2md so number columns can be right-aligned."
    other = "What does this project do?"
    review = "Read this change with fresh eyes: what did we miss?"
    edits = [step("edit-table", "edit_file", {"path": "csv2md/table.py", "old_string": TABLE_OLD, "new_string": TABLE_NEW}),
             step("edit-cli", "edit_file", {"path": "csv2md/cli.py", "old_string": CLI_OLD, "new_string": CLI_NEW}),
             step("edit-tests", "edit_file", {"path": "tests/test_table.py", "old_string": TESTS_OLD, "new_string": TESTS_NEW}),
             step("run-tests", "run_command", {"cmd_command": "python -m unittest", "description": "Run all the tests"})]

    def answer(self, messages, request):
        if not request.get("tools"):
            return {"text": "csv2md", "wait": 0.05}
        asked, seen = last_user(messages), calls_made(messages)
        if self.review in asked:
            return {"thinking": "Two cases nobody tried: a short row, and an align string longer than the header.",
                    "text": "The alignment itself is right. Two cases are not covered:\n\n"
                            "1. A row **shorter than the header** stops `render()` with an `IndexError`.\n"
                            "2. `--align` with **more letters than columns** is accepted without a word.\n\n"
                            "Shall I fix both and add a test for each?"}
        self.title = "Right-aligned columns" if self.task in asked else "About csv2md"
        if self.task in asked:
            for move in self.edits:
                if move["tool"]["id"] not in seen:
                    return move
            return {"text": "Added `--align`: `r` right-aligns a column and marks its rule with `:`. There is a test for it."}
        return {"text": "**csv2md** prints a CSV file as a Markdown table: `table.py` reads the rows and pads the columns, "
                        "`cli.py` is the command line."}

    def prepare(self, settings, url, base):
        from record import Model
        from sim_gui import bridge
        from sim_gui.services import providers
        super().prepare(settings, url, base)
        home = settings.values["connection"]
        settings.rename_connection(home, "This computer")
        for name, host, provider, models in CLOUDS.values():
            settings.save_connection(name, {"ollama_host": host, "api_provider": provider, "model": models[0], "context_auto": False,
                                            "model_context_tokens": 200_000, "api_key": os.environ["AGENT_SIM_API_KEY"]})
        settings.use_connection(home)
        ask = providers.list_models

        def listed(address, key="", timeout=8.0):
            known = CLOUDS.get(urlsplit(address).hostname)
            return {"ok": True, "models": sorted(known[3])} if known else ask(address, key, timeout)
        providers.list_models = listed
        providers.openrouter_endpoints = lambda model, key="", timeout=10.0: {"ok": True, "endpoints": []}
        # A server of its own, whose cache holds nothing of what the model of this computer has read.
        self.cloud = serve(Model, state={"scene": self})
        there = f"http://127.0.0.1:{self.cloud.server_port}/v1"

        class Engine(bridge.AgentProcess):
            def __init__(self, session, options, *rest, **more):
                super().__init__(session, options, *rest, **more)
                if urlsplit(options.get("ollama_host") or "").hostname in CLOUDS:
                    self.init["options"] = {**options, "ollama_host": there, "api_provider": "llamacpp"}
        bridge.AgentProcess = Engine

    def close(self):
        self.cloud.shutdown()
        super().close()

    def ready(self, bridge):
        bridge.ready.activate()  # as the app's window does: a chat's engine starts while its message is typed

    def ask(self, stage, text, answer):
        page = stage.page
        page.locator('[data-action="new"]').first.click()
        page.locator("#prompt").click()
        page.keyboard.type(text)
        page.keyboard.press("Enter")
        stage.wait(f"#messages >> text={answer}")

    def run(self, stage):
        page = stage.page
        # Before the clip: two chats the model of this computer has worked in.
        self.ask(stage, self.other, "is the command line")
        self.ask(stage, self.task, "There is a test for it")
        page.mouse.move(*VIEW_PARK)
        stage.pause(900)
        stage.record()
        stage.caption("Your own model and two clouds, side by side")
        stage.pause(600)
        stage.link("settings")
        stage.click('[data-action="settings-tab"][data-tab="provider"]')
        rows = page.locator(".connection-row")
        stage.wait(rows.nth(2))
        # The window's whole width, from its upper edge: nothing of it is cut at the sides.
        left, top, width, _ = stage.around(".settings-modal")
        stage.focus((left, top - 4, width, 532), zoom=1.6)
        stage.pause(2600)
        stage.caption("One press switches between them")
        for row in (1, 0):
            stage.click(rows.nth(row).locator('[data-action="connection-use"]'))
            stage.pause(1300)
        page.keyboard.press("Escape")
        page.locator(".modal").wait_for(state="detached")
        stage.caption("Or take a cloud model for one chat alone")
        # The message field, the menu over it and the answer: one view for all of them, and the camera stays there.
        left, top, _, height = stage.around("#composer")
        chat = (left, top - 372, 960, height + 372 + 60)
        stage.focus(chat, zoom=1.5)
        stage.click("#model-button")
        stage.wait("#model-list .connection-label >> nth=2")
        stage.pause(2000)
        stage.caption("The menu says how much it has to read first")
        left, top, _, height = stage.around("#model-list .menu-note >> nth=0")
        page.mouse.move(left + 130, top + height - 8, steps=22)
        stage.pause(2400)
        stage.click('#model-list [data-value="qwen/qwen3-coder"]')
        stage.pause(500)
        stage.caption("This chat goes on with the cloud model")
        stage.click("#prompt")
        stage.type(self.review, delay=30)
        page.keyboard.press("Enter")
        stage.wait("#messages >> text=add a test for each", within=4)
        stage.pause(3000)
        stage.focus(None)
        stage.caption("The other chats stay with your own model")
        stage.click(page.locator(".session-row", has_text="About csv2md"))
        page.mouse.move(*VIEW_PARK, steps=10)
        stage.pause(700)
        stage.focus(chat, zoom=1.5)
        stage.pause(3000)
        stage.stop()


# ---------------------------------------------------------------- a watcher

FLAT = "https://homes.example.com/flat/12"
FLAT_PAGE = """<!doctype html>
<html lang="en">
<title>2-bedroom flat, 12 Cedar Street</title>
<main>
  <h1>2-bedroom flat, 12 Cedar Street</h1>
  <dl><dt>Price</dt><dd>{price}</dd><dt>Area</dt><dd>58 m²</dd><dt>Floor</dt><dd>3 of 5</dd></dl>
  <p>A quiet street, the tram stop is five minutes away.</p>
</main>
</html>
"""
FLAT_NOTES = """# Looking for a flat

- two bedrooms, up to $200,000
- a quiet street, a tram close by
- viewings: at the weekend, or after 6 pm
- we could move in from March
"""
FALLEN = """The price went from $214,000 to **$198,500**, so it is within your limit now. The letter is ready, nothing was sent:

> Hello,
>
> I saw that the flat at 12 Cedar Street is now $198,500. Is it still for sale? Could we see it on Saturday, or on a weekday after 6 pm? We could move in from March.
>
> Thank you!

Shall I change anything in it?"""


class Watchers(Indoors):
    """A watcher on the price of a flat: set up in the form, which looks at the page first and shows what it saw; then
    the price falls below the line, the app says so and the agent has a letter ready. The site is played: the app's own
    reading of pages gets its answers from here. Two days go by between two moments of the clip (later)."""
    settings = {"planning_enabled": False, "plan_read": False}
    title = "Questions for a viewing"
    question = "What should I ask at a viewing?"
    price = "$214,000"

    def answer(self, messages, request):
        if self.question in last_user(messages):
            return {"text": "Five questions that say the most about a flat:\n\n1. Why are they selling, and since when?\n"
                            "2. What do heating and water cost in winter?\n3. How old are the pipes and the wiring?\n"
                            "4. What is planned for the building, and who pays?\n5. How loud is it in the evening?"}
        if request.get("tools") and "notes" not in calls_made(messages):
            return step("notes", "read_file", {"path": "notes.md"}, thinking="Within reach now. What did they note about viewings?")
        return {"thinking": "Short and polite, with the times from the notes. I send nothing.", "text": FALLEN}

    def make_projects(self, base: Path):
        project = base / "new-flat"
        project.mkdir(parents=True, exist_ok=True)
        (project / "notes.md").write_text(FLAT_NOTES, encoding="utf-8", newline="\n")
        return [("new-flat", project)] + other_projects(base)

    def prepare(self, settings, url, base):
        import httpx
        from sim_gui.services import research
        super().prepare(settings, url, base)

        def site(request):
            if str(request.url) != FLAT:
                self.outside.asked.append(f"{request.method} {request.url}")
                return httpx.Response(404)
            return httpx.Response(200, html=FLAT_PAGE.format(price=self.price))

        async def public(_host):
            return True
        # No name is looked up and no address opened: every page the app reads by itself comes from site().
        research.public_host = public
        research.web_client = lambda *_args, **_options: httpx.AsyncClient(transport=httpx.MockTransport(site))

    def ready(self, bridge):
        bridge.ready.activate()
        self.hub = bridge.watchers

    def later(self):
        """Two days of looks that found the same price, written down as they would have been, and the one that finds another."""
        row, hour = self.hub.rows[0], 3600
        journal, last = self.hub.state(row["id"])["journal"], self.hub.state(row["id"])["last"]
        since = journal[0]["at"] = journal[0]["at"] - 48 * hour
        journal.append({"kind": "same", "at": since + hour, "until": since + 47 * hour, "to": last, "count": 47})
        self.price = "$198,500"
        self.hub.look_now(row["id"])

    @staticmethod
    def scroll(stage, target):
        """The form turned, as by the wheel, until target stands at its top."""
        stage.page.evaluate("""(target) => { const form = document.querySelector('.watch-detail'), top = (node) => node.getBoundingClientRect().top;
          form.scrollBy({ top: top(document.querySelector(target)) - top(form) - 22, behavior: 'smooth' }); }""", target)
        stage.pause(600)

    def run(self, stage):
        page = stage.page
        # Before the clip: a chat, for the person to be busy with something else when the news comes.
        page.locator("#prompt").click()
        page.keyboard.type(self.question)
        page.keyboard.press("Enter")
        stage.wait("#messages >> text=in the evening")
        page.mouse.move(*VIEW_PARK)
        stage.pause(900)
        stage.record()
        stage.caption("A watcher keeps an eye on a page for you")
        stage.pause(600)
        stage.click("#watchers-link")
        stage.pause(400)
        stage.click('.watch-empty [data-action="watch-new"]')
        stage.wait("#watch-form")
        # The form from the window's left edge, its whole width: it scrolls under the camera.
        left, top, _, _ = stage.around(".watch-detail")
        stage.focus((left + 28, top, 844, 498), zoom=1.6)
        stage.pause(500)
        stage.type("Flat on Cedar Street", delay=28)
        stage.click("#watch-address")
        page.keyboard.insert_text(FLAT)
        stage.pause(350)
        stage.click("#watch-near")
        stage.type("Price", delay=60)
        self.scroll(stage, "#watch-step-1")
        stage.caption("It looks at once and shows what it saw")
        stage.click("#watch-try")
        stage.wait(".watch-found >> visible=true")
        stage.pause(2000)
        stage.caption("Choose when it tells you")
        self.scroll(stage, "#watch-step-2")
        stage.click(".watch-condition .inline-select-trigger")
        stage.pause(450)
        stage.click(page.locator(".inline-select-menu button", has_text="goes below"))
        stage.click("#watch-when-0-value")
        stage.type("200000", delay=60)
        stage.pause(400)
        stage.caption("And what the agent does then")
        stage.click('[data-do="agent"]')
        self.scroll(stage, "#watch-step-3")
        stage.type("Draft a letter to the seller. Do not send it.", delay=28)
        stage.pause(700)
        stage.focus(None)
        stage.click("#watch-save")
        stage.wait("#watch-title")
        stage.caption("From now on it looks by itself, no model needed")
        stage.pause(2200)
        stage.click('.watchers-modal [data-action="close-modal"]')
        stage.caption("Two days later the price falls below your line")
        page.mouse.move(*VIEW_PARK, steps=12)
        stage.pause(300)
        self.hub.mail.came.emit(self.later)
        stage.wait("#toasts .toast")
        # The notice, the mark in the sidebar and the chat the agent began, in one view.
        stage.focus(stage.around("#watchers-link, #toasts .toast, .session-row"), zoom=1.5)
        stage.pause(2600)
        since, seen = time.time(), self.hub.state(self.hub.rows[0]["id"])
        while "tokens" not in seen["journal"][-1] and time.time() < since + 90:
            stage.pause(200)  # until the agent is done
        stage.shorten(since, 1)
        stage.caption("The journal: what it saw and what it did")
        stage.click("#watchers-link")
        chip = stage.wait(".watch-chip.link").first
        stage.focus((550, 165, 862, 500), zoom=1.6)  # the watcher's half of the window, clear of the list beside it
        stage.pause(1100)
        stage.caption(None)
        stage.pause(1500)
        stage.click(chip)
        letter = stage.wait("#messages article.message.assistant").last
        stage.caption("The letter is ready. Sending it is up to you")
        stage.focus(letter, zoom=1.6)
        page.mouse.move(*VIEW_PARK, steps=10)
        stage.pause(2200)
        stage.stop()


# ---------------------------------------------------------------- the memory

SALES = {"2026-11.csv": "way,orders,refunds,total\ncounter,1451,23,9139.20\npickup,419,7,2636.80\n",
         "2025-11.csv": "way,orders,refunds,total\ncounter,1366,19,8216.70\npickup,301,5,1805.60\n"}
# The chats of some months, and the notes they left: whose, title, text, days ago, times used, the chat.
CHATS = {"Front page": 96, "October report": 52, "December poster": 4}
NOTES = [("shared", "Likes short reports", "The conclusion first, then the numbers. No introduction, one screen at the most.", 52, 14, "October report"),
         ("own", "Orders are counted without refunds", "Pickup is a line of its own. Compared with the same month a year ago.", 52, 11, "October report"),
         ("shared", "Opening hours", "Open every day from 8 to 19.", 96, 5, "Front page"),
         ("shared", "New opening hours", "Open from 7:30 on weekdays and from 9 at the weekend.", 4, 1, "December poster"),
         ("shared", "Away over the holidays", "Answers once a day, in the evening.", 2, 3, "December poster")]
# What is over: whose, title, text, why, days ago.
OVER = [("shared", "Looking for a second barista", "Evenings and weekends.", "user", 24),
        ("own", "The site is built with make", "make build, then make check.", "agent", 11),
        ("shared", "Discount for the first order", "10% off, for two weeks.", "date", 7)]


class Memory(Indoors):
    """What the agent remembers, in the open: an answer written the way the person likes it, the line under it with the
    notes it drew on, and the page with all of them: two that disagree and one of them chosen, where each comes from and
    how long it holds, and the past. The notes are written before the app starts, as months of use would have left them."""
    settings = {"planning_enabled": False, "plan_read": False}
    title = "November report"
    prompt = "Draft the report for November."
    steps = [step("style", "notebook_read", {"title": "Likes short reports", "scope": "global"},
                  thinking="A report: how do they like it? I have a note on that."),
             step("orders", "notebook_read", {"title": "Orders are counted without refunds", "scope": "project"}),
             step("now", "read_file", {"path": "sales/2026-11.csv"}, thinking="The month itself, then the same month a year ago."),
             step("before", "read_file", {"path": "sales/2025-11.csv"})]
    final = {"thinking": "1428 + 412 = 1840 orders against 1347 + 296 = 1643. The conclusion first.",
             "text": "**1,840 orders in November, 12% more than a year ago.**\n\n- Pickup: 412, up 39%\n- At the counter: 1,428, up 6%\n"
                     "- Average order: 6.40 against 6.10\n\nRefunds are left out."}

    def make_projects(self, base: Path):
        project = base / "coffee-shop"
        (project / "sales").mkdir(parents=True, exist_ok=True)
        for name, rows in SALES.items():
            (project / "sales" / name).write_text(rows, encoding="utf-8", newline="\n")
        self.project = project
        return [("coffee-shop", project)] + other_projects(base)

    def ready(self, bridge):
        from sim_gui.services.notebook import Notebook, project_notebook
        today, space, chats = datetime.now(timezone.utc), bridge.settings.values["active_workspace"], {}

        def ago(days):
            return (today - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
        for title, days in CHATS.items():
            chat = bridge.store.create(str(self.project), bridge.settings.public())
            chat.update(title=title, workspace_id=space, updated=(today - timedelta(days=days)).isoformat(),
                        messages=[{"id": chat["id"], "role": "user", "text": title, "attachments": [], "images": []}])
            bridge.sessions[chat["id"]] = chat
            bridge.store.save(chat)
            chats[title] = chat["id"]
        books = {"shared": Notebook(bridge.settings.directory), "own": project_notebook(bridge.settings.directory, self.project)}
        for whose, title, body, days, used, chat in NOTES:
            books[whose].save(title, body, origin={"project": "coffee-shop", "chat": chats[chat], "author": "agent"})
            books[whose].set(title, updated=ago(days), used=used)
        books["shared"].set("New opening hours", rival=json.dumps({"scope": "global", "title": "Opening hours"}))
        books["shared"].set("Away over the holidays", until=(date.today() + timedelta(days=14)).isoformat())
        for whose, title, body, why, days in OVER:
            books[whose].save(title, body, origin={"project": "coffee-shop", "author": "agent"})
            books[whose].set(title, updated=ago(days + 40))
            books[whose].retire(title, why)
            with closing(books[whose].connect()) as db, db:
                db.execute("UPDATE past SET gone=? WHERE title=?", (ago(days), title))
        bridge.ready.activate()

    def run(self, stage):
        page = stage.page
        # The memory's window as a person may drag it: narrower, for the clip to show it large.
        page.add_style_tag(content=".modal.memory-modal { width: 880px; }")
        page.mouse.move(*VIEW_PARK)
        stage.pause(2500)  # the first engine loads, as it does before anybody has typed a word
        stage.record()
        stage.caption("The agent remembers how you like your reports")
        stage.pause(700)
        stage.click("#prompt")
        stage.type(self.prompt, delay=34)
        stage.pause(300)
        page.keyboard.press("Enter")
        stage.wait("#messages article.message.assistant")
        left, _, width, _ = stage.around("#composer")
        stage.focus((left, 147, width, 506), zoom=1.6)
        line = stage.wait(".memory-line", within=4)
        stage.pause(2000)
        stage.caption("Under the answer: the notes it drew on")
        stage.click(line)
        whole = stage.wait('.memory-drawn [data-action="notebook"]')
        stage.pause(2600)
        stage.caption("All it remembers is open to you")
        stage.click(whole)
        stage.wait("#memory-ask")
        left, top, width, _ = stage.around(".memory-modal")
        stage.focus((left, top, width, 526), zoom=1.6)
        stage.pause(1700)
        stage.caption("Two notes disagree: you say which is right")
        stage.pause(1400)
        stage.click(page.locator("#memory-ask .memory-side", has_text="New opening").locator('[data-action="memory-keep"]'))
        page.locator("#memory-ask").wait_for(state="detached")
        stage.pause(500)
        stage.caption("Where each came from, how long it holds, how often it helped")
        stage.focus((left, top + 137, width, 526), zoom=1.6)
        note = page.locator(".memory-card", has_text="Likes short reports")
        for mark in (".memory-origin", ".memory-mark >> text=always", ".memory-mark >> text=used"):
            x, y, across, down = stage.around(note.locator(mark))
            page.mouse.move(x + min(across, 150) - 8, y + down + 2, steps=18)
            stage.pause(850)
        stage.caption("What is outdated waits in Past, and can come back")
        stage.click("#memory-tab-past")
        stage.pause(1300)
        stage.point(page.locator(".memory-card", has_text="Opening hours").locator('[data-action="memory-back"]'))
        stage.pause(1500)
        stage.stop()


# ---------------------------------------------------------------- a word in another script

class Letters(Scene):
    """A small model drops a Chinese word into an English answer. One switch, the same question, and the word reaches the
    chat no more: the app cuts the answer before it, and the model goes on from there."""
    settings = {"permission_mode": "bypassPermissions", "planning_enabled": False}
    paced = True
    title = "What a cache is"
    prompt = "What is a cache? Two sentences, please."
    before = "A cache keeps a copy of data close to where it is "
    after = ", so the next read does not have to wait. When the data changes, the copy is thrown away and read anew."

    def answer(self, messages, request):
        if messages[-1].get("role") == "assistant":  # the app's second request: the answer goes on where it was cut
            return {"text": "used" + self.after, "wait": 0.15}
        return {"text": self.before + "使用" + self.after}

    def run(self, stage):
        page = stage.page
        page.locator("#prompt").click()
        page.keyboard.type(self.prompt)
        page.keyboard.press("Enter")
        stage.wait("#messages >> text=and read anew")
        page.mouse.move(*VIEW_PARK)
        stage.pause(900)
        stage.record()
        stage.caption("A small model slips: a Chinese word in an English answer")
        stage.pause(900)
        answer = "#messages article.assistant >> nth=-1"
        stage.focus(answer, zoom=1.7)
        stage.pause(2800)
        stage.focus(None)
        stage.caption("Settings → Generation: take such words out")
        stage.link("settings")
        stage.click('[data-action="settings-tab"][data-tab="generation"]')
        stage.pause(400)
        # Wide enough for its words, and its switch in the middle.
        left, top, width, height = stage.around('[data-feature="script_guard"]')
        stage.focus((left - 8, top - 60, width + 16, height + 120), zoom=2)
        stage.pause(900)
        stage.click('[data-feature-switch="script_guard"]')
        # What is done with them ends the view: the list of scripts below it is another matter.
        page.locator("#setting-script_guard").evaluate("(node) => node.closest('.setting-field').scrollIntoView({ block: 'end' })")
        page.mouse.move(*VIEW_PARK, steps=10)
        stage.pause(300)
        left, top, width, _ = stage.around('[data-feature="script_guard"] .feature-head')
        *_, bottom = stage.around('[data-feature="script_guard"] .setting-field >> nth=0')
        stage.focus((left - 8, top - 10, width + 16, 190 + bottom / 2), zoom=2)
        stage.pause(2400)
        stage.focus(None)
        stage.click('[data-action="save-settings"]')
        page.locator(".modal").wait_for(state="detached")
        page.evaluate("document.querySelectorAll('#toasts > *').forEach((row) => row.remove())")
        stage.pause(500)
        stage.caption("The same question again: the answer is cut before the word and goes on")
        page.locator(answer).hover()
        stage.click('[data-action="message-regenerate"] >> nth=-1')
        page.mouse.move(*VIEW_PARK, steps=10)
        stage.pause(400)
        stage.wait("#messages >> text=Words in another script taken out", within=5)
        stage.focus(answer, zoom=1.7)
        stage.pause(3600)
        stage.stop()


PAGES = {"connections": Connections, "watchers": Watchers, "memory": Memory, "letters": Letters}
