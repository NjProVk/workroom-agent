"""The console's lists over the app itself: what it keeps comes in its own shape here, not in one a check has made up, and reaches the screen in words."""
from __future__ import annotations

import json
import re

import pytest

from a_desk import Terminal
from agent_sim.core import paths
from sim_gui.console import talk as talk_module
from sim_gui.console.link import Refused
from sim_gui.console.talk import Talk
from sim_gui.console.words import Words
from test_qt_bridge import bridge_with_chat, spin_until

RAW = re.compile(r"[\[{]['\"{]|\bNone\b|\bTrue\b|\bFalse\b|<\w+ object|undefined")  # a value as Python prints it


class Over:
    """A conversation whose app is the real one, in this process."""
    def __init__(self, app, bridge, chat, folder):
        self.app, self.bridge, self.waits, self.number = app, bridge, {}, 0
        self.viewer = bridge.join(self.hear)
        self.terminal = Terminal(100, 34)
        self.talk = Talk(self.terminal, Words("ru"), str(folder), None, chat=chat, branch="", environment={"TERM": "xterm-256color"})
        self.talk.heard("reached", self)
        self.settle()

    def ask(self, method, then=None, paths=None, **args):
        self.number += 1
        self.waits[str(self.number)] = then
        self.bridge.serve(self.viewer, json.dumps({"id": str(self.number), "method": method, "args": args, **({} if paths is None else {"paths": [str(path) for path in paths]})}))

    def hear(self, channel, raw):
        row = json.loads(raw)
        if channel == "c":
            self.talk.heard("news", row)
        elif (then := self.waits.pop(row["id"], None)) is not None:
            then(None if row["error"] else row["result"], Refused(row["error"], row.get("wrong")) if row["error"] else None)

    def close(self):
        pass

    def settle(self):
        """Until all that was asked for has come."""
        spin_until(self.app, lambda: not self.waits, timeout=20)
        self.talk.draw()

    def keep(self, method, **args):
        """Something the app is to keep, made as its window makes it."""
        got = []
        self.ask(method, lambda result, refused: got.append((result, refused)), **args)
        spin_until(self.app, lambda: got, timeout=20)
        assert got[0][1] is None, f"{method}: {got[0][1]}"
        return got[0][0]

    def opens(self, command):
        self.talk.page = self.talk.pick = None
        self.talk.field.put(command)
        self.talk.heard("keys", "\r")
        self.settle()
        assert self.talk.page is not None or self.talk.pick is not None, command
        return "\n".join(line.replace("\u00a0", " ") for line in self.terminal.glass.seen())


@pytest.fixture
def over(tmp_path, tmp_path_factory, monkeypatch):
    # Not one look into the home folder of whoever runs this.
    assert paths.of_the_user().is_relative_to(tmp_path_factory.getbasetemp())
    monkeypatch.setattr(talk_module, "Link", lambda line, inbox: line)
    app, bridge, session = bridge_with_chat(tmp_path)
    bridge.settings.save({"language": "ru", "setup_done": True, "watchers": True, "model": "qwen3-coder"})
    yield Over(app, bridge, session["id"], session["project"])
    bridge.close()


def test_what_the_app_keeps_is_said_in_words(over, tmp_path):
    chat, bills = over.talk.chats.open["id"], tmp_path / "bills"
    bills.mkdir()
    over.keep("memory", action="save", scope="project", title="Цены", body="Всегда в гривнах.", id=chat)
    over.keep("locks_switch", on=True, id=chat)
    over.keep("locks_add", rule=".env", id=chat)
    over.keep("secrets_save", name="пароль базы", value="hunter2hunter2", id=chat)
    over.keep("save_settings", schedules=[{"id": "morning", "name": "Утренний отчёт", "enabled": True, "prompt": "Собери отчёт", "repeat": "daily", "time": "09:00", "folder": ""}])
    over.keep("queue", action="add", text="Прогони тесты", folder=str(tmp_path))
    over.keep("watchers", action="save", watcher={"name": "Новые счета", "source": {"kind": "folder", "folder": str(bills), "mask": "*.txt"}, "every": 60, "match": "any", "when": [{"is": "new"}],
                                                  "do": [{"do": "app"}]})
    for command, wanted in (("/память", ["Цены", "Всегда в гривнах."]), ("/замки", [".env"]), ("/секреты", ["пароль базы"]), ("/расписание", ["Утренний отчёт", "Собери отчёт"]), ("/очередь", ["Прогони тесты"]),
                            ("/дозорные", ["Новые счета", "Папка, раз в минуту", "(*.txt)", "Скажу, когда появится новое", "Сделать: Сообщить в приложении"]), ("/модель", ["qwen3-coder"]),
                            ("/права", []), ("/режим", []), ("/настройки", []), ("/помощь", []), ("/чаты", [])):
        text = over.opens(command)
        assert all(words in text for words in wanted) and not RAW.search(text) and "hunter2" not in text, f"{command}\n{text}"
