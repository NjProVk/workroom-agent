"""The computer does not fall asleep while an agent works (Settings -> General), and once everything is done it goes to sleep or turns off, when the
user has asked for that this time (the tray, the queue). A minute is left to cancel it, and a message of the user's cancels it too."""
from __future__ import annotations

import re
import time

from PySide6.QtCore import QTimer

from .services import power as system

EVERY = 5000  # ms between two looks at what goes on
LEFT = 60     # seconds from "everything is done" to the sleep
LOW = 20      # percent of the battery below which the computer may do as it likes
AFTER = ("none", "sleep", "shutdown")
# What an agent leaves running for good, by its command; a build of such a thing has an end.
SERVER = re.compile(r"\b(?:dev|serve|server|start|watch|preview|runserver|uvicorn|gunicorn|hypercorn|nodemon|vite|jupyter|streamlit|storybook|tensorboard|http-server|livereload)\b"
                    r"|http\.server|flask run|rails s|php -S|compose up|tail -[fF]|--watch", re.I)
HAS_END = re.compile(r"\b(?:build|test|tests|compile|install|ci|migrate|lint|check|deploy|export|download|pull|push)\b", re.I)


def serves(task) -> bool:
    """Whether a command in the background is a server: it told that it is ready, or it looks like one."""
    said = str(task.get("label") or "")
    return task.get("status") == "running" and bool(task.get("serves") or SERVER.search(said) and not HAS_END.search(said))


class Power:
    def __init__(self, bridge):
        self.bridge, self.awake = bridge, system.Awake()
        self.after, self.seen, self.ends = "none", False, None  # seen: something was at work since it was asked for
        self.timer = QTimer(bridge)
        self.timer.setInterval(EVERY)
        self.timer.timeout.connect(self.look)
        self.timer.start()

    def busy(self) -> bool:
        """A queue that is to start later needs the computer as well; a server left running does not."""
        return self.bridge.at_work(waiting=False, servers=False) or self.bridge.queue.run["state"] == "scheduled"

    def look(self) -> None:
        busy = self.busy()
        self.awake.set(bool(busy and self.bridge.settings.values.get("keep_awake", True) and ((left := system.battery()) is None or left > LOW)))
        if self.after == "none":
            return
        # A question that waits would be gone with the app; sleep takes nothing away.
        if busy or self.after == "shutdown" and self.bridge.at_work(servers=False):
            self.seen = True
            if self.ends is not None:
                self.ends = None
                self.tell()
        elif self.seen and self.ends is None:
            self.ends = time.time() + LEFT
            QTimer.singleShot(LEFT * 1000 + 50, self.bridge, self.look)
            self.tell()
            if self.bridge.notifier and not self.bridge.window_focused:
                text = self.bridge.settings.text
                self.bridge.notifier("Workroom Agent", text("powerSleeps" if self.after == "sleep" else "powerTurnsOff").replace("{seconds}", f"{LEFT} {text('seconds')}"), "power")
        elif self.ends is not None and time.time() >= self.ends:
            self.go()

    def state(self) -> dict:
        return {"after": self.after, "ends": self.ends, "done": sum(task["status"] == "done" for task in self.bridge.queue.tasks) if self.ends else 0}

    def tell(self) -> dict:
        self.bridge.notify("power", self.state())
        return self.state()

    def choose(self, after) -> dict:
        if after not in AFTER:
            raise ValueError("Unknown choice")
        self.after, self.ends, self.seen = after, None, self.busy()
        return self.tell()

    def cancel(self) -> dict:
        return self.choose("none")

    def user_is_here(self) -> None:
        """They wrote something: what was asked for when they left holds no more."""
        if self.ends is not None:
            self.cancel()

    def action(self, args) -> dict:
        if "after" in args:
            return self.choose(args["after"])
        if args.get("cancel"):
            return self.cancel()
        if args.get("now") and self.ends is not None:
            self.go()
        return self.state()

    def go(self) -> None:
        if self.after == "none":
            return
        does = system.sleep if self.after == "sleep" else system.shut_down
        self.cancel()
        self.awake.set(False)
        self.bridge.flush()
        self.bridge.run_task(does, lambda _done, error: error and self.bridge.notify("power", {**self.state(), "failed": str(error)[:300]}))

    def close(self) -> None:
        self.timer.stop()
        self.awake.set(False)
