"""The demo's scene of the user's other computers: a laptop whose screen the agent sees and whose mouse it uses. record.py
runs it with the others."""
from __future__ import annotations

import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time

from scenes import VIEW_PARK, Scene, calls_made, last_user, step


class Devices(Scene):
    """A program on the laptop does not open. Its screen is opened to the agent in Settings, the agent looks, finds the
    stopped database with a command, starts it and presses Retry on that screen. The app, its hub, the program on the other
    computer and the connection between them are the real ones; what the laptop shows and answers is made up (laptop.py)."""
    settings = {"planning_enabled": False, "plan_read": False, "devices_enabled": True, "change_card": False}
    title, other = "Invoices on the laptop", "What does this project do?"
    prompt = "The invoice program on my laptop does not open. See what is wrong and fix it."
    steps = [step("look", "machine_screen", {"on": "laptop"}, thinking="First I look at what it says there."),
             step("ask", "machine_run", {"on": "laptop", "command": "Get-Service postgresql*; Get-WinEvent -LogName System -MaxEvents 20", "description": "See whether the database runs, and why not"},
                  thinking="No connection to port 5432: that is PostgreSQL. Does it run at all?"),
             step("start", "machine_run", {"on": "laptop", "command": "Set-Service postgresql-x64-17 -StartupType AutomaticDelayedStart; Start-Service postgresql-x64-17 -PassThru",
                                           "description": "Start the database, and later than the rest from now on"},
                  thinking="It did not come up in time after the update. I start it, and have Windows start it later than the rest."),
             step("press", "machine_control", {"on": "laptop", "steps": [{"tool": "click", "args": {"x": 748, "y": 441}}], "description": "Press Retry in the program"},
                  thinking="Now the button on that screen.")]
    final = {"text": "**The invoices are open again.** Windows restarted at night after an update, and the database did not start in time.\n\n"
                     "- I started it and pressed **Retry** in the program.\n- From now on Windows starts it after everything else, so the next restart will not stop it.\n\n"
                     "Nothing in the data was touched."}

    def answer(self, messages, request):
        if self.other in last_user(messages):
            return {"text": "**csv2md** prints a CSV file as a Markdown table: `table.py` pads the columns, `cli.py` is the command line."}
        move = super().answer(messages, request)
        if (move.get("tool") or {}).get("id") == "press" and "press" not in calls_made(messages):
            seen = re.findall(r"obs_\d+", str(messages))
            move = {**move, "tool": {**move["tool"], "arguments": {**move["tool"]["arguments"], "observation_id": seen[-1] if seen else ""}}}
        # The picture of the laptop is read for a moment, by the model and by whoever watches the clip.
        return {**move, "wait": 4.4} if (move.get("tool") or {}).get("id") == "ask" else move

    def prepare(self, settings, url, base):
        # A list of devices of its own, never the one of whoever records.
        self.homes, self.before = Path(base) / ".pilot", os.environ.get("MACHINE_PILOT_HOME")
        os.environ["MACHINE_PILOT_HOME"] = str(self.homes / "here")
        settings.values["devices_enabled"] = True  # a switch that only its own page turns, not a saved form

    def ready(self, bridge):
        self.host = bridge.devices
        bridge.ready.activate()

    laptop = None

    def close(self):
        if self.laptop is not None:
            self.laptop.kill()
        os.environ.pop("MACHINE_PILOT_HOME") if self.before is None else os.environ.__setitem__("MACHINE_PILOT_HOME", self.before)

    def until(self, what, seconds=30):
        end = time.monotonic() + seconds
        while not what():
            if time.monotonic() > end:
                raise TimeoutError("the laptop of the clip did not come: " + str(self.host.seen)[:400])
            time.sleep(0.1)

    def pair(self):
        """The laptop is there before the clip begins, over this computer's own address."""
        self.until(lambda: self.host.seen["state"] == "on")
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        self.host.following.ask("config", set={"port": port, "listen": "127.0.0.1", "name": "studio"})
        line = self.host.following.ask("pair/line")["line"]
        self.laptop = subprocess.Popen([sys.executable, str(Path(__file__).with_name("laptop.py")), "pair", line], env={**os.environ, "MACHINE_PILOT_HOME": str(self.homes / "there")},
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}))
        self.until(lambda: any(one["online"] for one in self.host.seen.get("machines") or []))

    def allow(self, stage, value="y", zoom=1.45, wait=1500):
        yes = stage.wait(f'#question [data-action="answer"][data-value="{value}"]', within=3)
        stage.focus("#question", zoom=zoom)
        stage.pause(wait)
        stage.click(yes)
        stage.focus(None)

    def run(self, stage):
        page = stage.page
        self.pair()
        # Before the clip: another chat, so that the model has read the instructions and the tools already.
        self.title, title = "About csv2md", self.title
        page.locator("#prompt").click()
        page.keyboard.type(self.other)
        page.keyboard.press("Enter")
        stage.wait("#messages >> text=is the command line")
        self.title = title
        page.locator('[data-action="new"]').first.click()
        page.mouse.move(*VIEW_PARK)
        stage.pause(1500)
        stage.record()
        stage.caption("Your other computers: open a screen to the agent")
        stage.pause(400)
        stage.link("settings")
        stage.click('[data-action="settings-tab"][data-tab="devices"]')
        stage.click(page.locator('[data-action="devices-edit"]').first)
        choice = page.locator(".devices-trust", has=page.locator("#devices-screen-control"))
        choice.wait_for()
        stage.pause(500)
        choice.evaluate("(node) => node.scrollIntoView({ block: 'center', behavior: 'smooth' })")
        stage.pause(700)
        left, top, width, height = stage.around(".settings-modal")
        stage.focus((left, top, width, height), zoom=1.15)
        stage.click(choice)
        stage.pause(900)
        stage.click("#devices-save")
        stage.wait('.settings-confirm-box [data-confirm="yes"]')
        stage.pause(1500)
        stage.click('.settings-confirm-box [data-confirm="yes"]')
        stage.wait(".device-row .channel-badge.open")
        stage.pause(1200)
        page.keyboard.press("Escape")
        page.locator(".modal").wait_for(state="detached")
        stage.focus(None)
        stage.caption("Then say what is wrong there")
        stage.click("#prompt")
        stage.type(self.prompt, delay=26)
        page.keyboard.press("Enter")
        stage.caption("It asks before it looks at that screen")
        self.allow(stage, "a", wait=1800)
        stage.caption("What it sees there, you see here")
        shown = stage.wait("#messages .device-screen", within=3)
        stage.pause(450)
        stage.focus(shown.first, zoom=1.6)
        stage.pause(2900)
        stage.focus(None)
        stage.caption("A command finds why, another mends it")
        for _command in range(2):
            self.allow(stage)
        stage.caption("And the button no command can press")
        stage.wait("#question .screen-near .screen-aim", within=3)  # the place on the card itself
        self.allow(stage, wait=2800)
        stage.wait("#messages >> text=The invoices are open again", within=3)
        stage.caption("Mended, and you see how it stands there now")
        page.mouse.move(*VIEW_PARK, steps=8)
        stage.pause(1000)
        stage.focus("#messages .device-screen", zoom=1.6)
        stage.pause(2600)
        stage.focus(None)
        page.locator("#messages >> text=The invoices are open again").first.evaluate("(node) => node.scrollIntoView({ block: 'center', behavior: 'smooth' })")
        stage.pause(3600)
        stage.stop()


DEVICES = {"devices": Devices}
