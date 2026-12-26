"""The demo's scene of two chats that write to each other. record.py runs it with the others."""
from __future__ import annotations

import re
import time
from pathlib import Path

from scenes import VIEW_PARK, Scene, calls_made, last_user, step

BUILD = '''"""Builds a level of the game; only what changed is made anew."""
import pathlib
import time

out = pathlib.Path("out/rooftops.pak")
parts = ["sounds"] if out.exists() else ["meshes", "textures", "shaders", "lights", "sounds"]
for part in parts:
    for share in range(25, 101, 25):
        print(f"{part:<9}{share:>4}%", flush=True)
        time.sleep(0.8 if out.exists() else 2)
out.parent.mkdir(exist_ok=True)
out.write_text("rooftops", encoding="utf-8")
print("built out/rooftops.pak")
'''
GAME, DRIVER = "Rooftop game", "Graphics driver"


def words(messages):
    return "\n".join(str(row.get("content")) for row in messages)


class Chats(Scene):
    """A game is built in one chat while the driver of the graphics card is updated in another: the second asks the first to
    start no new builds. Two real engines and the app between them; only what the two models say is written here."""
    settings = {"planning_enabled": False, "plan_read": False, "permission_mode": "default", "change_card": False, "show_message_tokens": False,
                "permission_allow": ["run_command(python build.py*)"]}
    build = "Build the rooftops level."
    ask = "I'm updating the graphics driver. Ask the game's chat to start no new builds."
    again = "The footsteps sound right now. Build it again."

    def make_projects(self, base: Path):
        self.game, home = base / "rooftop-game", base / "home-lab"
        (self.game / "src").mkdir(parents=True)
        (self.game / "build.py").write_text(BUILD, encoding="utf-8", newline="\n")
        home.mkdir()
        (home / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
        return [("home-lab", home), ("rooftop-game", self.game)]

    def ready(self, bridge):
        """The game's chat is at work before the clip begins."""
        chat = bridge.store.create(str(self.game), bridge.settings.public())
        chat["workspace_id"] = "demo1"
        bridge.sessions[chat["id"]] = chat
        bridge.send_message({"id": chat["id"], "text": self.build})

    def answer(self, messages, request):
        if not request.get("tools"):
            return {"text": "A short answer.", "wait": 0.05}
        seen, asked, said = calls_made(messages), last_user(messages), words(messages)
        if self.build not in said:
            self.title = DRIVER
            if "tell" not in seen:
                return step("tell", "message_chat", {"chat": GAME, "text": "Please start no new builds: the graphics driver is being updated. Does one run now, and for how long?",
                                                     "ask_to_wait": "no new builds: the graphics driver is being updated"},
                            thinking="The game is built in another chat. I ask its agent to hold its builds, and what runs there now.")
            return {"text": f"**{GAME}** starts no new builds. The one it has ends in about 20 seconds, then go ahead with the driver.\n\n"
                            "When it is in, press **All done** or just tell me."}
        self.title = GAME
        if "What you waited for is over" in asked:
            if "build-2" not in seen:
                return step("build-2", "run_command", {"cmd_command": "python build.py", "description": "Build the level that was put off"},
                            text="The new driver is in, so here is the build I put off.")
            return {"text": "Built: `out/rooftops.pak`, with the new footsteps."}
        if self.again in asked:
            return {"text": f"Not yet: the chat **{DRIVER}** asked for no new builds while the driver is being updated.\n\n"
                            "I put this one off, and it starts by itself as soon as that is done."}
        if "build-1" not in seen:
            return step("build-1", "run_command", {"cmd_command": "python build.py", "description": "Build the rooftops level"})
        sender = re.search(rf"“{DRIVER}” \(id ([0-9a-f]{{8}})", said)
        if sender and "reply" not in seen:
            return step("reply", "message_chat", {"chat": sender[1], "reply": False,
                                                  "text": "No new builds from me. One is running: about 20 seconds left, then the card is free."})
        task = re.search(r"background task ([0-9a-f]{12})", said)
        if task and "wait-1" not in seen:
            return step("wait-1", "task_wait", {"task_id": task[1]})
        return {"text": "Built: `out/rooftops.pak`. I start no new ones until the driver is in."}

    def run(self, stage):
        page = stage.page
        game, driver = (page.locator(f'.session-row[title="{name}"]') for name in (GAME, DRIVER))
        # Before the clip: the build has begun.
        stage.wait(game).click()
        stage.wait("#messages .sequence-summary").click()
        page.mouse.move(*VIEW_PARK)
        stage.pause(1600)
        stage.record()
        stage.caption("One chat builds a game")
        stage.pause(2000)
        stage.caption("Ask another chat to pass something on")
        stage.click(".workspace-empty")
        stage.click("#prompt", before=60)
        stage.type(self.ask, delay=24)
        stage.pause(250)
        page.keyboard.press("Enter")
        send = stage.wait('#question [data-action="answer"][data-value="y"]', within=2)
        stage.caption("You see the message before it goes")
        stage.focus("#question", zoom=1.45)
        stage.pause(2700)
        stage.click(send)
        page.mouse.move(*VIEW_PARK, steps=12)
        stage.focus(None)
        stage.wait("#messages >> text=about 20 seconds left", timeout=30_000, within=2.2)
        stage.caption("The other agent answers, and its build goes on")
        stage.wait("#messages >> text=or just tell me")
        page.mouse.move(*VIEW_PARK, steps=10)
        self.close_up(stage, "#messages .talk-card")
        stage.pause(3300)
        stage.caption("The request stays, even after a restart")
        done = page.locator('#talk-bars [data-action="talk-done"]')
        left, top, width, height = stage.around(done)
        page.mouse.move(left + width - 14, top + height + 10, steps=22)  # beside the button: its words stay readable
        stage.pause(2000)
        # The other chat ends its first build before it is asked for the next.
        stage.focus(None)
        since = time.time()
        game.locator(".row-running").wait_for(state="detached", timeout=60_000)
        stage.shorten(since, 0.5)
        stage.click(game)
        stage.wait("#talk-bars .talk-bar")
        stage.pause(400)
        stage.caption("Ask for a build there, and you are reminded")
        stage.click("#prompt")
        stage.type(self.again, delay=24)
        page.keyboard.press("Enter")
        stage.wait("#messages >> text=it starts by itself", within=1.8)
        page.mouse.move(*VIEW_PARK, steps=10)
        self.close_up(stage, page.locator("#messages .message.user").last)
        stage.pause(3000)
        stage.focus(None)
        stage.caption("One press when the driver is in")
        stage.click(driver)
        stage.pause(500)
        stage.click(done, before=600)
        stage.pause(600)
        stage.caption("The build that was put off starts by itself")
        stage.click(game)
        page.mouse.move(*VIEW_PARK, steps=10)
        self.close_up(stage, page.locator("#messages .talk-card").last)
        stage.wait("#messages >> text=with the new footsteps", within=5)
        stage.pause(2600)
        stage.stop()

    @staticmethod
    def close_up(stage, first):
        """The camera on a piece of the chat, from its top down to the message box."""
        stage.pause(250)
        left, top, width, _ = stage.around(first)
        box_left, box_top, box_width, box_height = stage.around("#composer")
        left, right = min(left, box_left), max(left + width, box_left + box_width)
        height = box_top + box_height + 60 - top
        stage.focus((left - 8, top - 16, right - left + 16, height), zoom=min(1.5, 810 / height))


CHATS = {"chats": Chats}
