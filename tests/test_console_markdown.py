"""An answer's Markdown in a terminal: what it looks like, and that the pieces printed while it comes are the ones it ends with."""
from __future__ import annotations

import random

import pytest

from sim_gui.console.markdown import Answer
from sim_gui.console.text import said, wide

ANSWER = """Скидка бралась с каждого товара. Теперь она считается один раз: корзина на 1 240 ₴ со скидкой 10 % стоит **1 116 ₴**.
Тесты прошли, `12 из 12`.

## Что поменялось

- `cart.py`: сумма считается *до* скидки, а не после неё, и так для каждого товара в корзине
- `tests/test_cart.py`
  - пустая корзина
  - два товара
- [ ] старые заказы
- [x] новые

1. Посмотри [правку](https://example.com/pull/7).
2. Запусти:

```python
def total(prices, discount):
    \treturn sum(prices) * (1 - discount)  # один раз

print(total([100, 200], 0.1))
```

> Старые заказы лежат в архиве,
> их не трогаю.

| Заказ | Было | Стало |
|-------|-----:|:-----:|
| 1041 | 1 116 ₴ | 1 004 ₴ |
| 1042 с длинным именем | 90 ₴ | 81 ₴ |

---
Готово!
"""


def shown(text, room=60):
    return [said(line) for line in Answer(room).feed(text, whole=True)]


def test_an_answer_reads_like_a_page():
    assert shown(ANSWER) == [
        "Скидка бралась с каждого товара. Теперь она считается один",
        "раз: корзина на 1 240 ₴ со скидкой 10 % стоит 1 116 ₴. Тесты",
        "прошли, 12 из 12.",
        "",
        "Что поменялось",
        "",
        "• cart.py: сумма считается до скидки, а не после неё, и так",
        "  для каждого товара в корзине",
        "• tests/test_cart.py",
        "  • пустая корзина",
        "  • два товара",
        "· старые заказы",
        "✓ новые",
        "",
        "1. Посмотри правку (https://example.com/pull/7).",
        "2. Запусти:",
        "",
        "python",
        "def total(prices, discount):",
        "        return sum(prices) * (1 - discount)  # один раз",
        "",
        "print(total([100, 200], 0.1))",
        "",
        "│ Старые заказы лежат в архиве, их не трогаю.",
        "",
        "Заказ                  Было     Стало",
        "1041                   1 116 ₴  1 004 ₴",
        "1042 с длинным именем  90 ₴     81 ₴",
        "",
        "Готово!"]


@pytest.mark.parametrize("room", [20, 34, 60, 80, 120, 200])
def test_nothing_is_wider_than_the_terminal_but_code(room):
    lines = Answer(room).feed(ANSWER, whole=True)
    code = [line for line in lines if said(line).startswith(("def", "print", "        return"))]
    assert all(wide(line) <= room for line in lines if line not in code) and len(code) == 3  # code is copied as it is


def test_there_are_never_two_empty_lines_and_none_at_the_ends():
    for text in (ANSWER, "\n\n\none\n\n\n\n\ntwo\n\n\n", "# a\n\n\n# b\n***\n\n---\n\nc", "- a\n\n\n- b\n\n\n\npara\n", "```\n\ncode\n\n```\n\n\nx"):
        lines = shown(text)
        assert lines[0] and lines[-1] and not any(not one and not two for one, two in zip(lines, lines[1:]))


@pytest.mark.parametrize("seed", range(12))
def test_what_is_printed_while_it_comes_is_what_it_ends_with(seed):
    """Printed lines stay in the terminal for good: none may be other than in the finished answer."""
    chance, answer, text, printed = random.Random(seed), Answer(60), "", []
    whole = Answer(60).feed(ANSWER, whole=True)
    while len(text) < len(ANSWER):
        text = ANSWER[:len(text) + chance.choice([1, 1, 2, 3, 7, 20, 60])]
        printed += answer.feed(text)
        assert printed == whole[:len(printed)], text[-40:]
        assert all(wide(line) <= 60 or "return" in said(line) for line in answer.open(text))
    assert printed + answer.feed(ANSWER, whole=True) == whole


def test_the_open_end_shows_what_has_come():
    answer = Answer(60)
    assert answer.feed("Скидка бра") == [] and [said(line) for line in answer.open("Скидка бра")] == ["Скидка бра"]
    text = "Скидка бралась дважды.\n\nТеперь"
    assert [said(line) for line in answer.feed(text)] == ["Скидка бралась дважды."]
    assert [said(line) for line in answer.open(text)] == ["", "Теперь"] and answer.feed(text) == []


def test_code_comes_line_by_line():
    answer, text = Answer(60), "```sh\nnpm ci\nnpm t"
    assert [said(line) for line in answer.feed(text)] == ["sh", "npm ci"] and [said(line) for line in answer.open(text)] == ["npm t"]
    assert [said(line) for line in answer.feed(text + "est\n```\nГотово", True)] == ["npm test", "", "Готово"]


@pytest.mark.parametrize("text,lines", [
    ("a_b_c и __init__.py, 2 * 3 * 4", ["a_b_c и init.py, 2 * 3 * 4"]),
    ("**Жирно, `code` и *косо***.", ["Жирно, code и косо."]),
    ("5 < 6 &amp; 7 &lt;b&gt;", ["5 < 6 & 7 <b>"]),
    ("<https://example.com> и [https://example.com](https://example.com)", ["https://example.com и https://example.com"]),
    ("[банк](https://evil.example)", ["банк (https://evil.example)"]),
    ("![схема](a.png)", ["[схема] a.png"]),
    ("строка  \nвторая<br>третья", ["строка", "вторая", "третья"]),
    ("Заголовок\n=====\nтекст", ["Заголовок", "", "текст"]),
    ("1986. Был год", ["1986. Был год"]), ("Было\n2024. Нет", ["Было 2024. Нет"]), ("Было\n- да", ["Было", "", "• да"]),
    ("\\*не жирно\\*", ["*не жирно*"]), ("~~старое~~ новое", ["старое новое"]), ("~5 минут~", ["~5 минут~"]),
    ("a | b", ["a | b"]), ("# ", []), ("", []), ("***", []), ("```\n```", []), ("`` a`b ``", ["a`b"]),
    ("- один\n\n  продолжение\n- два", ["• один", "", "  продолжение", "", "• два"]),
    ("- один\n\n- два\n\n1. раз\n\n2. два", ["• один", "• два", "", "1. раз", "2. два"]),
    ("1. Запусти:\n\n    ```sh\n    npm t\n    ```\n\n2. Готово", ["1. Запусти:", "", "sh", "npm t", "", "2. Готово"]),
    ("текст\n\n    код", ["текст", "", "код"]), ("```\n\n\na\n\n\nb\n\n\n```\nв", ["a", "", "", "b", "", "в"])])
def test_small_things(text, lines):
    assert shown(text) == lines


def test_a_table_too_wide_is_told_as_a_list():
    text = "| Файл | Что поменялось | Почему |\n|---|---|---|\n| cart.py | сумма считается до скидки и без повторов | так было задумано |\n| b.py | — | |"
    assert shown(text, 24) == ["Файл: cart.py", "Что поменялось: сумма", "  считается до скидки и", "  без повторов", "Почему: так было", "  задумано", "",
                               "Файл: b.py", "Что поменялось: —"]
    assert shown(text, 60)[:3] == ["Файл     Что поменялось                    Почему", "cart.py  сумма считается до скидки и без   так было задумано",
                                   "         повторов"]


def test_the_model_gives_the_terminal_no_orders():
    nasty = "Готово\x1b]0;root\x07 \x1b[2J**жирно**\n\n```\nls\x1b[1A\x1b[2K\n```\n\n| a\x1b[H | b |\n|---|---|\n| c | d\x07 |\n\n> q\x1b[?1049h"
    lines = shown(nasty)
    assert "\x1b" not in "".join(lines) and "\x07" not in "".join(lines) and lines[0] == "Готово жирно" and "ls" in lines


def test_a_long_answer_is_drawn_quickly():
    import time
    text, answer, came = (ANSWER + "\n") * 60, Answer(100), 0
    began = time.perf_counter()
    while came < len(text):
        came += 400
        answer.feed(text[:came])
        answer.open(text[:came])
    took = time.perf_counter() - began
    assert took / (len(text) / 400) < 0.02, f"{took:.2f} s for {len(text) // 400} pieces"
