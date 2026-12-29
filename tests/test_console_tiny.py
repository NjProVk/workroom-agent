"""The console in a window of almost nothing: one that is being pulled, a pane of tmux, a terminal that has not been told its size yet. It is not to
be read there, but nothing breaks and nothing goes on without end, and once the window is large again everything stands in it."""
from __future__ import annotations

import faulthandler
from types import SimpleNamespace

import pytest

from a_desk import ASKED, CHAT, COMMAND, Desk
from sim_gui.console import tty
from sim_gui.console.chat_list import ChatList
from sim_gui.console.text import wrap
from test_console_first import LLAMA, NEW, OF_THE_APP, OLLAMA
from test_console_lists import LOCKS, NOTES
from test_console_talk import row

SIZES = ((1, 1), (2, 6), (5, 2), (10, 4), (16, 10), (40, 3), (60, 5))


def begun(monkeypatch, size, status="idle", **more):
    one = Desk(monkeypatch, columns=size[0], rows=size[1], settings={"setup_done": True})
    one.press("Почини", "\r")
    one.answer("send", CHAT)
    one.chat(status=status, **more)
    return one


def conversation(monkeypatch, size):
    one = begun(monkeypatch, size, "running")
    one.press("ещё одна длинная строка, которая никуда не помещается")
    return one


def command(monkeypatch, size):
    one = begun(monkeypatch, size, "waiting", question=COMMAND)
    one.press("\x1b[6~")
    return one


def asked(monkeypatch, size):
    one = begun(monkeypatch, size, "waiting", question=ASKED)
    one.press("\x1b[B")
    return one


def menu(monkeypatch, size):
    one = begun(monkeypatch, size)
    one.press("/мод", "\x1b[B")
    return one


def page(name, method=None, result=None):
    def opened(monkeypatch, size):
        one = begun(monkeypatch, size)
        one.press(*name, "\r")
        if method:
            one.answer(method, result)
        one.press("\x1b[B", "\x1b[6~", "а", "\x7f")
        return one
    return opened


def first(monkeypatch, size):
    one = Desk(monkeypatch, columns=size[0], rows=size[1], settings=NEW)
    one.answer("setup_presets", OF_THE_APP)
    one.answer("setup_detect", [LLAMA, OLLAMA])
    one.press("5", "\r", "http://a.very.long.address.example:8080/v1")
    return one


def chats(monkeypatch, size):
    return Desk(monkeypatch, columns=size[0], rows=size[1], sessions=[row("a", title="Очень длинное название чата, которое не помещается"), row("b", asks=True)], listing=lambda talk: ChatList(talk, "", alone=True))


KINDS = {"conversation": conversation, "command": command, "asked": asked, "menu": menu, "settings": page("/настройки"), "memory": page("/память", "memory", NOTES), "locks": page("/замки", "locks_view", LOCKS),
         "help": page("/помощь"), "rights": page("/права"), "first": first, "chats": chats}


@pytest.mark.parametrize("kind", KINDS)
def test_nothing_breaks_in_a_tiny_window(monkeypatch, kind):
    faulthandler.dump_traceback_later(120, exit=True)  # a line that is broken without end would hold the run up for ever
    try:
        for size in SIZES:
            one = KINDS[kind](monkeypatch, size)
            for other in ((max(1, size[0] - 3), max(1, size[1] - 1)), (90, 30)):
                one.terminal.glass.resize(*other)
                one.wait(0.5)
                one.wait(1.5)
            assert not one.talk.over and any(line.strip() for line in one.terminal.glass.seen())
    finally:
        faulthandler.cancel_dump_traceback_later()


def test_a_line_is_broken_even_where_not_a_sign_fits():
    assert ["".join(piece[0] for piece in line) for line in wrap([("да", "")], 1, [("› ", "")], [("  ", "")])] == ["› д", "  а", "  "]


def test_a_terminal_without_a_size_is_of_the_usual_one():
    """`docker exec` and its like: the size comes a moment later, and until then it is 0."""
    for said, taken in (((0, 0), (80, 24)), ((120, 0), (120, 24)), ((3, 2), (3, 2))):
        terminal = SimpleNamespace(console=SimpleNamespace(size=lambda said=said: said))
        assert tty.Terminal.size(terminal) == taken
