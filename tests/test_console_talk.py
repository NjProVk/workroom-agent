"""The conversation in a terminal, from the keys that are pressed to what stands on the screen: the app is played by what it would send."""
from __future__ import annotations

import pytest

from a_desk import ASKED, CHAT, Desk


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
