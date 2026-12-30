"""The app's own things as lists in a terminal: what stands in each, and what a key asks the app for. The app's answers are played as it gives them
(walked with the real app in tests of its own hubs)."""
from __future__ import annotations

import pytest

from a_desk import CHAT, SETTINGS, Desk, answer
from sim_gui.console import lists
from sim_gui.console.link import Refused

IDLE = {**CHAT, "status": "idle", "messages": [CHAT["messages"][0], answer("Готово.")]}


@pytest.fixture
def desk(monkeypatch):
    def begin(words, settings=None, **chat):
        one = Desk(monkeypatch, settings={**SETTINGS, **(settings or {})}, rows=30)
        one.press("Почини", "\r")
        one.answer("send", CHAT)
        one.chat(**{**{key: value for key, value in IDLE.items() if key != "id"}, **chat})
        one.press(*words, "\r")
        return one
    return begin


def hints(one):
    return one.lines[29]


def test_the_changes_of_the_chat_with_their_lines(desk):
    one = desk("/правки", changes={"count": 2, "added": 5, "removed": 1})
    assert one.shows("Загрузка") and one.wanted("session_changes") == [{"id": "c"}]
    one.answer("session_changes", {"files": [{"path": "cart.py", "status": "M", "added": 2, "removed": 1}, {"path": "docs/new.md", "status": "A", "added": 3, "removed": 0}], "added": 5, "removed": 1})
    assert one.lines[0].endswith("+5 −1") and one.lines[2].startswith(" › cart.py") and one.lines[2].endswith("+2 −1") and one.shows("docs/new.md  новый")
    assert one.wanted("session_diff") == [{"path": "cart.py", "id": "c"}]
    one.answer("session_diff", {"content": "--- a/cart.py\n+++ b/cart.py\n@@ -13,1 +13,2 @@\n-old\n" + "".join(f"+line {n}\n" for n in range(40))})
    assert one.shows("13 -  old") and one.shows("+  line 3") and one.shows("  ещё ") and not one.shows("--- a/cart.py")
    one.press("\r")
    assert one.lines[0] == "cart.py" and one.shows("line 20") and one.shows("ниже ещё")
    one.press("\x1b", pause=1)
    one.wait(0.1)
    assert one.lines[0].startswith("Изменения")
    # The agent has written more: the list is asked for anew.
    one.chat(status="running", changes={"count": 3, "added": 6, "removed": 1})
    assert len(one.wanted("session_changes")) == 2
    # What has no lines tells its size.
    one.answer("session_changes", {"files": [{"path": "0.jpg", "status": "A", "binary": True, "added": 0, "removed": 0, "old_bytes": 0, "new_bytes": 7065}], "added": 0, "removed": 0})
    assert one.lines[2].startswith(" › 0.jpg") and one.lines[2].endswith("6,9 КБ") and one.shows("Не текст")


NOTES = {"notes": [{"scope": "global", "title": "Коротко", "body": "Отвечать коротко.", "updated": "2026-12-27 10:00:00"}, {"scope": "project", "title": "Цены", "body": "Всегда в гривнах.", "updated": "2026-12-28 10:00:00"}],
         "past": [], "others": [], "project": "shop"}


def test_what_the_agent_remembers(desk):
    one = desk("/память")
    one.answer("memory", NOTES)
    assert one.shows("  Проект shop") and one.shows("  Обо мне и общее") and one.shows("› Цены") and hints(one).startswith("Enter изменить   Ctrl+N добавить   Del забыть")
    one.press("\r", " Без копеек.", "\r")
    assert one.wanted("memory")[-1] == {"action": "save", "scope": "project", "title": "Цены", "previous": "Цены", "body": "Всегда в гривнах. Без копеек.", "id": "c"}
    one.answer("memory", NOTES)
    one.press("\x1b[3~")
    assert one.wanted("memory")[-1] == {"action": "retire", "scope": "project", "title": "Цены", "id": "c"}
    one.answer("memory", {**NOTES, "notes": NOTES["notes"][:1], "past": [{"scope": "project", "title": "Цены", "body": "Всегда в гривнах.", "id": 7}]})
    assert one.shows("в «Прежних»") and hints(one).startswith("Del вернуть")
    one.press("\x1b[3~")
    assert one.wanted("memory")[-1] == {"action": "restore", "scope": "project", "past": 7, "id": "c"}
    one.answer("memory", NOTES)
    one.press("\x0e", "Сроки", "\r", "До пятницы.", "\r")
    assert one.wanted("memory")[-1] == {"action": "save", "scope": "project", "title": "Сроки", "body": "До пятницы.", "id": "c"}


LOCKS = {"enabled": True, "project": "/srv/shop", "rules": [{"id": "r1", "rule": ".env", "who": "ask", "programs": True, "hide": False, "source": "user", "met": 1}, {"id": "", "rule": "*.key", "who": "nobody", "source": ".aiignore", "met": 2}],
         "suggestions": ["prod.pem"]}


def test_files_are_closed_and_opened(desk):
    one = desk("/замки")
    one.answer("locks_view", {"enabled": False, "rules": [], "suggestions": []})
    assert one.shows("Замки   выключено")
    one.press("\r")
    assert one.wanted("locks_switch") == [{"on": True, "id": "c"}]
    one.answer("locks_switch", LOCKS)
    assert one.shows("  Закрыто") and one.shows("  Похоже на секреты") and one.shows("prod.pem   открыт")
    one.press("\x1b[B", "\x1b[C")
    assert one.wanted("locks_rule") == [{"lock": "r1", "programs": True, "hide": False, "who": "nobody", "id": "c"}]
    one.answer("locks_rule", LOCKS)
    one.press("\x1b[3~")
    assert one.shows("файл станет открыт любой модели") and one.wanted("locks_remove") == []
    one.press("\x1b[3~")
    assert one.wanted("locks_remove") == [{"lock": "r1", "id": "c"}]
    one.answer("locks_remove", LOCKS)
    one.press("\x1b[B", "\x1b[3~")
    assert one.shows("Это правило записано в файле .aiignore") and len(one.wanted("locks_remove")) == 1
    one.press("\x1b[B", "\r")
    assert one.wanted("locks_add") == [{"rule": "prod.pem", "id": "c"}]


def test_a_file_is_closed_by_the_command_itself(desk):
    one = desk("/замки .env")
    one.answer("locks_view", {"enabled": False, "rules": [], "suggestions": []})
    assert one.wanted("locks_switch") == [{"on": True, "id": "c"}] and one.wanted("locks_add") == [{"rule": ".env", "id": "c"}]


def test_a_secret_is_told_by_its_name_alone(desk):
    one = desk("/секреты пароль базы")
    one.answer("secrets_view", {"rows": []})
    one.press("hunter2hunter2")
    assert one.shows("Значение «пароль базы», его модель не увидит") and not one.shows("hunter2") and "hunter2" not in one.terminal.raw
    one.press("\r")
    assert one.wanted("secrets_save") == [{"name": "пароль базы", "value": "hunter2hunter2", "id": "c"}]
    one.answer("secrets_save", {"rows": [{"id": "s", "name": "пароль базы", "kind": "password", "source": "kept"}]})
    assert one.shows("пароль базы   пароль")
    one.press("\x1b[3~", "\x1b[3~")
    assert one.wanted("secrets_remove") == [{"secret": "s", "id": "c"}]


def test_documents_and_the_errors_of_the_app(desk, tmp_path):
    one = desk(f"/библиотека {tmp_path}")
    one.answer("library", {"docs": [], "folder": "/srv/shop"})
    assert one.wanted("library")[-1] == {"action": "choose_folder", "id": "c"} and one.paths["library"] == [tmp_path]
    one.answer("library", refused=Refused("The project library is switched off in Settings -> Research"))
    assert one.shows("✗ ")
    one.press("\x0e", "https://example.com/doc", "\r")
    assert one.wanted("library")[-1] == {"action": "add_url", "url": "https://example.com/doc", "id": "c"}
    one.answer("library", {"docs": [{"id": "d", "name": "doc", "status": "waiting", "pages": 0}], "folder": "/srv/shop"})
    one.wait(1.1)
    assert one.wanted("library")[-1] == {"action": "state", "id": "c"}  # it is being read: asked again until it is
    one.answer("library", {"docs": [{"id": "d", "name": "договор.pdf", "status": "ready", "pages": 12}], "folder": "/srv/shop"})
    assert one.shows("договор.pdf   разобран") and one.shows("12 стр.")
    one.press("\x0e", "нет такого.pdf", "\r")
    assert one.shows("Нет такого файла")


TASK = {"id": "morning", "name": "Утренний отчёт", "enabled": True, "prompt": "Собери отчёт", "repeat": "daily", "time": "09:00"}


def test_what_begins_by_itself(desk):
    from datetime import datetime, timedelta
    one = desk("/расписание", settings={"schedules": [TASK]})
    one.answer("schedules_state", {"enabled": True, "tasks": {"morning": {"next": (datetime.now() + timedelta(days=1)).replace(hour=9, minute=0).isoformat(), "last": "", "error": ""}}})
    assert one.shows("Утренний отчёт   завтра 09:00") and one.shows("каждый день")
    one.press("\r")
    assert one.wanted("save_settings") == [{"schedules": [{**TASK, "enabled": False}]}]
    one.press("\x12")
    assert one.wanted("schedule_run") == [{"id": "morning"}]


QUEUE = {"enabled": True, "tasks": [{"id": "t1", "title": "Проверь цены", "text": "Проверь цены", "status": "asking", "project": "shop", "chat": "k", "chat_there": True}, {"id": "t2", "title": "Тесты", "text": "Тесты", "status": "waiting", "project": "shop", "chat": ""}],
         "run": {"state": "running"}}


def test_tasks_one_after_another(desk):
    one = desk("/очередь прогони тесты")
    one.answer("queue", {"tasks": [], "run": {"state": "idle"}})
    assert one.wanted("queue")[-1] == {"action": "add", "text": "прогони тесты", "folder": "/srv/shop"}
    one.answer("queue", QUEUE)
    assert one.shows("Проверь цены   ждёт тебя") and one.lines[0].endswith("идёт") and "Ctrl+R остановить" in hints(one)
    one.press("\x12")
    assert one.wanted("queue")[-1] == {"action": "stop"}
    one.press("\x1b[B", "\x1b[3~")
    assert one.wanted("queue")[-1] == {"action": "remove", "id": "t2"}
    one.press("\x1b[A", "\r")
    assert one.wanted("get_session")[-1] == {"id": "k"} and one.talk.page is None


def test_watchers_rest_and_watch_again(desk):
    from sim_gui import i18n
    from sim_gui.services import watchers
    from sim_gui.watch_words import Words as Said
    one = desk("/дозорные")
    kept = watchers.clean({"name": "Новые счета", "source": {"kind": "folder", "folder": "/srv/bills", "mask": "*.txt"}, "match": "any", "when": [{"is": "new"}], "do": [{"do": "app"}], "every": 60})
    settings = type("Settings", (), {"values": {"language": "ru"}, "text": lambda _self, key: i18n.text("ru", key)})()
    said = Said(type("Bridge", (), {"settings": settings})()).all(kept)  # as the app says it (watch_hub.py)
    row = {**kept, "id": "w", "said": said, "paused": False, "state": {"trouble": None, "why": "", "started": True, "last": "march.txt"}}
    one.answer("watchers", {"watchers": [row]})
    assert one.shows("Новые счета   смотрит") and any(line.endswith("Папка, раз в минуту") for line in one.lines)
    assert one.shows("/srv/bills (*.txt)") and one.shows("Скажу, когда появится новое. Сейчас: march.txt") and one.shows("Сделать: Сообщить в приложении")
    assert not any(sign in line for line in one.lines for sign in "[]{}")
    one.press("\r")
    assert one.wanted("watchers")[-1] == {"action": "pause", "id": "w"}
    one.answer("watchers", {"watchers": [{**row, "paused": True}]})
    one.press("\r", "\x12", "\x1b[3~", "\x1b[3~")
    assert one.wanted("watchers")[-3:] == [{"action": "resume", "id": "w"}, {"action": "look", "id": "w"}, {"action": "remove", "id": "w"}]


def test_servers_and_skills(desk):
    one = desk("/mcp", settings={"use_mcp": False, "mcp_enabled": []})
    one.answer("catalog", {"mcp": [{"name": "network"}, {"name": "browser"}], "tools": {"mcp": {"network": {"tools": ["search", {"name": "fetch"}]}}}})
    assert one.shows("network   выключено") and one.shows("2 инструмента") and one.shows("search, fetch")
    one.press("\r")
    assert one.wanted("save_settings") == [{"mcp_enabled": ["network"], "use_mcp": True}]
    one.answer("save_settings", {**SETTINGS, "use_mcp": True, "mcp_enabled": ["network"]})
    assert one.shows("network   включено")
    one = desk("/skills")
    one.answer("skills", [{"name": "sql-tuning", "description": "Speeds up queries", "overridden": False}])
    one.answer("skills", [{"name": "sql-tuning", "description": "Speeds up queries", "overridden": False}])
    one.press("\r")
    assert one.talk.page is None and one.talk.field.text == "/sql-tuning "


def test_the_instructions_are_written_in_the_users_editor(desk, monkeypatch, tmp_path):
    one = desk("/правила", project=str(tmp_path))
    one.answer("instructions", {"content": "# Правила\n\nПиши коротко.\n"})
    assert one.shows("Пиши коротко.") and hints(one).startswith("Enter править")
    called = []
    monkeypatch.setenv("VISUAL", "micro -x")
    monkeypatch.setattr(lists.subprocess, "call", lambda command: called.append(command))
    monkeypatch.setattr(one.talk, "lend", lambda work: work())
    one.press("\r")
    assert called == [["micro", "-x", str(tmp_path / "AGENTS.md")]] and len(one.wanted("instructions")) == 2


def test_tokens_and_money(desk):
    one = desk("/расходы", messages=[CHAT["messages"][0], answer("Готово.", usage={"read": 25000, "written": 2450, "cost": 0.0123})])
    one.answer("chat_stats", {"total": {"turns": 40, "read": 2500000, "written": 245000, "seconds": 4000, "cost": 1.234}, "by_day": [{"turns": 4, "read": 25000, "written": 2450, "seconds": 80, "cost": 0.0}]})
    assert one.shows("Этот чат   1 ход, прочитано 25K, написано 2,4K токенов, 4 с, $0,0123") and one.shows("30 дней    40 ходов") and one.shows("$1,23")


def test_help_names_every_command(desk):
    one = desk("/помощь")
    seen = set(one.lines)
    for _ in range(4):
        one.press("\x1b[6~")
        seen |= set(one.lines)
    from sim_gui.console.commands import COMMANDS, names
    for name, own in names(one.talk.words).items():
        assert any(line.split()[:2] == [f"/{own}", f"/{name}"] for line in seen), name
    assert len(COMMANDS) == len(names(one.talk.words))
