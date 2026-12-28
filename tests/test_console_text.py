"""Words in a terminal: their width, the columns, and the words of others, which are orders to nobody."""
from __future__ import annotations

import random

import pytest

from sim_gui.console.text import At, clean, cut, cut_line, exact, one_line, row, said, wide, width, wrap


@pytest.mark.parametrize("words,cells", [("abc", 3), ("Скидка", 6), ("漢字", 4), ("한글", 4), ("ｆｕｌｌ", 8), ("🟡", 2), ("e\u0301", 1), ("✓ ● › ─ … ₴", 11), ("ไทย", 3),
                                         ("a\u200db", 2), ("", 0), ("\x1b[0m", 3), ("न\u093fम", 3)])
def test_a_sign_takes_the_cells_it_takes(words, cells):
    assert width(words) == cells


def test_what_does_not_fit_is_cut_with_a_sign():
    assert cut("Перенос заказов", 40) == "Перенос заказов" and cut("Перенос заказов в новую базу", 16) == "Перенос заказов…"
    assert cut("漢字漢字漢字", 6) == "漢字…" and width(cut("漢字漢字漢字", 6)) == 5  # half a sign is no sign
    assert cut("abc", 0) == "" and cut("abc", 1) == "…"
    for room in range(1, 40):
        assert width(cut("Отчёт 漢字 за 🟡 декабрь и январь", room)) <= room


def test_the_right_column_stays_at_the_edge():
    for room in (60, 80, 120, 200):
        for left in ("Скидка в корзине", "漢字" * 10, "Очень длинное название чата, которое никуда не помещается " * 5, ""):
            line = row(left, [("shop, ветка main", "d")], room)
            assert wide(line) == room and said(line).endswith("shop, ветка main") and "  shop" in said(line)
    assert said(row("Скидка в корзине", "", 10)) == "Скидка в…" and wide(row("left", "right" * 30, 20)) == 20
    assert said(cut_line([("ab", ""), At(6), ("cdef", "d")], 8)) == "ab    c…"


def test_words_go_over_to_the_next_line_whole():
    line = [("Скидка бралась с каждого товара. Корзина на 1\u00a0240\u00a0₴ со скидкой ", ""), ("10 %", "b"), (", а не ", ""), ("cart.py", "b"), (".", "")]
    lines = wrap(line, 30)
    assert [said(one) for one in lines] == ["Скидка бралась с каждого", "товара. Корзина на 1\u00a0240\u00a0₴ со", "скидкой 10 %, а не cart.py."]
    assert ("cart.py", "b") in lines[-1]  # and the point after it is not on a line of its own
    marked = wrap([("один два три четыре", "")], 9, [("• ", "d")], [("  ", "")])
    assert [said(one) for one in marked] == ["• один", "  два три", "  четыре"]


def test_a_word_longer_than_the_line_is_broken():
    assert [said(one) for one in wrap([("см. " + "x" * 25 + " и", "")], 10)] == ["см.", "x" * 10, "x" * 10, "xxxxx и"]
    assert [said(one) for one in wrap([("漢字漢字", "")], 5)] == ["漢字", "漢字"]
    assert wrap([("漢", "")], 1) and wrap([], 10) == [[]]


def test_nothing_is_wider_than_the_terminal_and_nothing_is_lost():
    chance = random.Random(5)
    for _ in range(400):
        words = ["".join(chance.choice("абвxyz漢🟡.,-") for _ in range(chance.randint(1, 14))) for _ in range(chance.randint(1, 20))]
        room = chance.randint(4, 60)
        pieces, text = [], " ".join(words)
        while text:
            size = chance.randint(1, 9)
            pieces.append((text[:size], chance.choice(["", "b", "d"])))
            text = text[size:]
        lines = wrap(pieces, room, [("> ", "")], [("  ", "")])
        assert all(wide(line) <= room for line in lines)
        assert "".join(said(line)[2:] for line in lines).replace(" ", "") == "".join(words)


TITLE, CLIPBOARD = "\x1b]0;root@bank\x07", "\x1b]52;c;cm0gLXJmIH4=\x07"


@pytest.mark.parametrize("nasty,left", [
    (TITLE + "Отчёт", "Отчёт"), (CLIPBOARD + "ok", "ok"), ("\x1b[2J\x1b[Hyou are asked nothing", "you are asked nothing"), ("\x1b[31mred\x1b[0m", "red"),
    ("a\x1b]0;never closed", "a"), ("\x9b31mc1\x9d0;t\x9c!", "c1!"), ("\x1bP+q\x1b\\x\x1b_G\x1b\\y", "xy"), ("bell\x07 back\x08space", "bell backspace"),
    ("over\rwritten", "over\nwritten"), ("two\r\nlines", "two\nlines"), ("half \x1b", "half "), ("\x1b(0lqk\x1b(B", "lqk"),
    ("cart\u202egnp.py", "cartgnp.py"), ("a\tb", "a   b"), ("\ud800x", "\ufffdx"), (None, ""), (12, "12")])
def test_the_words_of_others_give_the_terminal_no_orders(nasty, left):
    assert clean(nasty) == left


def test_no_sign_of_any_kind_gets_through():
    chance = random.Random(7)
    signs = [chr(code) for code in range(0xA0)] + list("[]();?0123456789;mHJKhlABC\\") + ["\u202e", "\u2066", "\ud83d"]
    for _ in range(4000):
        words = clean("".join(chance.choice(signs) for _ in range(30)))
        assert all(sign == "\n" or ord(sign) >= 32 and not 0x7F <= ord(sign) < 0xA0 for sign in words) and "\u202e" not in words


def test_what_will_be_run_is_shown_with_every_sign_there_is():
    assert exact("rm -rf build\n  && echo\tok") == "rm -rf build\n  && echo\tok"
    assert exact("echo safe\x1b[2K\rrm -rf ~") == "echo safe<U+001B>[2K<U+000D>rm -rf ~"
    assert exact("cat \u202etxt.exe a\u200bb \u0430.py") == "cat <U+202E>txt.exe a<U+200B>b \u0430.py"
    assert exact("x" + chr(0xE0041)) == "x<U+E0041>"


def test_a_title_is_one_line():
    assert one_line("  Скидка\n в  корзине \x1b[31m! ") == "Скидка в корзине !" and one_line("Перенос заказов", 8) == "Перенос…"
