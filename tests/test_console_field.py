"""The field a message is written in: what each key does to the words, and where the cursor stands on the screen."""
from __future__ import annotations

import pytest

from sim_gui.console.field import Field
from sim_gui.console.keys import Key
from sim_gui.console.text import said, wide


def press(field, *keys, room=40):
    out = None
    for key in keys:
        out = field.press(key if isinstance(key, Key) else Key("text", key[1:]) if key.startswith("=") else Key(key), room)
    return out


def written(words, *keys, room=40):
    """The field after these words were typed and these keys pressed: | is the cursor."""
    field = Field()
    press(field, Key("text", words), *keys, room=room)
    return field.text[:field.at] + "|" + field.text[field.at:]


@pytest.mark.parametrize("keys, after", [
    ([], "проверь пустую корзину|"),
    (["left", "left"], "проверь пустую корзи|ну"),
    (["ctrl-left"], "проверь пустую |корзину"), (["alt-b", "alt-left"], "проверь |пустую корзину"),
    (["home"], "|проверь пустую корзину"), (["ctrl-a", "ctrl-right"], "проверь| пустую корзину"), (["ctrl-a", "alt-f", "alt-right"], "проверь пустую| корзину"),
    (["ctrl-a", "ctrl-e"], "проверь пустую корзину|"), (["ctrl-a", "end"], "проверь пустую корзину|"),
    (["backspace"], "проверь пустую корзин|"), (["ctrl-a", "delete"], "|роверь пустую корзину"), (["ctrl-a", "ctrl-d"], "|роверь пустую корзину"),
    (["ctrl-w"], "проверь пустую |"), (["ctrl-backspace"], "проверь пустую |"), (["alt-backspace", "alt-backspace"], "проверь |"),
    (["ctrl-a", "alt-d"], "| пустую корзину"), (["ctrl-left", "ctrl-delete"], "проверь пустую |"),
    (["ctrl-left", "ctrl-u"], "|корзину"), (["ctrl-left", "ctrl-k"], "проверь пустую |"), (["ctrl-left", "ctrl-k", "ctrl-a", "ctrl-y"], "корзину|проверь пустую "),
    (["ctrl-w", "ctrl-_"], "проверь пустую корзину|"), (["ctrl-w", "ctrl-w", "undo", "undo"], "проверь пустую корзину|"),
    (["alt-enter", "=и"], "проверь пустую корзину\nи|"), (["shift-enter", "=и"], "проверь пустую корзину\nи|"), (["=\\", "enter", "=и"], "проверь пустую корзину\nи|"),
    ([Key("paste", "\nраз\nдва")], "проверь пустую корзину\nраз\nдва|"),
])
def test_what_a_key_does(keys, after):
    assert written("проверь пустую корзину", *keys) == after


def test_enter_sends_and_a_paste_never_does():
    field = Field()
    assert press(field, "=раз") == "typed"
    assert press(field, Key("paste", "два\nтри\n")) == "typed" and field.text == "раздва\nтри\n"
    assert press(field, "enter") == "send" and press(field, "ctrl-enter") == "send"
    assert press(field, "f5") is None and press(field, "tab") is None and press(field, "esc") is None


def test_words_are_undone_together_and_pastes_apart():
    field = Field()
    press(field, "=п", "=р", "=и", "=в", "=е", "=т", "= ", "=м", "=и", "=р", Key("paste", " и ещё"))
    press(field, "undo")
    assert field.text == "привет мир"
    press(field, "undo")
    assert field.text == "привет "
    press(field, "undo")
    assert field.text == ""
    assert press(field, "undo") == "typed" and field.text == ""
    press(field, "redo", "redo", "redo")
    assert field.text == "привет мир и ещё"


def test_the_messages_from_before_come_back_and_the_draft_is_not_lost():
    field = Field()
    field.past = ["первое", "второе"]
    press(field, "=черновик", "up")
    assert field.text == "второе"
    press(field, "up", "up")
    assert field.text == "первое"
    press(field, "down", "down")
    assert field.text == "черновик" and field.at == len("черновик")
    press(field, "down")
    assert field.text == "черновик"
    press(field, "up", "=!", "up")  # changed, it is what is being written now
    assert field.text == "второе"
    press(field, "down")
    assert field.text == "второе!"


def test_up_and_down_go_over_the_lines_first():
    field = Field()
    field.past = ["раньше"]
    press(field, Key("paste", "первая строка\nвторая\nтретья строка"))
    press(field, "up")
    assert field.text[:field.at] == "первая строка\nвторая"
    press(field, "up")  # to the column it had, not the end of the short line
    assert field.text[:field.at] == "первая строка"
    press(field, "up")
    assert field.text == "раньше"
    press(field, "down")
    assert field.text.startswith("первая строка")


def shown(field, room, most=8):
    lines, cursor, above, below = field.draw(room, most)
    return [said(line) for line in lines], cursor, above, below


def test_the_words_go_over_to_the_next_line_whole():
    field = Field()
    press(field, "=проверь пустую корзину и старые заказы", room=17)
    lines, cursor, above, below = shown(field, 17)
    assert lines == ["проверь пустую ", "корзину и старые ", "заказы"] and cursor == (2, 6) and (above, below) == (0, 0)
    field.at = len("проверь пустую ")
    assert shown(field, 17)[1] == (1, 0)
    field.text, field.at = "а" * 40, 40
    lines, cursor, _above, _below = shown(field, 17)
    assert lines == ["а" * 17, "а" * 17, "а" * 6] and cursor == (2, 6)
    field.text, field.at = "а" * 17, 17
    assert shown(field, 17)[:2] == (["а" * 17], (0, 17))  # the cell after the last sign is kept for the cursor


@pytest.mark.parametrize("words", ["漢字漢字漢字漢字", "e\u0301e\u0301e\u0301e\u0301", "a\tb\tc", "\u0645\u0631\u062d\u0628\u0627", "👍👍👍👍👍", "👨\u200d👩\u200d👧 семья"])
def test_wide_and_joined_signs(words):
    field = Field()
    press(field, Key("text", words), room=7)
    for at in range(len(words) + 1):
        field.at = at
        lines, (row, column), _above, _below = field.draw(7, 20)
        assert all(wide(line) <= 7 or said(line).endswith(" ") for line in lines) and 0 <= column <= 7 and row < len(lines)
    field.at, steps = len(words), 0
    while field.at and steps < 50:
        press(field, "left", room=7)
        steps += 1
        assert field.at == 0 or words[field.at] not in "\u0301\u200d"
    press(field, "end", "backspace", room=7)
    assert not field.text.endswith(("\u0301", "\u200d")) or field.text.endswith("\u0301") and words.endswith("e\u0301")


def test_a_long_message_shows_the_lines_around_the_cursor_and_counts_the_others():
    field = Field()
    press(field, Key("paste", "\n".join(f"строка {n}" for n in range(30))))
    lines, cursor, above, below = shown(field, 40, 6)
    assert lines == [f"строка {n}" for n in range(24, 30)] and cursor == (5, 9) and (above, below) == (24, 0)
    press(field, *["up"] * 10)
    lines, cursor, above, below = shown(field, 40, 6)
    assert lines[cursor[0]] == "строка 19" and above + below == 24 and below


def test_what_is_pasted_gives_the_terminal_no_orders():
    field = Field()
    press(field, Key("paste", "\x1b[31mкрасный\x1b]0;x\x07\u202e\x00\ttab\r\nдва"))
    assert field.text == "красный\ttab\nдва"
    assert "\t" not in shown(field, 40)[0][0]
