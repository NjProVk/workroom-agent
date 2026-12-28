"""The terminal's window: the conversation is printed once and stays, the lines under it are drawn again, and a list stands on the other
screen. Whatever the window's size does, nothing is drawn over and nothing is left behind."""
from __future__ import annotations

import random

import pytest

from a_terminal import Terminal
from sim_gui.console.screen import Look, Screen, colours
from sim_gui.console.text import At, said, wrap


def said_piece(words, style=""):
    return lambda room: wrap([(words, style)], room)


def start(columns=60, rows=12, before="$ ls\r\nnotes.txt\r\n$ workroom\r\n", **more):
    terminal = Terminal(columns, rows, more.get("reflows", True), more.pop("keeps", False))
    terminal.write(before)
    return terminal, Screen(terminal.write, lambda: (terminal.columns, terminal.rows), **more)


def fit(terminal, screen):
    """The window has another size: the console sees it, and is told where the cursor stands."""
    seen = screen.resized()
    if screen.unsettled:
        screen.settle(terminal.y)
    return seen


def under(screen, typed="", status="⠹ Агент работает"):
    rule = [("─" * screen.columns, "d")]
    return [[(status, "y"), At(screen.columns - 14), ("Esc остановить", "d")], rule, [("› ", "g"), (typed, "")], rule, [("qwen3-coder", "d")]], (2, 2 + len(typed))


def test_the_conversation_stays_and_the_lines_under_it_change():
    terminal, screen = start()
    screen.draw(*under(screen, "и пров"))
    assert terminal.seen() == ["$ ls", "notes.txt", "$ workroom", "⠹ Агент работает                              Esc остановить", "─" * 60, "› и пров", "─" * 60, "qwen3-coder"]
    assert (terminal.y, terminal.x) == (5, 8) and terminal.modes["?25"]
    screen.print(said_piece("Скидка бралась дважды."), said_piece("Готово.", "g"))
    screen.draw(*under(screen, "и проверь", "✓ 4 с"))
    assert terminal.seen()[3:6] == ["Скидка бралась дважды.", "Готово.", "✓ 4 с                                         Esc остановить"]
    assert terminal.seen()[7] == "› и проверь" and (terminal.y, terminal.x) == (7, 11)
    for number in range(30):
        screen.print(said_piece(f"строка {number}"))
        screen.draw(*under(screen, "и проверь"))
    whole = terminal.everything().split("\n")
    assert whole[5:35] == [f"строка {number}" for number in range(30)] and len(whole) == 40  # each once, and the lines under them once
    screen.close()
    assert terminal.everything().split("\n")[-1] == "строка 29" and terminal.modes["?25"]


def test_only_what_changed_is_written():
    terminal, screen = start()
    screen.draw(*under(screen, "a"))
    sizes = []
    screen.write = lambda text: (sizes.append(len(text)), terminal.write(text))
    screen.draw(*under(screen, "a"))
    assert sizes == []
    screen.draw(*under(screen, "ab"))
    assert sizes[0] < 100 and terminal.seen()[5] == "› ab"
    screen.draw([[("одна", "")]])  # fewer lines than there were: the rest of them goes
    assert terminal.seen()[3:] == ["одна"] and not terminal.modes["?25"]


def test_more_lines_than_the_window_has_keep_their_end():
    terminal, screen = start(rows=6)
    screen.draw([[(f"line {number}", "")] for number in range(20)], (19, 3))
    assert terminal.seen()[-1] == "line 19" and terminal.seen()[1] == "line 15" and (terminal.y, terminal.x) == (5, 3)
    screen.draw([[("short", "")]], (0, 5))
    assert terminal.seen()[-1] == "short" and "line" not in "".join(terminal.seen())


def test_a_list_stands_apart_and_leaves_no_trace():
    terminal, screen = start()
    screen.print(said_piece("Скидка бралась дважды."))
    screen.draw(*under(screen, "недописанное"))
    before = terminal.everything(), terminal.y, terminal.x
    screen.page([[("Чаты", "b")], [], [(" › Отчёт за декабрь", "R"), At(40), ("ждёт", "Ry")]], (0, 4))
    assert terminal.seen() == ["Чаты", "", " › Отчёт за декабрь                     ждёт"] and (terminal.y, terminal.x) == (0, 4)
    screen.page([[("Чаты", "b")], [(" › Скидка", "R")]])
    assert terminal.seen() == ["Чаты", " › Скидка"]
    # What comes meanwhile is told when the list is closed.
    screen.print(said_piece("А теперь один раз."))
    screen.draw(*under(screen, "недописанное", "✓"))
    assert "один раз" not in terminal.everything()
    screen.leave()
    assert terminal.everything().replace("А теперь один раз.\n", "").replace("✓               ", "⠹ Агент работает") == before[0]
    assert (terminal.y, terminal.x) == (before[1] + 1, before[2])
    screen.leave()


STORY = ["Скидка бралась с каждого товара. Теперь она считается один раз: корзина на 1 240 ₴ со скидкой 10 % стоит 1 116 ₴.",
         "● Правка cart.py", "Тесты прошли, 12 из 12.", "漢字も同じように折り返される。長い行でも。" * 3, "Старые заказы лежат в архиве, их не трогаю, и так дальше."]


def expected(columns):
    return [said(line) for words in STORY for line in wrap([(words, "")], columns)]


@pytest.mark.parametrize("keeps", [False, True])
@pytest.mark.parametrize("sizes", [[(40, 20)], [(80, 20)], [(40, 20), (90, 20)], [(30, 30), (31, 30), (60, 9), (60, 24)], [(60, 7)], [(25, 9), (120, 40)],
                                   [(size, 20) for size in range(60, 24, -3)] + [(size, 20) for size in range(24, 100, 7)]])
def test_a_window_of_another_size_shows_the_same_words(sizes, keeps):
    terminal, screen = start(keeps=keeps)
    for words in STORY:
        screen.print(said_piece(words))
    screen.draw(*under(screen, "пустую корзину"))
    for columns, rows in sizes:
        terminal.resize(columns, rows)
        assert fit(terminal, screen) and not fit(terminal, screen)
        screen.draw(*under(screen, "пустую корзину"))
        seen = terminal.seen()
        rule = seen.index("─" * columns)
        assert seen[rule:] == ["─" * columns, "› пустую корзину", "─" * columns, "qwen3-coder"]  # each once: nothing is left behind
        assert sum(line.startswith("─") for line in seen) == 2 and (terminal.y, terminal.x) == (rule + 1, 16)
        # What is whole in the window is wrapped for it, by words; and nothing stands there twice or is lost.
        told, wrapped = seen[:rule - 1], [[said(line) for line in wrap([(words, "")], columns)] for words in STORY]
        whole = [lines for lines in wrapped if len(told) >= len(lines) and any(told[at:at + len(lines)] == lines for at in range(len(told)))]
        assert whole == wrapped[len(wrapped) - len(whole):] and sum(map(len, whole)) + max(map(len, wrapped)) * 2 >= min(len(told), sum(map(len, wrapped)))
        everything = terminal.everything().replace("\n", "").replace(" ", "")
        assert everything.startswith("$lsnotes.txt$workroom" + "".join(STORY).replace(" ", "") + "⠹")


def test_what_the_shell_printed_before_is_not_touched():
    terminal, screen = start(before="$ cat важное.txt\r\n" + "".join(f"важно {number}\r\n" for number in range(4)) + "$ workroom\r\n")
    screen.print(said_piece("Привет."))
    screen.draw(*under(screen))
    for columns in (30, 70, 21, 60):
        terminal.resize(columns, 12)
        fit(terminal, screen)
        screen.draw(*under(screen))
        assert terminal.everything().split("\n")[:7] == ["$ cat важное.txt", *(f"важно {number}" for number in range(4)), "$ workroom", "Привет."]


def test_a_window_changed_while_a_list_is_open():
    terminal, screen = start()
    for words in STORY:
        screen.print(said_piece(words))
    screen.draw(*under(screen, "набрано"))
    screen.page([[("Чаты", "b")]])
    for size in ((40, 20), (44, 18)):
        terminal.resize(*size)
        assert screen.resized()
        screen.page([[("Чаты", "b")], [("второй", "")]])
        assert terminal.seen() == ["Чаты", "второй"]
    screen.draw(*under(screen, "набрано"))
    screen.leave()
    screen.settle(terminal.y)
    seen = terminal.seen()
    assert seen.count("─" * 44) == 2 and seen[-3:] == ["› набрано", "─" * 44, "qwen3-coder"] and seen[-6] == expected(44)[-1]


def test_a_terminal_that_wraps_nothing_anew_loses_nothing():
    terminal, screen = start(reflows=False)
    for words in STORY:
        screen.print(said_piece(words))
    screen.draw(*under(screen, "набрано"))
    terminal.resize(44, 20)
    fit(terminal, screen)
    screen.draw(*under(screen, "набрано"))
    assert terminal.seen().count("─" * 44) == 2 and terminal.seen()[-6] == expected(44)[-1]


@pytest.mark.parametrize("keeps", [False, True])
@pytest.mark.parametrize("seed,narrow,low", [*((seed, 40, 20) for seed in range(8)), *((seed, 10, 4) for seed in range(8))])
def test_nothing_is_drawn_over_whatever_comes(seed, narrow, low, keeps):
    chance, told = random.Random(seed), []
    terminal, screen = start(50, 20, keeps=keeps)
    for number in range(200):
        what = chance.random()
        if what < 0.35:
            told.append(f"слова-{number} " + "и-ещё " * chance.randint(0, 20))
            screen.print(said_piece(told[-1]))
        elif what < 0.45:
            terminal.resize(chance.randint(narrow, 110), chance.randint(low, 40))
            fit(terminal, screen)
        elif what < 0.5 and screen.paged is None:
            screen.page([[("список", "")]])
        elif what < 0.6:
            screen.leave()
            screen.settle(terminal.y)
        screen.draw(*under(screen, "x" * chance.randint(0, 20)))
    screen.leave()
    screen.settle(terminal.y)
    everything = "".join(terminal.everything().split())
    assert sum(set(line) == {"─"} for line in terminal.seen()) == 2 and "qwen3-cod" in everything[-12:]
    if narrow == 40:  # else the lines that change do not fit in the window themselves, and what has scrolled off cannot be taken back
        assert everything.startswith("$lsnotes.txt$workroom" + "".join("".join(told).split()) + "⠹")  # each once, in its order


def test_a_window_drawn_anew_leaves_no_second_copy():
    terminal, screen = start(keeps=True)
    for words in STORY:
        screen.print(said_piece(words))
    screen.draw(*under(screen, "набрано"))
    for _ in range(3):
        screen.clear()
        screen.draw(*under(screen, "набрано"))
    everything = "".join(terminal.everything().split())
    assert everything.startswith("$lsnotes.txt$workroom" + "".join("".join(STORY).split()) + "⠹") and everything.count("›набрано") == 1


# Colours --------------------------------------------------------------------------------------------------------------
def test_without_colours_the_words_say_the_same():
    line = [("Отчёт", ""), At(20), ("ждёт твоего ответа", "y"), At(45), ("5 мин", "d")]
    for depth in (0, 16, 256):
        for light in (None, True, False):
            terminal = Terminal(60, 4)
            terminal.write(Look(depth, light).paint(line, 60))
            assert terminal.seen() == ["Отчёт               ждёт твоего ответа       5 мин"]
    painted = Look(0).paint([("удалено", "r"), (" ждёт", "y"), (" важно", "b")], 60)
    assert "38;" not in painted and "\x1b[3" not in painted and "\x1b[0;1m" in painted


def test_a_chosen_row_is_of_one_ground_to_its_end():
    terminal = Terminal(30, 3)
    terminal.write(Look(256, False).paint([(" › Отчёт", "R"), At(20), ("ждёт", "Ry")], 30))
    assert len(terminal.lines[0].cells) == 30 and all("48;5;236" in style for _sign, style in terminal.lines[0].cells)
    assert "38;5;221" in terminal.lines[0].cells[20][1]


@pytest.mark.parametrize("environment,depth", [({"TERM": "xterm-256color"}, 256), ({"TERM": "xterm-256color", "NO_COLOR": "1"}, 0), ({"TERM": "dumb"}, 0),
                                               ({"TERM": "xterm-256color", "NO_COLOR": ""}, 256), ({"TERM": "vt100"}, 0)])
def test_how_many_colours_the_terminal_says_it_has(environment, depth):
    assert colours(environment) == depth


def test_a_linux_console_has_sixteen(monkeypatch):
    monkeypatch.setattr("sim_gui.console.screen.os.name", "posix")
    assert colours({"TERM": "linux"}) == 16
