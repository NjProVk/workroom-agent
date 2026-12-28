"""Ctrl+O: the whole conversation with every step opened, on the terminal's other screen."""
from __future__ import annotations

import pytest

from a_desk import CHAT, COMMAND, Desk, answer, step


@pytest.fixture
def desk(monkeypatch):
    return lambda **about: Desk(monkeypatch, **about)


STEPS = [step("read_file", args={"path": "cart.py"}, result="     1\tdef total():\n     2\t    return 1"),
         step("grep_search", args={"path": ".", "query": "discount", "output_mode": "content"}, result="Found 2 matching line(s) in 1 file(s):\ncart.py:3: discount"),
         step("run_command", args={"cmd_command": "npm test", "description": "тесты"}, result="$ npm test\n[cwd: .]\n\nok 1\n" + "x" * 130 + "\n\n[exit code: 0 | duration: 1.2s]"),
         step("delegate_task", args={"task": "Проверь цены.\nВсе до одной.", "name": "цены"}, result="Subagent цены (b212c79a6b7a) completed:\nВерно.\n\n[This subagent keeps its conversation: to ask it more …]"),
         step("mcp__github__create_issue", args={"title": "Скидка"}, result="created")]


def opened(desk, *blocks, **about):
    one = desk(**about)
    one.press("Почини", "\r")
    one.answer("send", CHAT)
    one.chat(status="idle", messages=[CHAT["messages"][0], answer(*blocks, "Готово всё.")])
    before = one.lines
    one.press("\x0f")
    return one, before


def test_every_step_is_whole_and_in_a_persons_words(desk):
    one, before = opened(desk, *STEPS, rows=60)
    text = "\n".join(one.lines)
    assert one.lines[0].startswith("Скидка") and one.lines[0].endswith("все шаги целиком")
    assert "● Прочитан cart.py" in text and "    1  def total():" in text and "● Поиск «discount»: 2 места" in text and "cart.py:3: discount" in text
    assert "  $ npm test" in text and "  ok 1" in text and text.count("x") >= 130  # a long line goes over, it is not cut
    assert "● Субагент «цены»" in text and "  Все до одной." in text and "  Верно." in text and "  title: Скидка" in text
    for word in ("Read file", "Grep search", "output_mode", "path:", "Subagent", "keeps its conversation", "exit code", "[cwd"):
        assert word not in text, word
    one.press("\x1b")
    one.wait(0.1)
    assert one.lines == before  # nothing of it is left


def test_it_is_leafed_through(desk):
    one, _before = opened(desk, step("run_command", args={"cmd_command": "seq 90"}, result="\n".join(f"строка {n}" for n in range(90))), rows=20)
    assert one.shows("строка 89") and not one.shows("строка 0")
    one.press("\x1b[H")
    assert one.shows("$ seq 90") and one.shows("строка 0") and one.shows("ниже ещё")
    one.press(" ")
    assert not one.shows("строка 0 ") and one.shows("строка 20")
    one.press("\x1b[F")
    assert one.shows("строка 89")


def test_what_led_to_a_question_is_seen_from_it(desk):
    one = desk()
    one.press("Почини", "\r")
    one.answer("send", CHAT)
    one.chat(status="waiting", question=COMMAND, messages=[CHAT["messages"][0], answer(STEPS[0], step("run_command", "running", args={"cmd_command": "npm publish"}), complete=False)])
    one.press("\x1b[5~")
    assert one.shows("● Прочитан cart.py") and one.shows("◐ npm publish") and not one.shows("1  Разрешить")
    one.press("q")
    assert one.shows("1  Разрешить")
    one.wait(2)
    one.press("1")
    assert one.wanted("answer")


def test_the_words_the_app_keeps_back_are_asked_for_when_they_are_seen(desk):
    held = {**step("run_command", args={"cmd_command": "npm test"}), "held": 120}
    one, _before = opened(desk, held)
    assert one.wanted("chat_step")[-1] == {"id": "c", "message_id": "a", "index": 0} and one.shows("…")
    one.answer("chat_step", {**STEPS[2]})
    assert one.shows("ok 1")
