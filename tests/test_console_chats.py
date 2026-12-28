"""The list of chats in a terminal: found by any word, answered from, renamed, thrown away and brought back. The app is played by what it would
send; what it answers itself is checked in test_viewers.py."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from a_desk import ASKED, CHAT, COMMAND, Desk
from sim_gui.console.chat_list import ChatList


def ago(minutes):
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()


def chat(name, title, minutes, project="/srv/shop", **more):
    return {"id": name, "title": title, "project": project, "status": "idle", "ago": minutes, "updated": ago(minutes), "asks": False, "agents_running": 0, **more}


CHATS = [chat("d", "Черновик статьи о скидках", 60 * 24 * 9, "/srv/blog"), chat("m", "Перенос заказов в новую базу", 60 * 30), chat("s", "Скидка в корзине", 0, status="running", agents_running=2),
         chat("r", "Отчёт за декабрь", 5, status="waiting", asks=True), chat("old", "Старое", 60 * 24 * 40, archived=True)]
STATES = {"d": "done", "m": "done", "s": "working", "r": "waiting", "old": "stopped"}


@pytest.fixture
def chats(monkeypatch):
    def begin(query="", rows=CHATS, columns=80, height=24, **about):
        rows = [{**row, "updated": ago(row["ago"])} for row in rows]  # by the clock of now: this file was read long ago, when hundreds go before it
        one = Desk(monkeypatch, columns=columns, rows=height, sessions=rows, listing=lambda talk: ChatList(talk, query, alone=True), **about)
        one.answer("chat_states", STATES)
        return one
    return begin


def glance(one, **more):
    asked = one.wanted("chat_glance")[-1]["id"]
    one.answer("chat_glance", {"id": asked, "project": "/srv/shop", "question": None, "answer": "", "error": "", "asked": "", **more})


def titles(one):
    return [line.strip(" ›") for line in one.lines if line[:3] in (" › ", "   ") and line.strip()]


def test_the_list_of_the_mockup(chats):
    one = chats()
    glance(one, question=ASKED)
    said = one.lines
    assert said[0] == "Чаты   найти:" + " " * (80 - 13 - 14) + "workroom chats"
    assert said[2:4] == ["  shop", " › Отчёт за декабрь               ждёт твоего ответа                       5 мин"]
    assert said[4] == "   Скидка в корзине               работает, 2 субагента                   сейчас"
    assert [line[:33].rstrip() for line in said[5:8]] == ["   Перенос заказов в новую базу", "  blog", "   Черновик статьи о скидках"]
    assert said[9:14] == ["  Последнее в «Отчёт за декабрь»", "  Возвраты считать в месяце покупки?", "    1  В месяце покупки", "    2  В месяце возврата", "    3  Ответить своими словами"]
    assert said[23] == "Enter открыть   1-4 ответить отсюда   Ctrl+N новый   Ctrl+R назвать    Esc назад" and not one.shows("Старое")
    assert (one.terminal.glass.x, one.terminal.glass.y) == (14, 0)


def test_a_question_is_answered_from_the_list(chats):
    one = chats()
    one.press("1")
    assert one.wanted("answer") == [] and one.talk.page.find.text == "1"  # its words are not here yet: what is typed is searched for
    one.press("\x7f")
    glance(one, question=ASKED)
    one.wait(1.2)
    one.press("2")
    assert one.wanted("answer") == [] and one.shows("  › 2  В месяце возврата") and one.lines[23].startswith("Enter ответить  ")
    one.press("\r")
    assert one.wanted("answer") == [{"id": "r", "question_id": "q", "value": "В месяце возврата"}] and one.shows("✓ Ответ у агента")
    one.press("\x7f", "1")
    assert len(one.wanted("answer")) == 1


def test_a_year_is_searched_for_and_answers_nothing(chats):
    one = chats()
    glance(one, question=ASKED)
    one.wait(2)
    one.press(*"2026")
    assert one.wanted("answer") == [] and one.talk.page.find.text == "2026" and one.talk.page.picked is None
    # A digit alone is taken back: by Esc, by Backspace, by going to another chat.
    for key in ("\x1b", "\x7f", "\x1b[B"):
        one = chats()
        glance(one, question=ASKED)
        one.wait(2)
        one.press("2", key)
        one.wait(0.1)
        assert one.talk.page.picked is None and one.talk.page is not None and one.wanted("answer") == [] and one.talk.page.find.text == ""
    one.press("\x1b[A", "7")  # there is no such answer
    assert one.talk.page.find.text == "7"


def test_a_question_that_came_after_the_digit_is_not_answered_by_enter(chats):
    one = chats()
    glance(one, question=ASKED)
    one.wait(2)
    one.press("2")
    one.news("session_summary", chat("r", "Отчёт за декабрь", 0, status="waiting", asks=True))
    glance(one, question={**ASKED, "id": "other", "message": "Удалить базу?"})
    one.press("\r")
    assert one.wanted("answer") == []


def test_a_command_is_allowed_only_when_all_of_it_is_seen(chats):
    one = chats()
    glance(one, question=COMMAND)
    assert one.shows("Агент просит разрешение") and one.shows("npm publish") and one.shows("1  Разрешить")
    one.wait(1.2)
    one.press("1", "\r")
    assert one.wanted("answer") == [{"id": "r", "question_id": "q", "value": "y"}]
    # A long one is not: it is opened, and read there.
    one = chats()
    long = {**COMMAND, "view": {**COMMAND["view"], "rows": [["$", "\n".join(f"echo {n}" for n in range(30))]]}}
    glance(one, question=long)
    assert one.shows("Здесь видно не всё. Enter откроет вопрос целиком.") and not one.shows("Разрешить")
    one.wait(1.2)
    one.press("1")
    assert one.wanted("answer") == [] and one.talk.page.find.text == "1"


def test_the_card_of_an_edit_ends_where_the_list_ends(chats):
    edit = {"id": "q", "kind": "tool_confirm", "message": "…", "call": {"name": "edit_file", "args": {"path": "cart.py"}},
            "view": {"rows": [["path", "cart.py"]], "diff": ["@@ -13,1 +13,2 @@", "-    total = sum(prices) * (1 - discount) ** len(prices)", "+    total = sum(prices)", "+    total -= total * discount"],
                     "options": {"y": "", "a": "", "n": "", "r": ""}, "args": 0}}
    for columns, height in ((90, 30), (70, 24)):
        one = chats(columns=columns, height=height)
        glance(one, question=edit)
        lines = [line for line in one.lines if line.strip()]
        title, file = (next(line for line in lines if words in line) for words in ("Агент просит разрешение", "  cart.py"))
        assert title.endswith("правка файла") and file.endswith("+2 −1") and len(title) == len(file) == columns
        assert one.lines[next(number for number, line in enumerate(one.lines) if "1  Разрешить" in line) - 1] == ""


def test_words_of_ones_own_and_a_reason_are_written_in_the_chat(chats):
    one = chats()
    glance(one, question=COMMAND)
    one.wait(1.2)
    one.press("4", "\r")
    assert one.wanted("answer") == [{"id": "r", "question_id": "q", "value": "r"}] and one.wanted("get_session")[-1] == {"id": "r"} and one.talk.reason
    one = chats()
    glance(one, question=ASKED)
    one.wait(1.2)
    one.press("3", "\r")
    assert one.wanted("answer") == [] and one.wanted("get_session")[-1] == {"id": "r"}
    one.answer("get_session", {**CHAT, "id": "r", "title": "Отчёт за декабрь", "status": "waiting", "question": ASKED})
    assert one.talk.page is None and one.shows("Вопрос агента")


def test_typing_searches_by_title_folder_and_the_words_of_the_chats(chats):
    one = chats()
    one.press(*"скид")
    assert [one.key for one in one.talk.page.shown] == ["s", "d"] and one.lines[0].startswith("Чаты   найти: скид")
    one.wait(0.4)
    assert one.wanted("search") == [{"query": "скид"}]
    one.answer("search", {"query": "скид", "results": [{"session_id": "m", "message_id": "x", "title": "Перенос заказов в новую базу", "updated": ago(9), "snippet": "проверь скидку на старых заказах", "kind": "user"},
                                                       {"session_id": "old", "message_id": "z", "title": "Старое", "updated": ago(9), "snippet": 'read_file {"path": "a.py"} 1 скидка = 10', "kind": "tool", "tool": "read_file"},
                                                       {"session_id": "s", "message_id": "y", "title": "Скидка в корзине", "updated": ago(9), "snippet": "скидка", "kind": "user"}]})
    assert one.shows("Найдено в разговорах") and one.shows("проверь скидку на старых")
    assert one.shows("Старое") and one.shows("скидка = 10") and not one.shows("read_file")
    one.press("\x1b[F", "\x1b[A")
    one.press("\r")
    assert one.wanted("get_session") == [{"id": "m"}]
    one.answer("get_session", {**CHAT, "id": "m", "status": "idle", "messages": [{"id": f"m{n}", "role": "user", "text": f"слово {n}"} for n in range(60)] + [{"id": "x", "role": "user", "text": "проверь скидку на старых заказах"}]
                               + [{"id": f"n{n}", "role": "user", "text": f"потом {n}"} for n in range(60)]})
    assert one.lines[2].startswith("› проверь скидку")  # opened where it was said


def test_an_archived_chat_is_found_by_searching(chats):
    one = chats()
    one.press(*"старое")
    assert one.shows("остановлено, чат в архиве")
    one.press("\x1b", pause=1)
    one.wait(0.1)
    assert one.talk.page.find.text == "" and not one.shows("Старое") and not one.talk.over
    one.press("\x1b")
    one.wait(0.1)
    assert one.talk.over and one.talk.last_words == []  # the list was what the program was started for


def test_a_chat_is_renamed_and_thrown_away_and_brought_back(chats):
    one = chats()
    one.press("\x1b[B", "\x1b[B", "\x12")
    assert one.shows("Новое название") and one.shows("› Перенос заказов в новую базу")
    one.press("\x15", "Перенос", "\r")
    assert one.wanted("session_action") == [{"id": "m", "action": "rename", "title": "Перенос"}]
    one.answer("session_action", [])
    one.press("\x1b[3~")
    assert one.wanted("session_action")[-1] == {"id": "m", "action": "delete"}
    one.answer("session_action", [])
    one.news("session_gone", "m")
    assert one.shows("в корзине") and one.shows("Полежит в корзине 30 дней") and one.lines[23].startswith("Del вернуть  ")
    one.press("\r")
    assert one.wanted("get_session") == []
    one.press("\x1b[3~")
    assert one.wanted("trash_restore") == [{"id": "m"}]
    one.answer("trash_restore", {})
    one.news("session_summary", chat("m", "Перенос", 0))
    assert not one.shows("Полежит") and one.shows("› Перенос") and one.shows("готово")


def test_the_news_come_while_the_list_stands_there(chats):
    one = chats()
    glance(one, question=ASKED)
    one.news("session_summary", chat("r", "Отчёт за декабрь", 0, status="running"))
    assert "Отчёт за декабрь работает сейчас" in [" ".join(line.split()) for line in titles(one)] and not one.shows("В месяце возврата")
    one.news("session_summary", chat("r", "Отчёт за декабрь", 0, unread=True))
    assert one.wanted("chat_states")[-1] == {"ids": ["r"]}
    one.answer("chat_states", {"r": "failed"})
    assert "Отчёт за декабрь упало сейчас" in [" ".join(line.split()) for line in titles(one)]
    glance(one, answer="Считаю.", error="Connection error.")
    assert one.shows("✗ Connection error.")


def test_a_new_chat_and_another_one_begin_from_the_list(chats):
    one = chats()
    one.press("\x0e")
    assert one.talk.page is None and not one.talk.over and one.shows("Новый чат")
    one = chats()
    one.press("\r")
    assert one.wanted("get_session") == [{"id": "r"}] and not one.talk.over


@pytest.mark.parametrize("columns, height", [(40, 12), (60, 16), (120, 40), (200, 50)])
def test_the_columns_stay_even_in_any_window(chats, columns, height):
    rows = [chat(f"c{n}", f"Чат 会議 номер {n} " + "с длинным названием " * (n % 4), n * 50, project=f"/srv/{n % 3}") for n in range(40)]
    one = chats(rows=rows, columns=columns, height=height)
    glance(one, answer="Готово. " * 80)
    lines = [line for line in one.lines if line.startswith(("   Чат", " › Чат"))]
    assert len(lines) > 2 and one.lines[height - 1].startswith("Enter открыть")
    assert len({line.replace("会議", "会議  ").find("готово") for line in lines if "готово" in line}) == 1
    one.press("\x1b[F")
    assert one.shows("› Чат 会議 номер") and one.talk.page.at == one.talk.page.shown[-1].key
    assert not 14 < height < 50 or one.shows("↑ ещё")


def test_a_project_of_the_same_name_is_told_by_its_place(chats):
    one = chats(rows=[chat("a", "Один", 1, "/srv/shop"), chat("b", "Два", 2, "/home/ann/shop"), chat("t", "Три", 3, "/tmp/x", temporary=True)])
    assert one.shows("  shop  /home/ann/shop") and one.shows("  Временная папка")


def test_no_chats_at_all(chats):
    one = chats(rows=[])
    assert one.shows("Чатов пока нет. Ctrl+N начнёт первый.")
