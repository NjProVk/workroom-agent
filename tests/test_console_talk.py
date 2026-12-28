"""The conversation in a terminal, from the keys that are pressed to what stands on the screen: the app is played by what it would send."""
from __future__ import annotations

import copy
import queue

import pytest

from a_terminal import Terminal as Glass
from sim_gui.console import talk as talk_module
from sim_gui.console.link import Refused
from sim_gui.console.talk import Talk
from sim_gui.console.words import Words

SETTINGS = {"language": "ru", "permission_mode": "default", "model": "models/qwen3-coder", "desktop_notifications": True, "desktop_notify_waiting": True, "desktop_notify_finished": True}


class Terminal:
    """What the talk writes stands on a played screen; the keys are put in by the check."""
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
    """A talk with the app played: what it asks is kept, and answered by the check."""
    def __init__(self, monkeypatch, columns=90, rows=30, sessions=(), settings=None, **about):
        self.now, self.asked = 1000.0, []
        monkeypatch.setattr(Talk, "reach", lambda talk: None)
        monkeypatch.setattr(talk_module, "Link", lambda line, inbox: line)
        self.terminal = Terminal(columns, rows)
        self.talk = Talk(self.terminal, Words("ru"), "/srv/shop", None, branch="main", clock=lambda: self.now, environment={"TERM": "xterm-256color"}, **about)
        self.talk.begin()
        self.talk.heard("reached", self)
        self.answer("bootstrap", {"settings": {**SETTINGS, **(settings or {})}, "sessions": list(sessions), "drafts": {}, "version": "1"})
        if not about.get("chat"):
            self.answer("model_place", {"own": True})
        self.draw()

    # As the link ------------------------------------------------------------------------------------
    def ask(self, method, then=None, paths=None, **args):
        self.asked.append((method, args, then))

    def close(self):
        pass

    def answer(self, method, result=None, refused=None):
        at = next(number for number, (name, _args, then) in enumerate(self.asked) if name == method and then)
        name, args, then = self.asked[at]
        self.asked[at] = (name, args, None)
        then(copy.deepcopy(result), refused)
        self.draw()
        return args

    def wanted(self, method):
        """The arguments of the requests of this kind, the latest last."""
        return [args for name, args, _then in self.asked if name == method]

    # As the user and the app -------------------------------------------------------------------------
    def wait(self, seconds):
        self.now += seconds
        self.draw()

    def draw(self):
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
        return self.terminal.glass.seen()

    def shows(self, words):
        return any(words in line for line in self.lines)


CHAT = {"id": "c", "title": "Скидка", "project": "/srv/shop", "status": "running", "messages": [{"id": "u", "role": "user", "text": "Почини"}, {"id": "a", "role": "assistant", "blocks": [], "complete": False}],
        "stats": {"turn_started": 990.0, "out_tok": 2140}, "options": {"permission_mode": "default", "model": "models/qwen3-coder"}, "subagents": {}, "updated": "2026-12-28T10:00:00+00:00"}
ASKED = {"id": "q", "kind": "text", "message": "Возвраты считать в месяце покупки?", "options": ["В месяце покупки", "В месяце возврата"]}


@pytest.fixture
def desk(monkeypatch):
    return lambda **about: Desk(monkeypatch, **about)


def test_a_digit_after_a_pause_answers_though_something_was_typed_before(desk):
    one = desk()
    one.press("Почини", "\r")
    one.answer("send", CHAT)
    one.chat(status="waiting", question=ASKED)
    one.wait(3)
    one.press(*"проверь 2")
    assert one.shows("Твоё сообщение сохранено: проверь 2")
    one.wait(1.5)
    one.press("3")
    assert one.shows("Enter ответить")
    one.press("В месяце заказа", "\r")
    assert one.wanted("answer") == [{"id": "c", "question_id": "q", "value": "В месяце заказа"}]
    one.answer("answer", True)
    one.chat()
    assert one.talk.field.text == "проверь 2" and one.shows("› проверь 2")
