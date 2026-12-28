"""A damaged database of the app's own: what can be read of it goes on, the rest comes from its copy, nothing is thrown away."""
from __future__ import annotations

from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import threading
import time

import pytest

from agent_sim.core import folders
from sim_gui.services import kept_base
from sim_gui.services.store import Store


def chat(name, text="", words=400):
    return {"id": name, "title": name.title(), "project": "F:/work/shop", "created": "2026-12-01", "updated": f"2026-12-{10 + len(name)}", "pinned": False,
            "archived": False, "messages": [{"id": "m", "role": "user", "text": (text or name + " ") * words}], "stats": {}, "options": {}, "status": "idle"}


def names(store):
    return sorted(row["id"] for row in store.list())


@pytest.fixture
def data(tmp_path):
    """Forty chats, a copy of yesterday, and two changes since: a new chat, and one put in the trash."""
    store = Store(tmp_path)
    for number in range(40):
        store.save(chat(f"chat-{number:02}"))
    store.keep_note({"id": "n1", "made": "2026-12-20", "text": "a note"})
    copy = store.backup(tmp_path / "backups", 7)
    copy.rename(copy.with_name("sessions-2026-12-27.sqlite3"))
    store.save(chat("newest"))
    store.trash("chat-07")
    store.close()
    return tmp_path


EVERY = [f"chat-{number:02}" for number in range(40) if number != 7]


def spoil(path, at, much):
    raw = bytearray(path.read_bytes())
    raw[at:at + much] = b"\0" * len(raw[at:at + much])
    path.write_bytes(raw)


def aside(data):
    return list(data.glob("sessions.damaged-*.sqlite3"))


def test_a_file_cut_short_gives_what_is_left_of_it_and_the_copy_the_rest(data):
    path = data / "sessions.sqlite3"
    path.write_bytes(path.read_bytes()[:path.stat().st_size // 2])
    before = path.read_bytes()
    store = Store(data)
    have = names(store)
    assert [name for name in have if name != "newest" and name != "chat-07"] == EVERY
    assert store.mended["copy"].name == "sessions-2026-12-27.sqlite3" and store.mended["copied"]["sessions"] > 5
    assert [one.read_bytes() for one in aside(data)] == [before]  # nothing was thrown away
    store.save(chat("after"))
    store.close()
    again = Store(data)
    assert "after" in names(again) and again.mended is None and not list(data.glob("*.new*")) + list(data.glob("*.mending*"))
    again.close()


def test_a_bad_place_inside_costs_no_chat_that_can_be_read(data):
    path = data / "sessions.sqlite3"
    raw = path.read_bytes()
    spoil(path, raw.index(b"chat-20 chat-20 chat-20") // 4096 * 4096, 4096)  # a page of one chat's words
    store = Store(data)
    assert names(store) == sorted([*EVERY, "newest"]) and store.mended["copied"]["sessions"] <= 2
    assert [row["id"] for row in store.trashed()] == ["chat-07"]  # it does not come back into the list with the copy
    assert store.get("chat-20")["messages"][0]["text"] == "chat-20 " * 400
    store.close()


@pytest.mark.parametrize("start", [b"\0" * 100, b"not a database at all, just some words" * 3])
def test_a_file_that_is_no_database_any_more_comes_from_the_copy(data, start):
    path = data / "sessions.sqlite3"
    path.write_bytes(start + path.read_bytes()[len(start):])
    store = Store(data)
    assert names(store) == [f"chat-{number:02}" for number in range(40)] and [row["text"] for row in store.notes()] == ["a note"]
    store.close()


def test_one_unreadable_chat_does_not_take_the_others_along(data):
    with closing(sqlite3.connect(data / "sessions.sqlite3")) as base, base:
        base.execute("UPDATE sessions SET data = substr(data, 1, 900) WHERE id = 'chat-03'")
        base.execute("UPDATE sessions SET data = json_remove(data, '$.messages') WHERE id = 'chat-04'")
        base.execute("UPDATE sessions SET data = 'x' WHERE id = 'newest'")
        base.execute("INSERT INTO drafts VALUES ('chat-05', '{\"text\": \"typed')")
        base.execute("INSERT INTO drafts VALUES ('chat-06', '{\"text\": \"typed\"}')")
    store = Store(data)
    assert names(store) == EVERY and store.mended["copied"] == {"sessions": 2}
    assert store.get("chat-03")["messages"][0]["text"] and store.drafts() == {"chat-06": {"text": "typed"}}
    store.close()


def test_without_a_copy_it_begins_with_what_can_be_read(data):
    (data / "backups" / "sessions-2026-12-27.sqlite3").unlink()
    path = data / "sessions.sqlite3"
    path.write_bytes(b"no")
    store = Store(data)
    assert names(store) == [] and store.mended["copy"] is None and [one.read_bytes() for one in aside(data)] == [b"no"]
    store.save(chat("first"))
    assert names(store) == ["first"]
    store.close()


def test_a_database_another_program_holds_is_not_taken_for_a_damaged_one(data):
    with closing(sqlite3.connect(data / "sessions.sqlite3", isolation_level=None)) as other:
        other.execute("PRAGMA journal_mode=DELETE")
        other.execute("BEGIN EXCLUSIVE")
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            Store(data)
    assert not aside(data)


def test_a_damaged_base_is_not_copied_over_the_good_copies(data):
    store = Store(data)
    store.list()
    spoil(data / "sessions.sqlite3", 8 * 4096, 4096)
    assert store.backup(data / "backups", 1) is None and [one.name for one in (data / "backups").iterdir()] == ["sessions-2026-12-27.sqlite3"]
    store.close()
    again = Store(data)  # found out at the copy: put right at the next start, though the chats themselves can be read
    again.list()
    assert again.mended and kept_base.whole(data / "sessions.sqlite3")
    again.close()


class Scanner(threading.Thread):
    """What an antivirus or the system's search does: it opens a file that has just been written, and holds it for a while."""
    def __init__(self, path, hold):
        super().__init__(daemon=True)
        self.path, self.hold, self.seen, self.over = path, hold, False, False
        self.start()

    def run(self):
        while not self.over:
            try:
                with open(max(self.path.parent.glob(self.path.name + "*[!lm]"), key=lambda one: one.stat().st_mtime_ns, default=self.path), "rb"):
                    self.seen = True
                    time.sleep(self.hold)
                    return
            except OSError:
                time.sleep(0.0005)


@pytest.mark.skipif(os.name != "nt", reason="only Windows holds back a file that is open")
@pytest.mark.parametrize("marked", [False, True])
def test_the_base_is_in_its_place_though_the_new_one_is_held(data, monkeypatch, marked):
    path = data / "sessions.sqlite3"
    if marked:
        (data / "sessions.sqlite3.damaged").touch()
    else:
        path.write_bytes(b"\0" * 4096 + path.read_bytes()[4096:])
    before = path.read_bytes()
    monkeypatch.setattr(kept_base, "PATIENCE", 0.2)
    eye = Scanner(data / "sessions.sqlite3.new", 1.5)
    if marked:
        store = Store(data)  # as it is, and tried again
        assert names(store) == sorted([*EVERY, "newest"]) and store.suspected.exists()
        store.close()
    else:
        with pytest.raises(PermissionError):
            Store(data)
        assert path.read_bytes() == before and not aside(data)
    assert eye.seen
    eye.join()
    monkeypatch.setattr(kept_base, "PATIENCE", 10)
    eye = Scanner(data / "sessions.sqlite3.new", 0.6)  # held for a moment: waited for
    store = Store(data)
    assert set(EVERY) - {"chat-07"} <= set(names(store)) and store.mended and eye.seen
    store.close()


@pytest.mark.parametrize("there", [True, False])
def test_an_emptied_base_comes_from_the_copy_and_pushes_no_copy_out(data, there):
    path = data / "sessions.sqlite3"
    path.write_bytes(b"") if there else path.unlink()
    store = Store(data)
    assert len(names(store)) == 40 and store.mended["copied"]["sessions"] == 40 and store.mended["aside"] is None and not aside(data)
    store.close()
    new = data / "new"  # an app that begins today
    store = Store(new)
    assert names(store) == [] and store.mended is None
    for day in range(1, 10):
        (new / "backups").mkdir(exist_ok=True)
        kept_base.copy(data / "sessions.sqlite3" if day < 9 else store.path, new / "backups" / f"sessions-2026-11-{day:02}.sqlite3")
    store.backup(new / "backups", 3)
    assert len(list((new / "backups").glob("sessions-2026-11-*"))) == 9  # today's has no chat in it
    store.close()


def test_a_chat_deleted_for_good_does_not_come_back_with_the_copy(data):
    store = Store(data)
    for name in ("chat-03", "chat-04"):
        store.trash(name)
        store.purge(name)
    store.drop_note("n1")
    store.connection.execute("UPDATE sessions SET data=substr(data, 1, 300) WHERE id='chat-20'")
    store.connection.commit()
    store.close()
    store = Store(data)
    assert names(store) == sorted([*(set(EVERY) - {"chat-03", "chat-04"}), "newest"]) and store.notes() == []
    assert store.mended["copied"] == {"sessions": 1}
    store.close()


def test_what_the_last_copy_lacks_comes_from_the_one_before(data):
    last = data / "backups" / "sessions-2026-12-27.sqlite3"
    raw = last.read_bytes()
    last.with_name("sessions-2026-12-26.sqlite3").write_bytes(raw)
    last.write_bytes(raw[:len(raw) // 3])
    path = data / "sessions.sqlite3"
    path.write_bytes(path.read_bytes()[:path.stat().st_size // 4])
    store = Store(data)
    assert set(EVERY) <= set(names(store))
    store.close()


def test_a_memory_that_is_gone_comes_back_and_a_deleted_course_does_not(tmp_path):
    from sim_gui.services.notebook import Notebook
    data, folder = tmp_path / "data", tmp_path / "data" / "backups"
    book = Notebook(data)
    with closing(book.connect()) as base, base:
        base.execute("INSERT INTO notes (title, body) VALUES ('Mugs', 'counted')")
    course = data / "study" / "c1" / "progress.sqlite3"
    course.parent.mkdir(parents=True)
    course.write_bytes(book.path.read_bytes())
    kept_base.copy_others(data, folder, 7)
    folders.remove(course.parent)
    for harm in (book.path.unlink, lambda: book.path.write_bytes(b"")):
        harm()
        assert [which for which, _said in kept_base.mend_others(data, folder)] == [book.path]
        assert [note["title"] for note in book.all()] == ["Mugs"] and not course.parent.exists()


def test_a_base_that_cannot_be_put_right_now_is_opened_as_it_is(data, monkeypatch):
    (data / "sessions.sqlite3.damaged").touch()
    with monkeypatch.context() as patch:
        patch.setattr(kept_base, "mend", lambda *_args, **_more: (_ for _ in ()).throw(OSError(28, "No space left on device")))
        store = Store(data)
        assert names(store) == sorted([*EVERY, "newest"]) and store.suspected.exists()  # and it is tried again
        store.close()
    store = Store(data)
    assert store.mended and not store.suspected.exists()
    store.close()


def test_memory_and_studies_have_copies_and_come_back_from_them(tmp_path):
    from sim_gui.services.notebook import Notebook
    data, folder = tmp_path / "data", tmp_path / "data" / "backups"
    books = [Notebook(data), Notebook(data / "projects" / "shop")]
    for book in books:
        with closing(book.connect()) as base, base:
            base.executemany("INSERT INTO notes (title, body) VALUES (?, ?)", [(f"Fact {number}", "body " * 200) for number in range(60)])
    kept_base.copy_others(data, folder, 7)
    (day,) = folder.iterdir()
    assert sorted(path.relative_to(day).as_posix() for path in day.rglob("*") if path.is_file()) == ["notebook.sqlite3", "projects/shop/notebook.sqlite3"]
    assert kept_base.mend_others(data, folder) == []
    path = books[1].path
    path.write_bytes(path.read_bytes()[:path.stat().st_size // 2])
    with pytest.raises(sqlite3.DatabaseError):
        books[1].all()
    ((which, said),) = kept_base.mend_others(data, folder)
    assert which == path and said["copied"]["notes"] and len(books[1].all()) == 60 == len(books[0].all())
    for number in range(9):
        (folder / f"memory-and-study-2026-11-0{number + 1}").mkdir()
    kept_base.copy_others(data, folder, 3)
    assert sorted(one.name for one in folder.iterdir()) == ["memory-and-study-2026-11-08", "memory-and-study-2026-11-09", day.name]


# In the app -----------------------------------------------------------------------------------------------------------------
from PySide6.QtCore import QCoreApplication  # noqa: E402
from playwright.sync_api import expect  # noqa: E402

from sim_gui.bridge import Bridge  # noqa: E402
from sim_gui.services.settings import Settings  # noqa: E402
from test_frontend import page  # noqa: F401,E402 (fixture)
from test_qt_bridge import spin_until  # noqa: E402


def opened(data):
    """The app on this data, with its page: the bridge, what the page heard, and its answers."""
    app = QCoreApplication.instance() or QCoreApplication([])
    settings = Settings(data)
    settings.save({"default_project": str(data), "language": "ru"})
    bridge, heard, said = Bridge(settings), [], {}
    bridge.changed.connect(lambda raw: heard.append(json.loads(raw)))
    bridge.response.connect(lambda raw: said.update({json.loads(raw)["id"]: json.loads(raw)}))
    bridge.request(json.dumps({"id": "b", "method": "bootstrap", "args": {}}))
    return app, bridge, heard, said


def toasts(heard):
    return [row["payload"] for row in heard if row["type"] == "toast"]


def test_the_app_opens_on_a_damaged_base_and_says_what_became_of_it(data):
    path = data / "sessions.sqlite3"
    path.write_bytes(path.read_bytes()[:path.stat().st_size // 2])
    app, bridge, heard, said = opened(data)
    try:
        assert set(EVERY) <= set(bridge.sessions) and {row["id"] for row in said["b"]["result"]["sessions"]} == set(bridge.sessions)
        spin_until(app, lambda: toasts(heard))
        (words,) = toasts(heard)
        assert words["text"].startswith("Чаты: база была повреждена, приложение её починило. Уцелело записей: ") and "из копии за 2026-12-27: " in words["text"]
        assert words["text"].endswith("Того, что появилось после копии, может не хватать. Повреждённый файл отложен в папке данных.")
    finally:
        bridge.close()
    app, bridge, heard, said = opened(data)
    try:
        spin_until(app, lambda: not bridge.tasks)
        assert not bridge.untold and not toasts(heard)  # said once
    finally:
        bridge.close()


def test_a_base_damaged_while_the_app_works_is_told_of_and_put_right_at_the_next_start(data):
    app, bridge, heard, said = opened(data)
    try:
        spin_until(app, lambda: not bridge.tasks)
        bridge.store.connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        bridge.store.connection.execute("PRAGMA cache_size=0")
        with closing(sqlite3.connect(data / "sessions.sqlite3")) as base:
            root = base.execute("SELECT rootpage FROM sqlite_master WHERE name='trash'").fetchone()[0]
        spoil(data / "sessions.sqlite3", (root - 1) * 4096, 4096)
        bridge.request(json.dumps({"id": "t", "method": "trash", "args": {}}))
        assert said["t"]["error"] and said["t"]["wrong"]["key"] == "baseDamaged"
        assert bridge.store.suspected.exists()
    finally:
        bridge.close()
    app, bridge, heard, said = opened(data)
    try:
        assert not bridge.store.suspected.exists() and kept_base.whole(data / "sessions.sqlite3")
        # The trash itself was lost: what was in it is in the copy made at this morning's start.
        assert sorted(bridge.sessions) == sorted([*EVERY, "newest"]) and [row["id"] for row in bridge.store.trashed()] == ["chat-07"]
    finally:
        bridge.close()


def test_a_damaged_memory_is_put_right_at_the_start(tmp_path):
    from sim_gui.services.notebook import Notebook
    data = tmp_path / "data"
    book = Notebook(data)
    with closing(book.connect()) as base, base:
        base.executemany("INSERT INTO notes (title, body) VALUES (?, ?)", [(f"Fact {number}", "body " * 200) for number in range(60)])
    kept_base.copy_others(data, data / "backups", 7)
    book.path.write_bytes(b"\0" * 5000)
    app, bridge, heard, _said = opened(data)
    try:
        spin_until(app, lambda: toasts(heard))
        assert "Память: база была повреждена" in toasts(heard)[0]["text"] and len(book.all()) == 60
    finally:
        bridge.close()


def test_the_page_keeps_the_word_about_it_until_it_is_closed(page):  # noqa: F811
    page.clock.install()
    page.evaluate("() => { window.__fixture.send('toast', { text: 'Чаты: база была повреждена' }); window.__fixture.send('toast', 'Не вышло'); }")
    words = page.locator("#toasts .toast", has_text="Чаты: база была повреждена")
    words.hover()
    page.mouse.move(5, 5)
    page.clock.run_for(60_000)
    expect(page.locator("#toasts .toast")).to_have_count(1)
    words.get_by_role("button", name="Открыть папку данных").click()
    expect(words).to_have_count(0)
    page.wait_for_function("window.__fixture.calls.some((call) => call.method === 'open_data')")


def test_memory_that_cannot_be_read_says_so_in_its_window(page):  # noqa: F811
    page.evaluate("() => { window.__fixtureReply = (method) => method === 'memory' ? { error: 'x', wrong: { key: 'baseDamaged', values: {} } } : undefined; }")
    page.evaluate("() => document.querySelector('[data-action=\"notebook\"]').click()")
    expect(page.locator("#memory-body .connection-result")).to_contain_text("База данных приложения повреждена. Закрой приложение и открой снова")
