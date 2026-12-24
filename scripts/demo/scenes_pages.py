"""The demo's scenes of what a person keeps in the app: the servers it works with, what it watches for them, what it
remembers. record.py runs them with the others."""
from __future__ import annotations

import os
import urllib.request
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit

from scenes import (CLI_NEW, CLI_OLD, TABLE_NEW, TABLE_OLD, TESTS_NEW, TESTS_OLD, VIEW_PARK, Scene, calls_made, last_user, step)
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
        stage.wait("#messages >> text=add a test for each")
        stage.pause(3000)
        stage.focus(None)
        stage.caption("The other chats stay with your own model")
        stage.click(page.locator(".session-row", has_text="About csv2md"))
        page.mouse.move(*VIEW_PARK, steps=10)
        stage.pause(700)
        stage.focus(chat, zoom=1.5)
        stage.pause(3000)
        stage.stop()


PAGES = {"connections": Connections}
