"""The question in place of the message field: only a digit answers it, never what was being typed when it came."""
from __future__ import annotations

import json
import os

import pytest

from sim_gui import i18n
from sim_gui.console.asking import Asking, Hand, Pick
from sim_gui.console.keys import Key
from sim_gui.console.settings_page import RIGHTS_MEAN
from sim_gui.console.talk import RIGHTS_WORDS
from sim_gui.console.text import said, wide
from sim_gui.console.words import Words

RU = Words("ru")
OPTIONS = {"y": "Выполнить один раз", "n": "Отказать", "a": "Разрешить этот инструмент до конца сессии (с любыми аргументами)", "r": "Отказать и написать причину для агента"}


def command(line="python scripts/recount.py --from 2026-01-01 --dry-run \\\n  | tee /tmp/recount.txt", allow=("python scripts/recount.py *",), **more):
    return {"id": "q", "kind": "tool_confirm", "message": "…", "options": None,
            "call": {"name": "run_command", "args": {"cmd_command": line, "description": "посчитать старые заказы по новой формуле"}, "allow": list(allow), "deny": []},
            "view": {"title": "Подтверждение команды", "rows": [["$", line], ["Инструмент", "run_command"]], "notes": ["Выполнить команду в консоли (таймаут 120 сек)"], "options": dict(OPTIONS), "args": 0}, **more}


def words(asking, room=80, rows=30):
    lines, _cursor = asking.lines(room, rows)
    return [said(line) for line in lines]


def asked(question, now=100.0, wrote=(), **more):
    """wrote: when the keys of a message were pressed, up to the question."""
    hand = Hand()
    for moment in wrote:
        hand.wrote(moment)
    asking = Asking(RU, question, more.pop("folder", "/srv/shop"), now, hand, **more)
    asking.lines(80, 30)
    return asking


def typed(asking, words, now, gap=0.15):
    """Keys pressed one after another: (what went into the message, what was answered, when the last was pressed)."""
    kept, answered = "", []
    for sign in words:
        now += gap
        act = asking.press(Key("text", sign), now)
        if act and act[0] == "draft":
            for key in act[1]:
                kept += key.text
                asking.hand.wrote(now)
            asking.draft = kept
        elif act:
            answered.append(act)
    return kept, answered, now


def test_the_card_of_the_mock_up():
    assert words(asked(command())) == [
        "Агент просит разрешение                                        команда в консоли",
        "",
        "  Зачем: посчитать старые заказы по новой формуле",
        "",
        "  python scripts/recount.py --from 2026-01-01 --dry-run \\",
        "    | tee /tmp/recount.txt",
        "",
        "  Папка: /srv/shop. Команда показана целиком, 2 строки.",
        "",
        "  1  Разрешить",
        "  2  Разрешать такие до конца чата      python scripts/recount.py *",
        "  3  Отклонить",
        "  4  Отклонить с пояснением",
        "",
        "─" * 80,
        "нажми 1, 2, 3 или 4   PgUp что было до вопроса   Esc остановить агента"]


@pytest.mark.parametrize("digit, act", [("1", ("answer", "y")), ("2", ("allow_here",)), ("3", ("answer", "n")), ("4", ("answer", "r"))])
def test_each_digit_does_what_stands_beside_it(digit, act):
    assert asked(command()).press(Key("text", digit), 102.0) == act


def test_nothing_else_answers():
    asking = asked(command())
    for number, key in enumerate([Key("enter"), Key("ctrl-enter"), Key("space"), Key("tab"), Key("text", "y"), Key("text", "д"), Key("text", " "), Key("text", "5"), Key("text", "0"), Key("paste", "1")]):
        act = asking.press(key, 110.0 + 5 * number)
        assert act is None or act[0] == "draft", key


def test_what_was_being_typed_when_it_came_is_no_answer():
    """The user writes "и проверь 2 заказа" and the question comes in the middle of it."""
    asking = asked(command(), wrote=[99.6, 99.75, 99.9])
    kept, answered, now = typed(asking, "верь 2 заказа", 100.0)
    assert (kept, answered) == ("верь 2 заказа", [])
    assert asking.press(Key("enter"), now + 0.2) is None
    assert asking.press(Key("text", "1"), now + 0.5) == ("draft", [Key("text", "1")])  # still in the flow of typing
    assert asking.press(Key("text", "1"), now + 2.0) == ("answer", "y")                # a digit after a pause is meant


def test_a_message_begun_over_the_question_loses_no_word():
    asking = asked(command())
    kept, answered, now = typed(asking, "проверь 2", 104.0, gap=0.05)
    assert (kept, answered) == ("проверь 2", [])
    assert asking.press(Key("backspace"), now + 0.1) == ("draft", [Key("backspace")])
    assert asking.press(Key("paste", "10 заказов\n"), now + 9) == ("draft", [Key("paste", "10 заказов\n")])


def test_who_looks_for_every_letter_answers_nothing_by_a_digit_of_a_message():
    asking = asked(command(), wrote=[96.0, 97.1, 98.0, 99.2])
    kept, answered, now = typed(asking, "ь 2 дня", 99.2, gap=1.1)
    assert (kept, answered) == ("ь 2 дня", [])
    assert asking.press(Key("text", "1"), now + 3.1) == ("answer", "y")


def test_a_digit_that_answers_nothing_begins_the_words_after_it():
    asking = asked(command())
    kept, answered, _now = typed(asking, "2 заказа", 100.3)  # in its first second
    assert (kept, answered) == ("2 заказа", [])
    kept, answered, _now = typed(asked(command()), "9 заказов", 105.0)  # there is no ninth answer
    assert (kept, answered) == ("9 заказов", [])


def test_an_answer_is_given_once():
    asking = asked(command())
    assert asking.press(Key("text", "1"), 105.0) == ("answer", "y")
    assert asking.press(Key("text", "1"), 105.2) is None and asking.press(Key("text", "3"), 107.0) is None
    lines = words(asking)
    assert "  ✓  Разрешить" in lines and lines[-1] == "Ответ у агента"
    asking = asked({"id": "q", "kind": "text", "message": "Как считать?", "options": None})
    asking.press(Key("text", "по дате"), 105.0)
    assert asking.press(Key("enter"), 106.0) == ("answer", "по дате") and asking.press(Key("enter"), 106.1) is None
    assert asking.press(Key("text", "а ещё"), 106.5) == ("draft", [Key("text", "а ещё")])


def test_the_consoles_own_question_comes_over_a_message_too():
    done = []
    pick = Pick(RU, "Остановить?", "", [("Да", "", lambda: done.append("yes")), ("Нет", "", lambda: done.append("no"))], lambda: done.append("back"), 100.0, Hand())
    assert pick.press(Key("text", "1"), 100.4) is False and not done  # it came by itself, and nobody has read it yet
    assert pick.press(Key("text", " раз"), 100.6) == ("draft", [Key("text", "1"), Key("text", " раз")])
    assert pick.press(Key("text", "2"), 103.0) is True and done == ["no"]
    pick = Pick(RU, "Остановить?", "", [("Да", "", lambda: done.append("yes"))], lambda: done.append("back"))
    assert pick.press(Key("text", "1"), 100.0) is True and done == ["no", "yes"]  # to what the user has just pressed


@pytest.mark.parametrize("language", sorted(i18n.names()))
def test_what_stands_beside_an_answer_is_told_whole(language):
    t, notes = Words(language), list(RIGHTS_MEAN.values())
    pick = Pick(t, "?", "", [(t(word), t(note), None) for word, note in zip(RIGHTS_WORDS.values(), notes)])
    lines, _cursor = pick.lines(80, 26)
    assert all(squeezed([t(note)]) in squeezed(map(said, lines)) for note in notes) and all(wide(line) <= 80 for line in lines)
    low = [said(line) for line in pick.lines(80, 9)[0]]
    assert len(low) <= 8 and [line.split()[0] for line in low[-7:-3]] == ["1", "2", "3", "4"]  # in a low window each keeps to one line
    edit = {"id": "q", "kind": "tool_confirm", "message": "…", "call": {"name": "edit_file", "args": {"path": "cart.py"}},
            "view": {"title": "…", "rows": [["…", "cart.py"]], "notes": [], "options": dict(OPTIONS), "args": 0, "diff": ["@@ -1,1 +1,1 @@", "-a", "+b"]}}
    assert squeezed([t("askInProject")]) in squeezed(words(Asking(t, edit, "/srv/shop", 100.0, Hand())))


def squeezed(lines) -> str:
    return "".join("".join(lines).split())


def test_a_digit_in_its_first_second_is_not_taken_and_that_is_said():
    asking = asked(command())
    assert asking.press(Key("text", "1"), 100.4) is None  # nobody has read it by then
    assert said(asking.lines(80, 30, 100.5)[0][-1]) == "вопрос только что появился, нажми ещё раз"
    assert said(asking.lines(80, 30, 102.6)[0][-1]).startswith("нажми 1, 2, 3 или 4")
    assert asking.press(Key("text", "1"), 102.7) == ("answer", "y")
    asking = asked(command())
    asking.press(Key("text", "9"), 105.0)  # there is no such answer: the keys that work stand there as they did
    assert said(asking.lines(80, 30, 105.1)[0][-1]).startswith("нажми 1, 2, 3 или 4")


def test_two_digits_at_once_are_not_an_answer():
    assert asked(command()).press(Key("text", "11"), 105.0) is None


def test_a_line_no_pattern_can_hold_for_is_allowed_alone_and_says_so():
    question = command("python -c \"print('3 passed')\"", allow=())
    question["call"]["same"] = "=0f"
    lines = words(asked(question))
    assert "  2  Разрешать эту команду до конца чата" in lines and not any("любы" in line for line in lines)
    assert asked(question).press(Key("text", "2"), 105.0) == ("allow_here",)
    del question["call"]["same"]  # an engine that cannot do it: there is no such answer
    lines = words(asked(question))
    assert "  2  Отклонить" in lines and "  3  Отклонить с пояснением" in lines and "нажми 1, 2 или 3" in lines[-1]


@pytest.mark.parametrize("name, answer, act", [
    ("edit_file", "Разрешать любые правки файлов до конца чата", ("accept_edits",)), ("apply_patch", "Разрешать любые правки файлов до конца чата", ("accept_edits",)),
    ("create_directory", "Разрешать новые папки до конца чата", ("answer", "a")),
    ("mcp__github__create_issue", "Разрешать «github: create issue» с любыми данными до конца чата", ("answer", "a")),
    ("ssh_run_command", "", None), ("ssh_connect", "", None), ("mcp__shell__run", "", None)])
def test_the_words_of_the_lasting_answer_say_what_it_opens(name, answer, act):
    question = {"id": "q", "kind": "tool_confirm", "message": "…", "call": {"name": name, "args": {}}, "view": {"title": "…", "rows": [["x", "1"]], "notes": [], "options": dict(OPTIONS), "args": 1}}
    if name.startswith("mcp__"):
        server, tool = name.split("__")[1:]
        question["mcp"] = {"server": server, "tool": tool, "args": {}}
    if name == "mcp__shell__run":
        question["same_call"] = True  # its "a" would allow this very call alone
    lines, asking = words(asked(question)), asked(question)
    assert not any("такие" in line for line in lines)
    if answer:
        assert any(line.startswith(f"  2  {answer}") for line in lines) and asking.press(Key("text", "2"), 105.0) == act
    else:
        assert "  2  Отклонить" in lines


def test_an_address_of_the_own_network_is_what_its_card_allows():
    question = {"id": "q", "kind": "tool_confirm", "message": "…", "local_address": "192.168.1.5:8080", "call": {"name": "mcp__network__fetch", "args": {}}, "mcp": {"server": "network", "tool": "fetch", "args": {}},
                "view": {"title": "Адрес своей сети", "rows": [["Адрес", "192.168.1.5:8080"]], "notes": [], "options": dict(OPTIONS), "args": 0}}
    lines = words(asked(question))
    assert "  2  Разрешать адрес 192.168.1.5:8080 до конца чата" in lines and "  5  Всегда разрешать этот адрес" in lines


def test_the_words_the_engine_has_for_a_card_of_its_own_stay():
    question = {"id": "q", "kind": "machine", "message": "…", "call": {"name": "machine_run", "args": {}}, "view": {"title": "Команда на устройствах", "rows": [], "notes": ["…"], "options": {"a": "Разрешить тот же вызов на тех же устройствах в этом чате"}, "args": 0}}
    assert "  2  Разрешить тот же вызов на тех же устройствах в этом чате" in words(asked(question))


def test_a_space_turns_a_page_and_is_no_message():
    asking = asked(command("\n".join(f"print({n})" for n in range(60))))
    words(asking, 80, 24)
    assert asking.press(Key("text", " "), 105.0) is None
    assert "  print(0)" not in words(asking, 80, 24)


def test_a_long_command_is_scrolled_and_says_so():
    line = "\n".join(f"print({n})" for n in range(60))
    asking = asked(command(line))
    lines = words(asking, 80, 24)
    assert len(lines) <= 23 and "  print(0)" in lines and "  print(59)" not in lines
    assert any("из 60" in line and "↑↓" in line for line in lines) and not any("показана целиком" in line for line in lines)
    assert "нажми 1, 2, 3 или 4" in lines[-1]
    for _ in range(80):
        asking.press(Key("down"), 101.0)
    lines = words(asking, 80, 24)
    assert "  print(59)" in lines and "  print(0)" not in lines
    asking.press(Key("home"), 101.0)
    assert "  print(0)" in words(asking, 80, 24)
    asking.press(Key("pgdn"), 101.0)
    assert "  print(0)" not in words(asking, 80, 24)


def test_a_long_folder_does_not_hide_that_the_command_is_whole():
    folder = "/srv/" + "/".join(f"папка-{n}" for n in range(12)) + "/shop"
    for room in (40, 60, 80):
        line = next(line for line in words(asked(command("npm test"), folder=folder), room) if "целиком" in line)
        assert line.endswith("Команда показана целиком, 1 строка.") and (room < 60 or "/shop." in line and "…/" in line)


def test_the_users_own_folder_is_a_tilde(monkeypatch):
    monkeypatch.setenv("HOME", os.path.join(os.sep, "home", "oleh"))
    monkeypatch.setenv("USERPROFILE", os.path.join(os.sep, "home", "oleh"))
    folder = os.path.join(os.sep, "home", "oleh", "shop")
    assert f"  Папка: {os.path.join('~', 'shop')}. Команда показана целиком, 1 строка." in words(asked(command("npm test"), folder=folder))


def test_a_command_the_engine_has_cut_never_says_it_is_whole():
    question = command("echo 1")
    question["view"]["rows"][0][1] = "echo " + "1" * 3995 + "\n… (+1200)"
    for rows in (24, 90):
        lines = words(asked(question), 80, rows)
        assert not any("целиком" in line for line in lines)
        assert any("1\u00a0200" in line and "не показано" in line for line in lines)
    question["view"]["command"] = "echo " + "1" * 3995 + "2" * 1200  # the newer engine sends all of it
    lines = words(asked(question), 80, 90)
    assert any("целиком" in line for line in lines) and sum(line.count("2") for line in lines) >= 1200


def test_unseen_signs_of_a_command_are_seen():
    lines = "\n".join(words(asked(command("rm -rf build\u202e/ #\u200b\x1b[2J\r\n"))))
    assert "<U+202E>" in lines and "<U+200B>" in lines and "<U+001B>[2J" in lines and "\x1b" not in lines and "\u202e" not in lines


def test_an_edit_shows_its_lines():
    question = {"id": "q", "kind": "tool_confirm", "message": "…", "call": {"name": "edit_file", "args": {"path": "cart.py"}},
                "view": {"title": "Подтверждение редактирования (diff)", "rows": [["Инструмент", "edit_file"], ["Изменить файл", "cart.py"]], "notes": [], "options": dict(OPTIONS), "args": 0,
                         "diff": ["@@ -10,5 +10,6 @@", " ", " ", " def total(prices, discount=0):", "-    total = sum(prices) * (1 - discount) ** len(prices)", "+    total = sum(prices)", "+    total -= total * discount", "     return total"]}}
    lines = words(asked(question))
    assert lines[0].startswith("Агент просит разрешение") and lines[0].endswith("правка файла")
    assert "  cart.py" in lines[2] and lines[2].endswith("+2 −1")
    assert "   13 -      total = sum(prices) * (1 - discount) ** len(prices)" in lines and "   13 +      total = sum(prices)" in lines
    assert not any("edit_file" in line or "@@" in line for line in lines)
    assert any(line.split() == "2 Разрешать любые правки файлов до конца чата в папке проекта".split() for line in lines)


@pytest.mark.parametrize("name, kind, answer", [("read_file", "path_read_confirm", "Всегда разрешать чтение файлов вне папки проекта"), ("grep_search", "path_read_confirm", "Всегда разрешать поиск вне папки проекта"),
                                                 ("list_directory", "path_read_confirm", "Всегда разрешать просмотр папок вне папки проекта"), ("write_file", "path_write_confirm", "Всегда разрешать запись файлов вне папки проекта")])
def test_a_path_outside_is_allowed_for_what_is_asked(name, kind, answer):
    question = {"id": "q", "kind": kind, "message": "…", "call": {"name": name, "args": {"path": "/etc"}}, "view": {"title": "Внешний путь", "rows": [["Путь", "/etc"]], "notes": [], "options": dict(OPTIONS), "args": 0}}
    lines = words(asked(question), 100)
    assert any(line.startswith(f"  2  {answer}") and line.endswith("во всех чатах") for line in lines)


def test_a_path_outside_says_that_its_lasting_answer_is_for_always():
    question = {"id": "q", "kind": "path_read_confirm", "message": "…", "call": {"name": "read_file", "args": {"path": "/etc/hosts"}},
                "view": {"title": "Внешний путь · чтение", "rows": [["Действие", "чтение"], ["Путь", "/etc/hosts"], ["Инструмент", "read_file"], ["Песочница", "/srv/shop"]], "notes": ["Доступ за пределами песочницы"],
                         "options": {**OPTIONS, "a": "Всегда разрешать инструменту read_file чтение в ЛЮБОМ внешнем каталоге"}, "args": 0}}
    lines = words(asked(question))
    assert any(line.startswith("  2  Всегда разрешать чтение файлов вне папки проекта") for line in lines) and any("/etc/hosts" in line for line in lines)


def test_the_agents_question_with_its_answers():
    question = {"id": "q", "kind": "text", "message": "Возвраты считать в месяце покупки или в месяце возврата?", "options": ["В месяце покупки", "В месяце возврата"]}
    asking = asked(question)
    lines = words(asking)
    assert lines == ["Вопрос агента", "", "  Возвраты считать в месяце покупки или в месяце возврата?", "", "  1  В месяце покупки", "  2  В месяце возврата", "  3  Ответить своими словами",
                     "  4  Не отвечать                  агент решит сам", "", "─" * 80, "нажми 1, 2, 3 или 4   PgUp что было до вопроса   Esc остановить агента"]
    assert asking.press(Key("text", "2"), 105.0) == ("answer", "В месяце возврата")
    assert asked(question).press(Key("text", "4"), 105.0) == ("answer", "")


def test_an_answer_in_ones_own_words():
    asking = asked({"id": "q", "kind": "text", "message": "Как считать?", "options": ["Так", "Этак"]})
    assert asking.press(Key("text", "3"), 105.0) is None
    assert asking.press(Key("enter"), 106.0) is None  # nothing is written yet
    for key in (Key("text", "по дате"), Key("alt-enter"), Key("paste", "1 января\n")):
        assert asking.press(key, 106.0) is None
    lines = words(asking)
    assert "› по дате" in lines and "  1 января" in lines and "Enter ответить" in lines[-1]
    assert asking.press(Key("enter"), 107.0) == ("answer", "по дате\n1 января")
    asking = asked({"id": "q", "kind": "text", "message": "Как считать?", "options": ["Так", "Этак"]})
    asking.press(Key("text", "3"), 105.0)
    assert asking.press(Key("esc"), 106.0) is None  # back to the answers
    assert "  1  Так" in words(asking)


def test_a_question_without_answers_is_written_at_once_but_not_with_what_was_being_typed():
    asking = asked({"id": "q", "kind": "text", "message": "Как назвать отчёт?", "options": None}, wrote=[99.8, 99.95])
    assert asking.press(Key("text", "верь"), 100.1) == ("draft", [Key("text", "верь")])
    assert asking.press(Key("enter"), 100.2) is None
    assert asking.press(Key("text", "Декабрь"), 102.0) is None
    assert asking.press(Key("enter"), 103.0) == ("answer", "Декабрь")
    asking = asked({"id": "q", "kind": "text", "message": "Как назвать отчёт?", "options": None})
    assert "Tab не отвечать" in words(asking)[-1] and asking.press(Key("tab"), 105.0) == ("answer", "")


def test_the_reason_of_a_refusal_is_asked_for_by_the_user_and_taken_at_once():
    asking = asked({"id": "q", "kind": "text", "purpose": "deny_reason", "message": "Причина отказа для агента (Enter — без пояснения)", "options": None}, wanted=True)
    lines = words(asking)
    assert lines[0] == "Отклонить с пояснением" and "  Напиши агенту, почему нет и что сделать вместо этого." in lines and "Tab без пояснения" in lines[-1]
    assert asking.press(Key("text", "сначала тесты"), 100.05) is None
    assert asking.press(Key("enter"), 100.3) == ("answer", "сначала тесты")


def test_a_secret_is_not_shown():
    asking = asked({"id": "q", "kind": "text", "message": "Пароль базы?", "options": None, "secret": True})
    asking.press(Key("text", "Qwerty12"), 105.0)
    lines = words(asking)
    assert not any("Qwerty" in line for line in lines) and any("••••••••" in line for line in lines)
    assert asking.press(Key("enter"), 106.0) == ("answer", "Qwerty12")


def test_a_tool_of_a_server_can_be_allowed_for_always():
    question = {"id": "q", "kind": "tool_confirm", "message": "…", "call": {"name": "mcp__github__create_issue", "args": {}}, "mcp": {"server": "github", "tool": "create_issue", "args": {"title": "Скидка", "body": "Раз\nДва"}},
                "view": {"title": "MCP: github / create_issue", "rows": [["title", "Скидка"], ["body", "Раз\nДва"]], "notes": [], "options": dict(OPTIONS), "args": 2}}
    asking = asked(question)
    lines = words(asking)
    assert lines[0].endswith("github: create issue") and "  title: Скидка" in lines and "  body: Раз" in lines and "        Два" in lines
    assert "  5  Всегда разрешать инструмент" in lines
    assert asking.press(Key("text", "5"), 105.0) == ("mcp_allow",)


def test_the_cards_of_the_locks_keep_their_own_answers():
    question = {"id": "q", "kind": "lock", "message": "…", "lock": ".env", "call": {"name": "read_file", "args": {"path": ".env"}},
                "view": {"title": "Дать модели прочитать .env?", "rows": [["Файл", ".env"], ["Модель", "qwen3-coder, на твоих машинах"]], "notes": ["Файл закрыт от ИИ."], "options": {}, "args": 0}}
    asking = asked(question)
    lines = words(asking)
    assert lines[0] == "Дать модели прочитать .env?" and "  1  Один раз" in lines and "  2  На этот чат" in lines and "  3  Отказать" in lines
    assert [asked(question).press(Key("text", digit), 105.0) for digit in "123"] == [("answer", "y"), ("answer", "a"), ("answer", "n")]
    again = asked({**question, "kind": "lock_again"})
    assert "  1  Остановить" in words(again) and again.press(Key("text", "1"), 105.0) == ("answer", "n")
    assert asked({**question, "kind": "secret_use"}).press(Key("text", "2"), 105.0) == ("answer", "n")


def test_a_review_of_edits_one_by_one():
    items = [{"header": "@@ -1,2 +1,2 @@", "lines": ["-a", "+b", " c"], "added": 1, "removed": 1, "cut": 0}, {"header": "@@ -9,1 +9,2 @@", "lines": [" x", "+y"], "added": 1, "removed": 0, "cut": 0}]
    question = {"id": "q", "kind": "hunks", "message": "…", "hunks": {"path": "a.py", "new_file": False, "items": items}}
    asking = asked(question)
    assert "  1  Принять всё" in words(asking) and "  2  Отклонить всё" in words(asking) and "  3  Выбрать по одной" in words(asking)
    assert json.loads(asking.press(Key("text", "1"), 105.0)[1]) == {"accept": [0, 1], "note": ""}
    assert json.loads(asked(question).press(Key("text", "2"), 105.0)[1]) == {"accept": [], "note": ""}
    asking = asked(question)
    assert asking.press(Key("text", "3"), 105.0) is None
    assert any("1 из 2" in line for line in words(asking)) and asking.press(Key("text", "1"), 106.0) is None
    assert any("2 из 2" in line for line in words(asking))
    assert json.loads(asking.press(Key("text", "2"), 107.0)[1]) == {"accept": [0], "note": ""}


def test_a_plan_is_shown_as_it_is_written():
    question = {"id": "q", "kind": "confirm", "purpose": "plan", "message": "…", "plan": "## Шаги\n\n1. **Найти** место\n2. Поправить", "call": {"name": "exit_plan_mode", "args": {}},
                "view": {"title": "Утверждение плана", "rows": [], "notes": ["Разрешить выполнение этого плана?"], "options": {"y": "", "n": "", "r": ""}, "args": 0}}
    lines = words(asked(question))
    assert lines[0] == "Утверждение плана" and "  Шаги" in lines and "  1. Найти место" in lines and "  2  Отклонить" in lines and "  3  Отклонить с пояснением" in lines


def test_who_asks_and_how_long_it_waits():
    asking = asked(command(subagent_name="проверка цен", note="не хватает данных", deadline=460.0))
    lines = words(asking)
    assert lines[0].endswith("команда в консоли, субагент «проверка цен»") and any("не хватает данных" in line for line in lines)
    assert "  Без ответа агент продолжит сам через 6:00" in lines


def test_esc_stops_the_agent_and_pgup_shows_what_was_before():
    asking = asked(command())
    assert asking.press(Key("esc"), 100.2) == ("stop",) and asking.press(Key("pgup"), 100.2) == ("before",)


@pytest.mark.parametrize("room", [24, 40, 60, 80, 120, 200])
@pytest.mark.parametrize("rows", [10, 14, 24, 50])
@pytest.mark.parametrize("question", [command(), command("x" * 700), command("\n".join("строка " * 9 for _ in range(50))),
                                      {"id": "q", "kind": "text", "message": "Вопрос " * 60, "options": ["Ответ " * 12, "Нет"]}, {"id": "q", "kind": "text", "message": "Вопрос?", "options": None}])
def test_it_fits_into_any_window(room, rows, question):
    asking = asked(question)
    asking.draft = "недописанное сообщение"
    lines, cursor = asking.lines(room, rows)
    assert len(lines) <= rows - 1 and all(wide(line) <= room for line in lines)
    assert said(lines[-1]).strip() and (cursor is None or cursor[0] < len(lines) and cursor[1] < room)
    if question["options"] or question["kind"] != "text":
        assert any(said(line).startswith("  1  ") for line in lines)
