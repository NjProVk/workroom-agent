"""How a chat is told in a terminal: one line for a step, in a person's words, and each piece printed once and for good."""
from __future__ import annotations

import copy

import pytest

from sim_gui.console.steps import Steps, files_of
from sim_gui.console.story import Story
from sim_gui.console.text import said, wide
from sim_gui.console.words import Words

RU = Words("ru")
EDIT = ("Updated cart.py: 1 replacement(s) [+2 -1 lines, 1 hunk(s)]\nAbsolute path: C:\\srv\\shop\\cart.py\n\n```diff\n--- a/cart.py\n+++ b/cart.py\n@@ -10,5 +10,6 @@\n \n \n"
        " def total(prices, discount=0):\n-    total = sum(prices) * (1 - discount) ** len(prices)\n+    total = sum(prices)\n+    total -= total * discount\n     return total\n```")


def tool(name, result="", state="done", started=100.0, took=0.2, **args):
    block = {"type": "tool", "name": name, "args": args, "state": state, "started": started}
    return block | ({"result": result, "ended": started + took} if state != "running" else {})


def text(words):
    return {"type": "content", "text": words}


def answer(*blocks, complete=True, **more):
    return {"id": more.pop("id", "a"), "role": "assistant", "blocks": list(blocks), "complete": complete, **more}


def chat(*messages, status="idle", **more):
    return {"id": "c", "title": "Скидка в корзине", "project": "/srv/shop", "status": status, "messages": list(messages), **more}


def told(story, open_chat, room=80):
    return "\n".join(said(line) for piece in story.go_on(open_chat) for line in piece(room))


def line(block, room=80, project="/srv/shop"):
    story = Story(RU, project)
    return [said(one) for one in story.unit([block], "tool", room)]


def test_the_chat_of_the_mock_up():
    story = Story(RU, "/srv/shop")
    question = {"id": "u", "role": "user", "text": "Скидка считается дважды, если в корзине два товара. Почини и проверь."}
    blocks = [tool("planning"), tool("read_file", "1: a", path="cart.py"), tool("read_file", "1: a", path="README.md"), tool("read_file", "1: a", path="tests/test_cart.py"),
              tool("grep_search", "Found 2 matching line(s) in 2 file(s):\ncart.py:10", path=".", query="discount", took=2.0),
              tool("edit_file", EDIT, path="cart.py"),
              {**tool("run_command", "[exit code: 0 | duration: 4.1s]", cmd_command="pytest -q tests/test_cart.py", took=4.1),
               "heard": {"exit_code": 0, "said": {"pytest": [True, 12, 0, "12 passed in 0.29s"]}}},
              text("Скидка бралась с каждого товара. Теперь она считается один раз: корзина на 1\u00a0240\u00a0₴ со скидкой 10\u00a0% стоит 1\u00a0116\u00a0₴. Тесты прошли, 12 из 12.")]
    assert told(story, chat(question, answer(*blocks, elapsed=18.4, usage={"written": 2140}))).split("\n") == [
        "› Скидка считается дважды, если в корзине два товара. Почини и проверь.",
        "",
        "● Прочитано 3 файла, найдено 2 места                                         2\u00a0с",
        "● Правка cart.py                                                           +2 −1",
        "   13 -      total = sum(prices) * (1 - discount) ** len(prices)",
        "   13 +      total = sum(prices)",
        "   14 +      total -= total * discount",
        "● pytest -q tests/test_cart.py                                    12 прошло, 4\u00a0с",
        "",
        "Скидка бралась с каждого товара. Теперь она считается один раз: корзина на",
        "1\u00a0240\u00a0₴ со скидкой 10\u00a0% стоит 1\u00a0116\u00a0₴. Тесты прошли, 12 из 12.",
        "",
        "Готово, 18\u00a0с, 2,1K токенов"]


@pytest.mark.parametrize("size", [1, 3, 17, 200])
def test_an_answer_that_comes_piece_by_piece_is_told_as_one_that_is_there(size):
    """Whatever the news bring at a time, what stands in the terminal at the end is the same, and nothing is printed twice."""
    question = {"id": "u", "role": "user", "text": "Почини"}
    steps = [text("Смотрю.\n\n"), tool("read_file", "1: a", path="cart.py"), tool("list_directory", "x", path="."), text("Вот что нашлось:\n\n- раз\n- два\n\n```python\nx = 1\n\ny = 2\n```\n\nПравлю."),
             tool("edit_file", EDIT, path="cart.py"), text("Готово.")]
    whole = told(Story(RU, "/srv/shop"), chat(question, answer(*steps)))
    story, out, seen = Story(RU, "/srv/shop"), [], []
    for number, step in enumerate(steps):
        pieces = [step["text"][:at + size] for at in range(0, len(step["text"]), size)] if step["type"] == "content" else ["running", "done"]
        for piece in pieces:
            now = text(piece) if step["type"] == "content" else {**step, "state": piece, **({"result": ""} if piece == "running" else {})}
            seen = [*steps[:number], now]
            out.append(told(story, chat(question, answer(*seen, complete=False), status="running")))
            open_end = [said(one) for one in story.under_way(chat(question, answer(*seen, complete=False), status="running"), 80)]
            assert not any(first == second == "" for first, second in zip(open_end, open_end[1:]))
    out.append(told(story, chat(question, answer(*steps))))
    assert "\n".join(filter(None, "\n".join(out).split("\n"))) == "\n".join(filter(None, whole.split("\n")))
    assert "\n\n\n" not in whole


def test_steps_that_only_look_are_one_line_together():
    story = Story(RU, "/srv/shop")

    def line(*blocks):
        return said(story.unit(list(blocks), "looks", 80)[0]).split("  ")[0].strip()
    assert line(tool("read_file", "x", path="cart.py")) == "● Прочитан cart.py"
    assert line(tool("read_file", "x", path="cart.py"), tool("read_file", "x", path="./cart.py")) == "● Прочитан cart.py"
    assert line(tool("read_file", "x", path="a"), tool("read_file", "x", path="b")) == "● Прочитано 2 файла"
    assert line(tool("list_directory", "x", path=".")) == "● Просмотрена папка проекта"
    assert line(tool("list_directory", "x", path="src")) == "● Просмотрена папка src"
    assert line(tool("grep_search", "Found 3 matching line(s) in 2 file(s):", query="total")) == "● Поиск «total»: 3 места"
    assert line(tool("grep_search", "No matches found for 'x' in '.'.", query="x")) == "● Поиск «x»: ничего не найдено"
    assert line(tool("find_files", "Found 5 file(s) matching '*.py':", pattern="*.py")) == "● Поиск «*.py»: 5 файлов"
    assert line(tool("read_file", "x", path="a"), tool("list_directory", "x", path="src"), tool("grep_search", "Found 1 matching line(s) in 1 file(s):", query="q")) \
        == "● Прочитан a, просмотрена папка src, найдено 1 место"
    gone = said(story.unit([tool("read_file", "Not a file or not found: gone.py", path="gone.py")], "looks", 80)[0])
    assert gone.startswith("● Чтение gone.py") and gone.endswith("такого файла нет")


def test_a_name_a_step_begins_with_keeps_its_letters():
    story = Story(Words("de"), "/srv/shop")

    def line(*blocks):
        return said(story.unit(list(blocks), "looks", 80)[0]).split("  ")[0].strip()
    assert line(tool("read_file", "x", path="cart.py")) == "● cart.py gelesen"
    assert line(tool("read_file", "x", path="Makefile"), tool("list_directory", "x", path=".")) == "● Makefile gelesen, im Projektordner nachgesehen"
    assert line(tool("grep_search", "Found 3 matching line(s) in 2 file(s):", query="a"), tool("grep_search", "Found 1 matching line(s) in 1 file(s):", query="b")) == "● Gefunden: 4 Stellen"


def test_a_step_says_how_it_went():
    assert line(tool("run_command", cmd_command="npm test", took=65))[0].endswith("  1\u00a0мин 5\u00a0с")
    assert line({**tool("run_command", cmd_command="npm test"), "heard": {"exit_code": 3}})[0].endswith("  код 3")
    assert line({**tool("run_command", cmd_command="pytest"), "heard": {"exit_code": 1, "said": {"pytest": [True, 10, 2, ""]}}})[0].endswith("  10 прошло, 2 упало")
    assert line({**tool("run_command", cmd_command="sleep 900"), "heard": {"timeout": True}})[0].endswith("  не хватило времени")
    assert line(tool("run_command", "Error: the user declined this command", "error", cmd_command="rm -rf build"))[0].endswith("  отклонено")
    assert line(tool("run_command", "x", "error", cmd_command="x"))[0].endswith("  не вышло")
    assert line(tool("run_command", "x", "interrupted", cmd_command="x"))[0].endswith("  остановлено")
    assert line(tool("run_command", cmd_command="python scripts/recount.py", description="посчитать старые заказы"))[0].startswith("● посчитать старые заказы  python scripts/recount.py")
    assert line(tool("run_command", cmd_command="cd web\nnpm test"))[0].startswith("● cd web …")


def test_a_new_file_and_a_deleted_one():
    result = "Created: report.md [+3 -0 lines, 1 hunk(s)]\n\n```diff\n--- /dev/null\n+++ b/report.md\n@@ -0,0 +1,3 @@\n+# Отчёт\n+\n+- строка\n```"
    assert line(tool("write_file", result, path="report.md", content="…")) == ["● Новый файл report.md                                                        +3"]
    assert line(tool("delete_file", "Moved to trash: report.md", path="report.md"))[0] == "● Удалено: report.md"


def test_a_long_edit_shows_ten_lines_and_counts_the_rest():
    lines = "\n".join(f"-было {n}\n+стало {n}" for n in range(17))
    rows = line(tool("edit_file", f"Updated a.py: 1 replacement(s)\n\n```diff\n--- a/a.py\n+++ b/a.py\n@@ -95,17 +95,17 @@\n{lines}\n```", path="a.py"))
    assert len(rows) == 12 and rows[-1].strip() == "ещё 24 строки" and rows[1] == "    95 -  было 0" and rows[0].endswith("+17 −17")


def test_the_changes_of_several_files_and_lines_that_look_like_names():
    result = "```diff\n--- a/one.sql\n+++ b/one.sql\n@@ -1,3 +1,2 @@\n--- a comment\n x\n-++ y\n+z\n--- a/two.txt\n+++ b/two.txt\n@@ -5 +5 @@\n-a\n+b\n\\ No newline at end of file\n```"
    assert files_of(result) == [("one.sql", [(1, "-", "-- a comment"), (3, "-", "++ y"), (2, "+", "z")]), ("two.txt", [(5, "-", "a"), (5, "+", "b")])]
    assert files_of("Patch applied") == []


def test_no_name_of_the_code_and_no_path_into_the_app():
    steps = Steps(RU, "C:\\srv\\shop")
    assert steps.place("C:\\srv\\shop\\src\\cart.py") == "src/cart.py"
    assert steps.place("c:/SRV/shop/cart.py") == "cart.py"
    assert steps.place("C:\\Users\\o\\AppData\\Local\\AgentSim\\Agent Sim\\runtime\\0abc\\core\\plans\\plan.md") == "plan.md"
    assert steps.name("a/b/c/d/e.py") == "…/d/e.py"
    for name in ("mcp__github__create_issue", "browser_click", "research_note", "memory_search", "unheard_of_tool"):
        shown = line(tool(name, "ok", title="Новая задача"))[0]
        assert "_" not in shown and "mcp" not in shown, shown


def test_what_others_wrote_gives_the_terminal_no_orders():
    evil = "\x1b]0;hacked\x07\x1b[2J\x1b[31mкрасный\u202etxt.exe"
    story = Story(RU, "/srv/shop")
    out = told(story, chat({"id": "u", "role": "user", "text": evil}, answer(tool("read_file", evil, path=evil), tool("run_command", evil, cmd_command=evil, description=evil),
                                                                          {"type": "notice", "text": evil, "detail": evil}, {"type": "error", "text": evil}, tool("mcp__x__y" + evil, evil, title=evil), text(evil))))
    assert "\x1b" not in out and "\x07" not in out and "\u202e" not in out and "красный" in out
    assert "<U+001B>" in out  # what was run is shown as it was, its unseen signs by their numbers


def test_what_a_model_that_failed_says_is_what_why_and_what_to_do():
    out = told(Story(RU), chat({"id": "u", "role": "user", "text": "Привет"},
                               answer({"type": "error", "text": "Error code: 401 - Incorrect API key provided", "key": "modelKeyRefused", "detail": "Error code: 401 - Incorrect API key provided"}, interrupted=True)))
    assert out.split("\n")[2:] == ["✗ Сервер модели не принял ключ", "  Error code: 401 - Incorrect API key provided", "  Впиши другой ключ: /модель", "", "Оборвано"]
    out = told(Story(RU), chat({"id": "u", "role": "user", "text": "Привет"}, answer({"type": "error", "text": "Something broke"}, interrupted=True)))
    assert "✗ Модель не ответила\n  Something broke\n  Проверь модель" in out


def test_what_the_app_did_by_itself_is_no_turn_of_the_agents():
    question = {"id": "u", "role": "user", "text": "Почини"}
    back = {"type": "notice", "key": "turnReverted", "text": "x", "detail": "cart.py"}
    assert told(Story(RU), chat(question, answer(back))).split("\n") == ["› Почини", "", "· Откат хода: файлы возвращены. cart.py"]
    # The engine marks its own lines in each language; a person needs no such mark.
    for mark in ("[System]", "[Система]", "[Hệ thống]"):
        out = told(Story(RU), chat({"id": "u", "role": "user", "text": "/compact"}, answer(tool("compact_context", "≈25350"), {"type": "notice", "text": f"{mark} Контекст сжат: ~25350 → ~10989 токенов."}, elapsed=1.8)))
        assert out.endswith("· Контекст сжат: ~25350 → ~10989 токенов.") and "Готово" not in out and mark not in out
    assert "Готово" in told(Story(RU), chat(question, answer(back, text("Вернул.")))) and "Оборвано" in told(Story(RU), chat(question, answer(back, interrupted=True)))


GAVE_UP = {"type": "notice", "key": "modelRetryGaveUp", "group": "model-retry", "text": "x", "detail": "OpenAIConnectionError: Connection error.", "params": {"attempts": 3}}
BROKEN = {"type": "error", "text": "Planning failed: Connection error."}


def planned(number):
    return {"type": "notice", "key": "retryScheduled", "text": "x", "detail": f"{number}/3 · 10 s · Planning failed: Connection error."}


def offline(*blocks, complete=True, retry=None, status="idle"):
    return chat({"id": "u", "role": "user", "text": "Привет"}, answer(*blocks, complete=complete, **({"interrupted": True} if complete else {})), status=status, retry=retry,
                options={"ollama_host": "http://ivan:secret@127.0.0.1:8080/v1"})


def test_a_server_that_is_gone_is_told_of_once():
    """Its tries, the error and the turn that is begun again come as four blocks; a person wants one line, and at the end what to do."""
    story, waits = Story(RU), {"message": "a", "at": 100}
    trying = {**GAVE_UP, "key": "modelRetryOffline", "params": {"attempt": 1, "attempts": 3, "wait": 2}}
    out = told(story, offline(trying, complete=False, status="running"))
    under = "\n".join(said(one) for one in story.under_way(offline(trying, complete=False), 90))
    assert out == "› Привет" and "повтор через 2 с" in under and "Error" not in under  # rewritten with each try, and not printed
    assert told(story, offline(GAVE_UP, BROKEN, complete=False, status="running")) == ""
    first = [GAVE_UP, BROKEN, planned(1)]
    assert told(story, offline(*first, retry=waits)) == "" and story.under_way(offline(*first, retry=waits), 90) == []  # the line under it counts the seconds
    # Begun again, the app takes the error out; and it fails once more, for good.
    assert told(story, offline(GAVE_UP, planned(1), complete=False, status="running")) == ""
    out = told(story, offline(GAVE_UP, planned(1), GAVE_UP, BROKEN))
    assert out.strip().split("\n") == ["! Сервер модели не ответил, новая попытка: 1 из 3", "", "✗ Сервер модели не отвечает", "  http://127.0.0.1:8080/v1", "  Запусти его или выбери другую модель: /модель. Что не так, скажет workroom", "  check", "", "Оборвано"] \
        or out.strip().split("\n")[:4] == ["! Сервер модели не ответил, новая попытка: 1 из 3", "✗ Сервер модели не отвечает", "  http://127.0.0.1:8080/v1", "  Запусти его или выбери другую модель: /модель. Что не так, скажет workroom"]
    assert "Planning" not in out and "secret" not in out


def test_an_answer_that_came_after_all_is_told():
    story = Story(RU)
    told(story, offline(GAVE_UP, BROKEN, planned(1), retry={"message": "a", "at": 100}))
    out = told(story, chat({"id": "u", "role": "user", "text": "Привет"}, answer(GAVE_UP, planned(1), text("Привет! Чем помочь?"), elapsed=12)))
    assert "новая попытка: 1 из 3" in out and "Привет! Чем помочь?" in out and out.endswith("Готово, 12\u00a0с")


@pytest.mark.parametrize("joined", [False, True])
def test_an_answer_that_was_cut_off_and_goes_on_is_told_from_there(joined):
    """What stood there is printed already. The app joins both parts into one text at the end (store.mend_continuation)."""
    story, question = Story(RU), {"id": "u", "role": "user", "text": "Расскажи"}
    begun = "Первая мысль закончена.\n\nВторая мысль оборвалась на полусло"
    assert told(story, chat(question, answer(text(begun), interrupted=True))).endswith("Вторая мысль оборвалась на полусло\n\nОборвано")
    now = chat(question, answer(text(begun), text("ве и пошла дальше.\n\nТретья"), complete=False), status="running")
    out = told(story, now)
    assert "Первая" not in out and out.strip() == "ве и пошла дальше."
    whole = [text(begun + "ве и пошла дальше.\n\nТретья мысль.")] if joined else [text(begun), text("ве и пошла дальше.\n\nТретья мысль.")]
    assert told(story, chat(question, answer(*whole, elapsed=5))).strip().split("\n") == ["Третья мысль.", "", "Готово, 5\u00a0с"]


def test_an_answer_that_goes_on_in_its_own_block():
    story, question = Story(RU), {"id": "u", "role": "user", "text": "Расскажи"}
    told(story, chat(question, answer(text("Раз, два"), interrupted=True)))
    assert told(story, chat(question, answer(text("Раз, два, три.\n\nЧетыре"), complete=False), status="running")).strip() == ", три."
    assert told(story, chat(question, answer(text("Раз, два, три.\n\nЧетыре.")))).strip().split("\n")[0] == "Четыре."


def test_a_message_the_agent_has_not_read_yet_stands_under_the_answer():
    story = Story(RU, "/srv/shop")
    question, steering = {"id": "u", "role": "user", "text": "Почини"}, {"id": "s", "role": "steering", "text": "и проверь пустую корзину", "pending": True}
    now = chat(question, steering, answer(tool("read_file", "x", path="a"), tool("run_command", state="running", cmd_command="pytest"), complete=False), status="running")
    out = told(story, now)
    assert "пустую" not in out and "Прочитан a" in out
    assert [said(one) for one in story.under_way(now, 80)] == ["◐ pytest", "", "› и проверь пустую корзину", "  агент прочитает, когда закончит шаг"]
    # It has it, and the step at work is not over yet: the message stays where it is.
    read = copy.deepcopy(now)
    read["messages"][1].pop("pending")
    assert told(story, read) == "" and "› и проверь пустую корзину" in [said(one) for one in story.under_way(read, 80)]
    # Where it was read, the answer has a mark: the message is told there, after the step before it.
    read["messages"][2] = answer(tool("read_file", "x", path="a"), tool("run_command", cmd_command="pytest"), tool("user_steering", "SYSTEM EVENT: …"), text("Проверяю."), complete=False)
    assert [one for one in told(story, read).split("\n") if one] == ["● pytest", "› и проверь пустую корзину"]
    assert [said(one) for one in story.under_way(read, 80)] == ["", "Проверяю."]
    # Opened later, the chat tells the same.
    whole = copy.deepcopy(read)
    whole["messages"][2] = answer(*whole["messages"][2]["blocks"])
    assert [one for one in told(Story(RU, "/srv/shop"), whole).split("\n") if one][1:5] == ["● Прочитан a", "● pytest", "› и проверь пустую корзину", "Проверяю."]


def test_messages_the_agent_had_no_time_to_read_begin_its_next_turn():
    first, second = ({"id": name, "role": "steering", "text": words} for name, words in (("s", "раз"), ("t", "два")))
    out = told(Story(RU), chat({"id": "u", "role": "user", "text": "Почини"}, first, second, answer(text("Готово.")), answer(text("И это."), id="b")))
    assert [one for one in out.split("\n") if one] == ["› Почини", "Готово.", "Готово", "› раз", "› два", "И это.", "Готово"]
    # Two read one after another, each at its own place.
    out = told(Story(RU), chat({"id": "u", "role": "user", "text": "Почини"}, first, second,
                               answer(tool("user_steering"), text("Первое."), tool("user_steering"), text("Второе."))))
    assert [one for one in out.split("\n") if one] == ["› Почини", "› раз", "Первое.", "› два", "Второе.", "Готово"]


def test_the_chat_opened_again_begins_with_its_last_words():
    messages = [row for n in range(5) for row in ({"id": f"u{n}", "role": "user", "text": f"вопрос {n}"}, answer(text(f"ответ {n}"), id=f"a{n}"))]
    story = Story(RU, "/srv/shop")
    assert story.opens(chat(*messages), most=4) == []
    lines = "\n".join(said(one) for piece in story.begin(chat(*messages)) for one in piece(80))
    assert lines.startswith("Раньше было 6 сообщений, целиком: Ctrl+O\n\n› вопрос 3")
    assert "вопрос 2" not in lines and "ответ 4" in lines
    assert story.go_on(chat(*messages)) == []


def test_a_long_turn_opened_again_is_told_by_its_last_steps():
    steps = [{**tool("run_command", cmd_command=f"make {n}"), "held": n} for n in range(30)]
    whole, story = chat({"id": "u", "role": "user", "text": "Собери"}, answer(*steps, text("Собрано."))), Story(RU, "/srv/shop")
    assert story.opens(whole) == [("a", n) for n in range(25, 30)]
    lines = [said(one) for piece in story.begin(whole) for one in piece(80)]
    assert lines[:4] == ["› Собери", "", "· Раньше 25 шагов: Ctrl+O", "● make 25"] and lines[-3:] == ["Собрано.", "", "Готово"]


@pytest.mark.parametrize("room", [20, 40, 60, 80, 120])
def test_no_line_is_wider_than_the_terminal(room):
    blocks = [tool("read_file", "x", path="очень/длинный/путь/к/файлу/который/не/помещается/в/строку.py"), tool("edit_file", EDIT, path="cart.py"),
              {**tool("run_command", cmd_command="python -m pytest -q tests/test_cart.py --maxfail=1 --durations=10", description="проверить, что всё работает как раньше", took=700),
               "heard": {"exit_code": 0, "said": {"pytest": [True, 1200, 3, ""]}}},
              {"type": "notice", "key": "mcpServerFailed", "params": {"name": "network"}, "detail": "x" * 200}, {"type": "error", "text": "y " * 100}, text("слово " * 60)]
    story = Story(RU, "/srv/shop")
    for piece in story.go_on(chat({"id": "u", "role": "user", "text": "и " * 100}, answer(*blocks, elapsed=3700, usage={"written": 123456, "cost": 0.0213}))):
        for one in piece(room):
            if not said(one).lstrip()[:3].strip().isdigit():  # a changed line is cut by the screen
                assert wide(one) <= room, said(one)
