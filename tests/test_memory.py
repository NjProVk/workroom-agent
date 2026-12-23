"""The notebook that keeps terms, origins and a past (services/notebook.py): an old one opens and loses nothing."""
from contextlib import closing
from datetime import date, timedelta
import json
import sqlite3
import threading

import pytest

from sim_gui.services.notebook import TASK, Notebook, alike, keep_private, project_mark, project_notebook, projects

YESTERDAY, TOMORROW = ((date.today() + timedelta(days=days)).isoformat() for days in (-1, 1))


def titles(book):
    return sorted(note["title"] for note in book.all())


def old_notebook(folder):
    """As the version before this one made it."""
    with closing(sqlite3.connect(folder / "notebook.sqlite3")) as db, db:
        db.execute("CREATE TABLE notes (title TEXT PRIMARY KEY, body TEXT NOT NULL, updated TEXT DEFAULT CURRENT_TIMESTAMP)")
        db.execute("INSERT INTO notes VALUES ('Город', 'Живёт в Гданьске', '2026-03-04 10:00:00')")
    return Notebook(folder)


def old_version(folder, statement, values=()):
    """What the version before this one asks of the same file."""
    with closing(sqlite3.connect(folder / "notebook.sqlite3")) as db, db:
        return db.execute(statement, values).fetchall()


def test_an_old_notebook_opens_whole_and_the_old_version_still_reads_it(tmp_path):
    note, = old_notebook(tmp_path).all()
    assert (note["title"], note["body"], note["updated"]) == ("Город", "Живёт в Гданьске", "2026-03-04 10:00:00")
    assert (note["until"], note["used"], note["project"], note["private"]) == ("", 0, "", 0)
    Notebook(tmp_path).save("Отпуск", "До 10 января", until=TOMORROW)
    assert old_version(tmp_path, "SELECT title, body, updated FROM notes WHERE title='Город'") == [("Город", "Живёт в Гданьске", "2026-03-04 10:00:00")]
    # The old version writes, and what it knows nothing of stays.
    old_version(tmp_path, "INSERT INTO notes (title,body) VALUES (?,?) ON CONFLICT(title) DO UPDATE SET body=excluded.body, updated=CURRENT_TIMESTAMP",
                ("Отпуск", "До 11 января"))
    note = Notebook(tmp_path).get("Отпуск")
    assert note["body"] == "До 11 января" and note["until"] == TOMORROW


def test_a_note_keeps_its_term_and_origin_through_edits_and_a_new_name(tmp_path):
    book = Notebook(tmp_path)
    book.save("Отпуск", "Уехал", until=TOMORROW, origin={"project": "atlas", "chat": "c1", "author": "agent"})
    book.save("Отпуск", "Уехал на море", origin={"project": "other", "chat": "c2", "author": "user"})
    book.edit("Отпуск", new="Вернётся нескоро", new_title="Море")
    note, = book.all()
    assert note["title"] == "Море" and note["body"] == "Уехал на море\nВернётся нескоро"
    assert (note["until"], note["project"], note["chat"], note["author"]) == (TOMORROW, "atlas", "c1", "agent")
    book.save("Море", "Дома", until="")
    assert book.get("Море")["until"] == ""
    with pytest.raises(ValueError):
        book.save("Море", "x", until="когда-нибудь")


def test_an_agent_does_not_see_what_is_over_or_not_for_its_chat(tmp_path):
    book = Notebook(tmp_path)
    book.save("Всегда", "a")
    book.save("Сегодня", "a", until=date.today().isoformat())
    book.save("Вчера", "a", until=TOMORROW)
    book.set("Вчера", until=YESTERDAY)
    book.save("Задача", "a", until=TASK, origin={"chat": "one"})
    book.save("Не здесь", "a")
    book.set("Не здесь", not_here=json.dumps({project_mark(tmp_path / "atlas"): "atlas"}))
    one, two = (Notebook(tmp_path, chat=chat, place=project_mark(tmp_path / place)) for chat, place in (("one", "atlas"), ("two", "other")))
    assert titles(one) == sorted(["Всегда", "Сегодня", "Задача"]) == sorted(one.titles())
    assert titles(two) == sorted(["Всегда", "Сегодня", "Не здесь"]) and two.get("Задача") is None and two.search("Задача") == []
    assert len(book.all()) == 5  # the user sees them all
    with pytest.raises(ValueError):
        two.save("Задача", "of another chat")  # another chat's note is not written over
    assert book.get("Задача")["body"] == "a"


def test_what_is_put_by_waits_in_the_past_and_comes_back(tmp_path):
    book = Notebook(tmp_path)
    book.save("Город", "Гданьск", origin={"project": "atlas"})
    assert book.retire("Город", "user") and not book.retire("Город", "user") and book.all() == []
    past, = book.past()
    assert (past["title"], past["body"], past["reason"], past["project"]) == ("Город", "Гданьск", "user", "atlas")
    book.save("Город", "Краков")
    assert book.restore(past["id"]) == "Город (2)"  # the name is taken meanwhile: both stay
    assert titles(book) == ["Город", "Город (2)"] and book.past() == []
    with pytest.raises(ValueError):
        book.restore(past["id"])
    book.retire("Город (2)", "agent")
    book.forget(book.past()[0]["id"])
    assert book.past() == [] and titles(book) == ["Город"]


def test_terms_end_by_themselves_and_the_past_is_forgotten_after_its_days(tmp_path):
    book = Notebook(tmp_path)
    for title, until, chat in (("Всегда", "", ""), ("Вышел срок", YESTERDAY, ""), ("Живой чат", TASK, "here"), ("Чата нет", TASK, "gone")):
        book.save(title, "a", origin={"chat": chat})
        book.set(title, until=until)
    book.settle(alive={"here"}, days=30)
    assert titles(book) == ["Всегда", "Живой чат"]
    assert {row["title"]: row["reason"] for row in book.past()} == {"Вышел срок": "date", "Чата нет": "task"}
    # Brought back, it is not taken away again at once.
    for row in book.past():
        book.restore(row["id"])
    book.settle(alive={"here"}, days=30)
    assert len(book.all()) == 4 and book.past() == []
    book.retire("Всегда", "user")
    old_version(tmp_path, "UPDATE past SET gone=datetime('now', '-31 days')")
    book.settle(alive={"here"}, days=30)
    assert book.past() == [] and "Всегда" not in titles(book)


def test_a_note_moves_between_the_notebooks_whole(tmp_path):
    book, other = Notebook(tmp_path), project_notebook(tmp_path, tmp_path / "atlas")
    book.save("Сборка", "pytest", until=TOMORROW, origin={"chat": "c1"})
    book.count_use("Сборка")
    book.move("Сборка", other)
    note, = other.all()
    assert book.all() == [] and (note["until"], note["chat"], note["used"]) == (TOMORROW, "c1", 1)
    book.save("Сборка", "make")
    with pytest.raises(ValueError):
        book.move("Сборка", other)
    assert book.get("Сборка")["body"] == "make" and other.get("Сборка")["body"] == "pytest"
    assert [(name, titles(row)) for name, row in projects(tmp_path)] == [("atlas", ["Сборка"])]


def test_a_text_the_agent_replaced_whole_is_kept_once(tmp_path):
    book = Notebook(tmp_path)
    for body in ("один", "два", "два", "три"):
        book.save("План", body, keep=True)
    assert [(row["title"], row["body"], row["reason"]) for row in book.past()] == [("План", "два", "agent")]


def test_the_mark_of_a_private_note_goes_with_it(tmp_path):
    """The list knows it by its title alone (engine/lock_guard.py)."""
    listed = tmp_path / "locks" / "private-notes.json"
    listed.parent.mkdir()
    listed.write_text(json.dumps(["База"]), encoding="utf-8")
    book, other = Notebook(tmp_path), project_notebook(tmp_path, tmp_path / "atlas")
    book.save("База", "секрет")
    keep_private(tmp_path, [book, other])
    book.edit("База", new_title="Как зайти")
    book.move("Как зайти", other)
    other.retire("Как зайти", "user")
    other.restore(other.past()[0]["id"])
    keep_private(tmp_path, [book, other])
    assert other.get("Как зайти")["private"] and set(json.loads(listed.read_text(encoding="utf-8"))) == {"База", "Как зайти"}


def test_many_write_at_once(tmp_path):
    """Chats and the window are processes of their own; the first of them meets an old notebook."""
    old_notebook(tmp_path)
    wrong = []

    def work(number):
        try:
            book = Notebook(tmp_path)
            for step in range(8):
                book.save(f"{number}-{step}", "a")
                book.count_use("Город")
            book.retire(f"{number}-0", "user")
        except Exception as exc:
            wrong.append(exc)
    threads = [threading.Thread(target=work, args=(number,)) for number in range(6)]
    [thread.start() for thread in threads]
    [thread.join() for thread in threads]
    book = Notebook(tmp_path)
    assert not wrong and len(book.all()) == 1 + 6 * 7 and len(book.past()) == 6 and book.get("Город")["used"] == 48


def test_two_processes_meet_an_old_notebook_together(tmp_path, monkeypatch):
    """Both see that it lacks the new columns before either has added them."""
    old_notebook(tmp_path)
    missing, both, wrong = Notebook.missing, threading.Barrier(2), []

    def look(db):
        found = missing(db)
        if not db.in_transaction:
            both.wait(10)
        return found
    monkeypatch.setattr(Notebook, "missing", staticmethod(look))

    def work():
        try:
            Notebook(tmp_path).connect().close()
        except Exception as exc:
            wrong.append(exc)
    threads = [threading.Thread(target=work) for _ in range(2)]
    [thread.start() for thread in threads]
    [thread.join() for thread in threads]
    monkeypatch.undo()
    assert not wrong and Notebook(tmp_path).get("Город")["until"] == ""


@pytest.mark.parametrize("one, two, same", [
    (("Город", "Пользователь живёт в Гданьске"), ("Где живёт", "Пользователь живёт в Кракове"), True),
    (("Запуск тестов", "Тесты идут командой pytest -q"), ("Тесты atlas", "Запуск тестов: make test"), True),
    (("Build server", "The build server listens on port 8080"), ("Build server port", "The build server is on port 9090"), True),
    (("Отчёты", "Любит короткие отчёты без вступления"), ("Стиль отчётов", "Отчёты любит подробные, со вступлением"), True),
    (("Город", "Пользователь живёт в Гданьске"), ("Язык", "Пользователь пишет по-русски"), False),
    (("Запуск тестов", "Тесты идут командой pytest -q"), ("Сборка", "Собирать командой make build"), False),
    (("Браузер MCP", "load_page бывает медленным"), ("Электросеть", "ДТЭК, очередь 3.2"), False),
    (("Предпочтения", "Отвечать кратко"), ("Компьютер", "RTX 4090, 64 ГБ памяти"), False),
])
def test_two_notes_of_one_thing_are_told_from_two_of_different_ones(one, two, same):
    notes = [{"title": one[0], "body": one[1]}]
    assert bool(alike(notes, *two)) is same
    assert alike(notes, *one) == notes
