"""A console with the app played for the checks: what it asks the app for is kept and answered by the check, its keys are pressed and its news
told by the check, and what it draws stands on a played screen."""
from __future__ import annotations

import copy
import queue

from a_terminal import Terminal as Glass
from sim_gui.console import talk as talk_module
from sim_gui.console.talk import Talk
from sim_gui.console.words import Words
from sim_gui.version import VERSION

SETTINGS = {"language": "ru", "permission_mode": "default", "model": "models/qwen3-coder", "desktop_notifications": True, "desktop_notify_waiting": True, "desktop_notify_finished": True}
CHAT = {"id": "c", "title": "Скидка", "project": "/srv/shop", "status": "running", "messages": [{"id": "u", "role": "user", "text": "Почини"}, {"id": "a", "role": "assistant", "blocks": [], "complete": False}],
        "stats": {"turn_started": 990.0, "out_tok": 2140}, "options": {"permission_mode": "default", "model": "models/qwen3-coder"}, "subagents": {}, "updated": "2026-12-28T10:00:00+00:00"}
ASKED = {"id": "q", "kind": "text", "message": "Возвраты считать в месяце покупки?", "options": ["В месяце покупки", "В месяце возврата"]}
COMMAND = {"id": "q", "kind": "tool_confirm", "message": "…", "call": {"name": "run_command", "args": {"cmd_command": "npm publish", "description": "выложить пакет"}, "allow": ["npm publish"]},
           "view": {"title": "Подтверждение команды", "rows": [["$", "npm publish"]], "notes": [], "options": {"y": "", "a": "", "n": "", "r": ""}, "args": 0}}


def step(name, state="done", **more):
    return {"type": "tool", "name": name, "args": {}, "state": state, "result": "", **more}


def answer(*blocks, complete=True, **more):
    return {"id": "a", "role": "assistant", "complete": complete, "blocks": [{"type": "content", "text": one} if isinstance(one, str) else one for one in blocks], **({"elapsed": 4.0, "usage": {"written": 210}} if complete else {}), **more}


class Terminal:
    """What the console writes stands on a played screen; the keys are put in by the check."""
    erase, whole_keys, simple = "\x7f", False, False

    def __init__(self, columns, rows):
        self.glass, self.inbox, self.raw = Glass(columns, rows), queue.SimpleQueue(), ""

    def write(self, text):
        self.raw += text
        self.glass.write(text)

    def size(self):
        return self.glass.columns, self.glass.rows

    def enter(self):
        pass

    leave = enter


class Desk:
    """The app's side of a talk."""
    def __init__(self, monkeypatch, columns=90, rows=30, sessions=(), settings=None, make=None, drafts=None, version=VERSION, defaults=None, **about):
        self.now, self.requests, self.paths = 1000.0, [], {}
        monkeypatch.setattr(Talk, "reach", lambda talk: None)
        monkeypatch.setattr(talk_module, "Link", lambda line, inbox: line)
        self.terminal = Terminal(columns, rows)
        self.talk = (make or Talk)(self.terminal, Words("ru"), about.pop("folder", "/srv/shop"), None, **{"branch": "main", "clock": lambda: self.now, "environment": {"TERM": "xterm-256color"}, **about})
        self.talk.begin()
        self.talk.heard("reached", self)
        self.answer("bootstrap", {"settings": {**SETTINGS, **(settings or {})}, "sessions": list(sessions), "drafts": drafts or {}, "version": version, "defaults": defaults or {}})
        if not about.get("chat") and self.wanted("model_place"):
            self.answer("model_place", {"own": True})
        self.draw()

    # As the link ------------------------------------------------------------------------------------
    def ask(self, method, then=None, paths=None, **args):
        self.requests.append((method, args, then))
        if paths is not None:
            self.paths[method] = list(paths)

    def close(self):
        pass

    def answer(self, method, result=None, refused=None):
        at = next(number for number, (name, _args, then) in enumerate(self.requests) if name == method and then)
        name, args, then = self.requests[at]
        self.requests[at] = (name, args, None)
        then(copy.deepcopy(result), refused)
        self.draw()
        return args

    def wanted(self, method):
        """The arguments of the requests of this kind, the latest last."""
        return [args for name, args, _then in self.requests if name == method]

    # As the user and the app -------------------------------------------------------------------------
    def wait(self, seconds):
        self.now += seconds
        self.draw()

    def draw(self):
        if self.talk.over:
            return
        self.talk.draw()
        while getattr(self.talk.screen, "unsettled", False):  # the window has another size: a moment later the terminal is asked for its cursor
            self.now += 0.05
            asked = self.terminal.raw.count("\x1b[6n")
            self.talk.draw()
            if self.terminal.raw.count("\x1b[6n") > asked:
                self.talk.heard("keys", f"\x1b[{self.terminal.glass.y + 1};{self.terminal.glass.x + 1}R")
                self.talk.draw()

    def press(self, *signs, pause=0.05):
        for one in signs:
            self.now += pause
            self.talk.heard("keys", one)
            self.draw()

    def news(self, kind, payload):
        self.talk.heard("news", {"type": kind, "payload": copy.deepcopy(payload)})
        self.draw()

    def chat(self, **more):
        self.news("session", {**CHAT, **more})

    # What is seen ------------------------------------------------------------------------------------
    @property
    def lines(self):
        """The window's lines; a space that is no break is one like the others here."""
        return [line.replace("\u00a0", " ") for line in self.terminal.glass.seen()]

    def shows(self, words):
        return any(words in line for line in self.lines)
