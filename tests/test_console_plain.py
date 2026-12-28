"""The conversation where nothing can be drawn over: line by line, without a single order to the terminal."""
from __future__ import annotations

import queue

import pytest

from a_desk import ASKED, CHAT, COMMAND, Desk, answer, step
from sim_gui.console.main import read
from sim_gui.console.plain import Plain


class Lines:
    erase, whole_keys, simple = "\x7f", False, True

    def __init__(self):
        self.inbox, self.raw = queue.SimpleQueue(), ""

    def write(self, text):
        self.raw += text

    def size(self):
        return 80, 24

    def enter(self):
        pass

    leave = enter


class Plainly(Desk):
    def __init__(self, monkeypatch, **about):
        self.lines_of = Lines()
        super().__init__(monkeypatch, make=lambda _terminal, *given, **more: Plain(self.lines_of, *given, **more), **about)

    def line(self, words):
        self.now += 2
        self.lines_of.raw += words + "\n"  # the terminal shows what is typed
        self.talk.heard("line", words)
        self.draw()

    @property
    def said(self):
        return self.lines_of.raw.replace("\u00a0", " ")


@pytest.fixture
def plain(monkeypatch):
    return lambda **about: Plainly(monkeypatch, **about)


def test_a_conversation_line_by_line(plain):
    one = plain()
    assert one.said.endswith("\n› ") and "shop, ветка main" in one.said
    one.line("Почини")
    one.answer("send", CHAT)
    one.chat()
    one.chat(messages=[CHAT["messages"][0], answer(step("read_file", args={"path": "cart.py"}), "Скидка", complete=False)])
    one.chat(status="idle", messages=[CHAT["messages"][0], answer(step("read_file", args={"path": "cart.py"}), "Скидка бралась дважды.")])
    assert one.said.count("Почини") == 1 and one.said.split("› Почини\n")[1] == "· Агент работает. Ctrl+C остановит его\n\n● Прочитан cart.py\n\nСкидка бралась дважды.\n\nГотово, 4 с, 210 токенов\n\n› "
    assert "\x1b" not in one.said and "\r" not in one.said
    one.talk.heard("end", "eof")
    one.talk.end()
    assert one.said.endswith("\nВернуться: workroom continue\n") and "\x1b" not in one.said


def test_a_question_is_answered_by_its_digit(plain):
    one = plain()
    one.line("Почини")
    one.answer("send", CHAT)
    one.chat(status="waiting", question=COMMAND)
    card = one.said.split("Агент просит разрешение")[1]
    assert "npm publish" in card and "  1  Разрешить" in card and "  4  Отклонить с пояснением" in card and "Напиши 1, 2, 3 или 4 и нажми Enter" in card and "PgUp" not in card and "─" not in card
    one.line("")
    one.line("да")
    assert one.wanted("answer") == [] and "Сначала ответь на вопрос" in one.said
    one.line("1")
    assert one.said.count("  1  Разрешить") == 1 and one.said.count("Напиши 1, 2, 3 или 4") == 3  # the card whole once, the way to answer each time
    assert one.wanted("answer") == [{"id": "c", "question_id": "q", "value": "y"}]
    one.chat()
    assert one.wanted("send")[-1]["text"] == "да"  # what was written instead of an answer goes after it


def test_an_answer_in_words(plain):
    one = plain()
    one.line("Почини")
    one.answer("send", CHAT)
    one.chat(status="waiting", question={**ASKED, "options": None})
    assert "Напиши ответ и нажми Enter" in one.said
    one.line("в месяце 2")
    assert one.wanted("answer")[-1]["value"] == "в месяце 2"
    one.chat(status="waiting", question={**ASKED, "id": "q2"})
    one.line("3")
    one.line("как удобнее")
    assert one.wanted("answer")[-1] == {"id": "c", "question_id": "q2", "value": "как удобнее"}


def test_ctrl_c_stops_and_then_leaves(plain):
    one = plain()
    one.line("Почини")
    one.answer("send", CHAT)
    one.chat()
    one.press("\x03")
    assert one.wanted("cancel") == [{"id": "c"}] and one.said.count("Агент работает") == 1
    one.chat(status="idle", messages=[CHAT["messages"][0], answer("Ско", cancelled=True)])
    one.press("\x03")
    assert one.talk.over


def test_it_is_asked_for_by_its_name():
    assert read(["--plain", "почини"])["plain"] and read(["почини"])["plain"] is False
