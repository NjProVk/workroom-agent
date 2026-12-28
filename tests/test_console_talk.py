"""The conversation in a terminal, from the keys that are pressed to what stands on the screen: the app is played by what it would send."""
from __future__ import annotations

import re

import pytest

from a_desk import ASKED, CHAT, COMMAND, Desk, Terminal, answer, step
from sim_gui.console.link import NoApp, Refused
from sim_gui.console.talk import Talk
from sim_gui.console.words import Words
from sim_gui.version import VERSION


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


def row(name, **more):
    return {"id": name, "title": f"Чат {name}", "project": "/srv/shop", "status": "idle", "updated": "2026-12-28T10:00:00+00:00", "asks": False, "agents_running": 0, **more}


def begun(desk, **about):
    """A conversation in which the agent works."""
    one = desk(**about)
    one.press("Почини", "\r")
    one.answer("send", CHAT)
    one.chat()
    return one


def test_a_busy_computer_does_not_slow_the_hand(desk):
    """The keys were pressed evenly, and taken up in jerks: what counts is when they were read. Else the hand seems to look for each letter, and
    a digit after a pause of a second and a half goes into the message."""
    one = begun(desk)
    one.chat(status="waiting", question=COMMAND)
    shown = one.now
    one.wait(6)
    for number, sign in enumerate("TESTS now"):
        one.now += 0.7  # that late it is taken up
        one.talk.heard("keys", (sign, shown + 2 + number * 0.12))
        one.draw()
    assert one.talk.field.text == "TESTS now"
    one.now += 0.7
    one.talk.heard("keys", ("2", shown + 2 + 8 * 0.12 + 1.6))
    one.draw()
    assert one.wanted("allow_here") == [{"id": "c", "question_id": "q"}] and one.talk.field.text == "TESTS now"


def test_a_key_that_was_pressed_before_the_question_stood_there_is_no_answer(desk):
    """It was meant for the message field, which stood there then: Enter sends, and Esc stops the agent."""
    one = begun(desk)
    pressed = one.now + 0.5
    one.now += 5  # the computer was busy: the question came, and is drawn only now
    one.chat(status="waiting", question=COMMAND)
    one.talk.heard("keys", ("1", pressed))
    one.draw()
    assert one.wanted("answer") == [] and one.shows("Твоё сообщение сохранено: 1")
    one.talk.heard("keys", (" раз\r", pressed + 0.4))
    assert one.wanted("answer") == [] and one.wanted("send")[-1]["text"] == "1 раз" and one.talk.field.text == ""
    one.talk.heard("news", {"type": "session", "payload": {**CHAT, "status": "waiting", "question": {**COMMAND, "id": "next"}}})
    one.talk.heard("keys", ("1", one.now + 3))  # it came, and was not drawn before the key was taken up
    assert one.wanted("answer") == [] and one.talk.field.text == "1"
    one.draw()
    one.press("\x7f")
    one.now += 1
    one.talk.heard("keys", ("1", one.now + 1.1))
    assert [row["question_id"] for row in one.wanted("answer")] == ["next"]


def test_an_arrow_that_came_in_two_pieces_is_no_esc(desk):
    """Over a slow line, on a busy computer: the rest of its signs lies in the box already when the first one has waited long enough."""
    one = begun(desk)
    one.talk.heard("keys", ("\x1b", one.now))
    one.now += 0.5
    one.talk.inbox.put(("keys", ("[A", one.now - 0.49)))
    one.draw()
    assert one.wanted("cancel") == []
    one.talk.heard(*one.talk.inbox.get())
    one.wait(1)
    assert one.wanted("cancel") == []
    one.press("\x1b")
    one.wait(0.1)
    assert one.wanted("cancel") == [{"id": "c"}]


def test_an_app_of_another_version_makes_room_or_is_told_of(desk):
    one = desk(version="0.1.0")
    assert one.wanted("step_aside") == [{}] and one.wanted("use_folder") == []
    one.answer("step_aside", False)  # it has a window, or something goes on in it
    assert one.shows("! Работает версия 0.1.0, а команда workroom от версии ") and one.shows("Закрой приложение") and one.wanted("use_folder") != []
    one.press("Почини", "\r")
    assert one.wanted("send")[-1]["text"] == "Почини"
    one = desk(version="0.1.0")
    one.answer("step_aside", True)
    one.news("app_gone", "moved")
    one.talk.heard("gone", None)  # it goes, and the one of this version is reached
    assert not one.talk.lost and not one.shows("аботает версия")
    one.talk.heard("reached", one)
    one.answer("bootstrap", {"settings": one.talk.settings or {"setup_done": True, "language": "ru"}, "sessions": [], "drafts": {}, "version": VERSION, "defaults": {}})
    assert len(one.wanted("step_aside")) == 1 and one.talk.known
    # One from before there was such a thing.
    one = desk(version="0.1.0")
    one.answer("step_aside", refused=Refused("Unknown request"))
    assert one.shows("Работает версия 0.1.0") and one.talk.known


def test_what_to_type_once_the_app_is_updated(desk, monkeypatch, capsys):
    """What is being written waits where it was written: in the chat, or in this folder's new one."""
    def told(one):
        return "".join(words for line in one.talk.last_words for words, _style in line)
    new, begun_one = desk(), begun(desk)
    for one, wanted in ((new, "Когда закончит, набери workroom"), (begun_one, "Когда закончит, набери workroom continue")):
        one.press("не дописано")
        one.news("app_gone", "update")
        assert one.talk.over and one.talk.code == 0 and told(one).endswith(wanted)
    for about, wanted in (({}, "набери workroom"), ({"chat": "last"}, "набери workroom continue")):
        one = type("Begun", (), {"talk": Talk(Terminal(90, 30), Words("ru"), "/srv/shop", None, **about)})()
        one.talk.heard("unreachable", NoApp("update"))
        assert one.talk.over and one.talk.code == 1 and told(one).endswith(wanted)
    from sim_gui.console import once
    monkeypatch.setattr(once, "reach", lambda data: (_ for _ in ()).throw(NoApp("update")))
    assert once.chats(None, Words("ru"), "/srv/shop", "") == 1 and capsys.readouterr().err.rstrip().endswith("набери workroom chats")


# The screen of the mock-up ---------------------------------------------------------------------------------------------------
def test_the_window_of_the_mock_up(desk):
    one = desk(sessions=[row("w", asks=True, status="waiting")], columns=100)
    one.press("Почини", "\r")
    one.answer("send", CHAT)
    todos = {"todos": [{"content": "найти место", "status": "completed"}, {"content": "поправить", "status": "completed"}, {"content": "проверить старые заказы", "status": "in_progress"}]}
    one.chat(messages=[CHAT["messages"][0], answer(step("todo_write", args=todos), step("read_file", args={"path": "cart.py"}), "Скидка бралась дважды.", complete=False)],
             stats={"turn_started": one.now - 18, "out_tok": 2140, "context_used": 23000, "ctx_limit": 128000})
    one.press("и проверь пустую корзину")
    assert one.lines == [
        "Новый чат" + " " * 75 + "shop, ветка main", "", "› Почини", "", "● Прочитан cart.py", "", "Скидка бралась дважды.", "",
        "Задачи  ✓ найти место   ✓ поправить   ◐ проверить старые заказы",
        one.lines[9][0] + " Агент работает, 18 с, 2,1K токенов" + " " * 26 + "Esc остановить   Enter дописать агенту",
        "─" * 100, "› и проверь пустую корзину", "─" * 100,
        "qwen3-coder, своя   спрашивает   контекст 18 %   1 чат ждёт тебя: Ctrl+G   / команды"]


@pytest.mark.parametrize("columns, rows", [(200, 50), (120, 30), (80, 24), (60, 20), (40, 12), (24, 8)])
@pytest.mark.parametrize("asks", [None, ASKED, COMMAND])
def test_it_stands_in_any_window(desk, columns, rows, asks):
    one = begun(desk, columns=columns, rows=rows, sessions=[row("w", asks=True)])
    one.chat(status="waiting" if asks else "running", question=asks, messages=[CHAT["messages"][0], answer("слово " * 200, complete=False)], subagents={"x": {"id": "x", "name": "проверка цен", "task": "т", "status": "running"}})
    for size in ((columns, rows), (max(20, columns // 2), rows), (columns, rows)):
        one.terminal.glass.resize(*size)
        one.talk.heard("size", None)
        one.draw()
        assert len(one.lines) <= size[1] and (rows < 10 or not any(first == second == "" for first, second in zip(one.lines, one.lines[1:])))
        assert ("нажми 1" if asks else "/ команды" if size[0] > 40 else "1 чат ждёт") in one.lines[-1] and sum(set(line) == {"─"} for line in one.lines) == (1 if asks else 2)


# Other chats --------------------------------------------------------------------------------------------------------------------
def test_ctrl_g_goes_to_the_chat_that_waits_and_back(desk):
    one = begun(desk, sessions=[row("w", asks=True, status="waiting", updated="2026-12-28T09:00:00+00:00"), row("later", asks=True, status="waiting"), row("old", asks=True, archived=True)])
    assert one.shows("2 чата ждут тебя: Ctrl+G")
    one.press("черновик", "\x07")
    assert one.wanted("get_session") == [{"id": "w"}] and one.wanted("save_draft") == [{"id": "c", "text": "черновик"}]
    one.answer("get_session", {**CHAT, "id": "w", "title": "Отчёт", "status": "waiting", "question": COMMAND})
    assert one.shows("здесь агент продолжает работать") and one.shows("Отчёт") and one.shows("Агент просит разрешение")
    one.news("session", {**CHAT, "id": "w", "title": "Отчёт", "status": "running"})
    one.news("session_summary", row("later"))
    assert one.shows("Ctrl+G назад: Скидка")
    one.press("\x07")
    assert one.wanted("get_session")[-1] == {"id": "c"}
    one.answer("get_session", CHAT)
    assert one.talk.field.text == "черновик" and not one.shows("Ctrl+G назад")
    one.press("\x07")
    assert one.shows("Другие чаты тебя не ждут")


def test_a_chat_that_is_gone_leaves_a_new_one(desk):
    one = begun(desk)
    one.news("session_gone", "c")
    assert one.talk.chats.open is None and one.shows("Новый чат") and one.wanted("show_session")


def test_what_works_beside_the_agent(desk):
    one = begun(desk)
    agents = {"x": {"id": "x", "name": "проверка цен", "task": "Проверь цены", "status": "running", "stats": {"tool_calls": 3}}, "y": {"id": "y", "name": "", "task": "Собери отчёт", "status": "running"}, "z": {"id": "z", "name": "старый", "status": "completed"}}
    waits = step("delegate_task", "running", args={"task": "Проверь цены", "name": "проверка цен"}, started=one.now - 14)
    one.chat(messages=[CHAT["messages"][0], answer(waits, complete=False)], subagents=agents, background_tasks=[{"id": "b", "label": "npm run dev", "status": "running"}, {"id": "c", "label": "готовая", "status": "done"}])
    assert one.shows("◐ Субагент «проверка цен»  Проверь цены") and one.shows("3 шага, 14 с")
    assert one.shows("Субагенты  ◐ Собери отчёт") and one.shows("В фоне  ◐ npm run dev") and not one.shows("старый") and not one.shows("готовая")


# To leave --------------------------------------------------------------------------------------------------------------------------
def left(one):
    assert one.talk.over
    one.talk.end()
    return one.lines


def test_to_leave_an_agent_at_rest_nothing_is_asked(desk):
    one = begun(desk)
    one.chat(status="idle", messages=[CHAT["messages"][0], answer("Готово.")])
    one.press("не отправлено", "\x03")
    assert one.shows("Ещё раз Ctrl+C, чтобы выйти") and one.talk.field.text == "" and not one.talk.over
    one.press("\x03")
    assert left(one)[-1] == "Вернуться: workroom continue"


@pytest.mark.parametrize("keys", [("\x04",), ("\x03", "\x03")])
def test_to_leave_an_agent_at_work_is_asked_about(desk, keys):
    one = begun(desk)
    one.press(*keys)
    assert one.shows("Агент ещё работает") and one.shows("1  Оставить работать") and one.shows("вернуться: workroom continue") and not one.talk.over
    one.press("3")
    assert not one.talk.over and not one.shows("Оставить работать")
    one.press("\x04", "1")
    assert left(one)[-1] == "Агент продолжает работать. Вернуться: workroom continue"


def test_to_stop_the_agent_and_leave(desk):
    one = begun(desk)
    one.press("\x04", "2")
    assert one.wanted("cancel")[-1] == {"id": "c"} and left(one)[-1] == "Вернуться: workroom continue"


def test_subagents_that_still_work_and_commands_left_behind_are_told_of(desk):
    one = begun(desk)
    one.chat(status="idle", messages=[CHAT["messages"][0], answer("Жду их.")], subagents={"x": {"id": "x", "name": "цены", "status": "running"}}, background_tasks=[{"id": "b", "label": "npm run dev", "status": "running"}])
    one.press("\x04")
    assert one.shows("Агент ещё работает")
    one.press("1")
    assert left(one)[-2:] == ["Осталось работать в фоне: npm run dev", "Агент продолжает работать. Вернуться: workroom continue"]


def test_a_line_that_breaks_leaves_the_agent_at_work_and_keeps_the_words(desk):
    one = begun(desk)
    one.press("недописано")
    one.talk.heard("end", "hangup")
    assert one.talk.over and one.wanted("save_draft") == [{"id": "c", "text": "недописано"}] and one.wanted("cancel") == []


# The app goes and comes -------------------------------------------------------------------------------------------------------------
def test_an_app_that_ends_is_started_again_by_enter(desk):
    one = begun(desk)
    one.press("ещё")
    one.talk.heard("gone", None)
    one.draw()
    assert one.shows("Приложение закрыто. Enter запустит его снова") and one.shows("› ещё")
    before = len(one.requests)
    one.press("\r")
    one.talk.heard("reached", one)
    one.answer("bootstrap", {"settings": one.talk.settings, "sessions": [row("c")], "drafts": {}, "version": VERSION, "defaults": {}})
    assert one.wanted("get_session")[-1] == {"id": "c"} and len(one.requests) > before
    one.answer("get_session", {**CHAT, "status": "idle", "messages": [CHAT["messages"][0], answer("Оборвалось", interrupted=True)]})
    assert one.shows("› ещё") and one.shows("Оборвалось") and one.terminal.glass.everything().count("› Почини") == 1


def test_an_app_that_does_not_start_is_told_of_in_words(desk):
    one = desk()
    one.talk.heard("unreachable", NoApp("start", "Traceback…\nImportError: libGL.so.1"))
    lines = left(one)
    assert "✗ Workroom Agent не запустился" in lines and any("libGL" in line for line in lines) and one.talk.code == 1


# A message ----------------------------------------------------------------------------------------------------------------------------
def test_what_is_written_while_the_agent_works_can_be_taken_back(desk):
    one = begun(desk)
    one.press("и проверь", "\r")
    assert one.wanted("send")[-1]["text"] == "и проверь"
    one.chat(messages=[CHAT["messages"][0], {"id": "s", "role": "steering", "text": "и проверь", "pending": True}, answer("Работаю", complete=False)])
    assert one.shows("› и проверь") and one.shows("агент прочитает, когда закончит шаг")
    one.press("\x1b[A")
    one.answer("steering_take", {"ok": True})
    assert one.talk.field.text == "и проверь"
    one.press("\x15", "\x1b[A")
    one.answer("steering_take", {"ok": False})
    assert one.shows("агент")


def test_a_message_the_app_refuses_is_given_back(desk):
    one = desk()
    one.press("/нет-такой", "\r")
    one.answer("send", refused=Refused("Choose an existing project folder first", {"key": "folderGone", "values": {"path": "/srv/shop"}}))
    assert one.talk.field.text == "/нет-такой" and any(line.startswith("✗ ") for line in one.lines)


def test_a_message_that_did_not_reach_the_model_comes_back(desk):
    one = begun(desk)
    one.press("\x1b")
    one.wait(0.1)
    one.answer("cancel", {"withdrawn": True, "deleted": True, "sessions": []})
    assert one.talk.field.text == "Почини" and one.talk.chats.open is None and one.shows("вернулось в поле ввода")


def test_a_question_about_work_left_running_takes_no_digit_of_the_next_message(desk):
    one = begun(desk)
    one.chat(status="idle", messages=[CHAT["messages"][0], answer("Запущено.")])
    one.press("почини", "\r", "2", " раза")
    one.answer("send", {"ask": "background", "running": ["npm run dev"], "stay": True, "model": "qwen3-coder"})
    one.press("подряд", pause=0.2)
    assert one.shows("npm run dev") and one.talk.pick is not None and one.talk.field.text == "2 разаподряд"
    one.wait(3)
    one.press("1")
    assert one.wanted("send")[-1]["background"] == "stop" and one.talk.pick is None


def test_what_is_led_in_goes_with_the_first_message(desk, monkeypatch):
    monkeypatch.setattr("sim_gui.console.talk.Piped", lambda inbox: None)
    one = desk(text="объясни", piped="pipe")
    assert one.wanted("send") == [] and one.shows("› объясни") and one.shows("дочитаю")
    one.talk.heard("piped", b"+1\n+2\n")
    assert one.wanted("send")[0]["text"] == "объясни" and one.wanted("send")[0]["files"][0]["name"] == "input.txt"
    one = desk(piped="pipe")
    one.talk.heard("piped", b"+1\n+2\n")
    one.draw()
    assert one.wanted("send") == [] and one.shows("+ input.txt, 2 строки")
    one.press("что это", "\r", "ещё", "\r")
    assert "files" in one.wanted("send")[0] and "files" not in one.wanted("send")[1]


# What the terminal is told ------------------------------------------------------------------------------------------------------------
def test_the_tab_says_which_chat_it_is_and_that_it_waits(desk):
    one = begun(desk)
    one.chat(title="Скидка\x1b]0;root\x07 в корзине")
    assert one.terminal.glass.titles[-1] == "Скидка в корзине"
    one.chat(title="Скидка", status="waiting", question=COMMAND)
    assert one.terminal.glass.titles[-1] == "! Скидка"


def test_the_terminal_calls_only_when_the_user_looks_elsewhere(desk):
    one = begun(desk)
    one.news("attention", {"kind": "finished", "id": "c", "title": "Скидка"})
    assert "\a" not in one.terminal.raw
    one.press("\x1b[O")
    assert one.wanted("window_focus")[-1] == {"focused": False}
    one.news("attention", {"kind": "finished", "id": "c", "title": "Скидка"})
    assert one.terminal.raw.count("\a") == 1


@pytest.mark.parametrize("environment", [{"TERM": "xterm-256color", "NO_COLOR": "1"}, {"TERM": "vt100"}])
def test_without_colours_everything_is_said_too(desk, environment):
    one = begun(desk, environment=environment)
    one.chat(status="waiting", question=COMMAND)
    styles = {part for order in re.findall(r"\x1b\[([0-9;]*)m", one.terminal.raw) for part in order.split(";")}
    assert styles <= {"", "0", "1", "2", "7"} and one.shows("1  Разрешить")  # bold, faint, turned round: never a colour


def test_the_rights_go_round_by_shift_tab(desk):
    one = begun(desk)
    seen = []
    for _ in range(4):
        one.press("\x1b[Z")
        seen.append(one.wanted("permission")[-1]["mode"])
    assert seen == ["acceptEdits", "plan", "bypassPermissions", "default"]
