"""The user's own notes (notes_hub.py, services/store.py): pieces of chats and words of their own, which no model is given."""
import json
import sqlite3

import pytest

from sim_gui.services.store import Store
from test_qt_bridge import bridge_with_chat, spin_until


class Desk:
    def __init__(self, folder):
        self.folder, project = folder, folder / "atlas"
        project.mkdir(parents=True)
        self.app, self.bridge, self.session = bridge_with_chat(folder, {})
        self.session.update(project=str(project), title="Why the build is slow", messages=[
            {"id": "u1", "role": "user", "text": "Why?"}, {"id": "a1", "role": "assistant", "complete": True, "blocks": [{"type": "content", "text": "Split the tests in five."}]}])
        self.bridge.settings.values["default_project"] = str(project)
        self.answers = []
        self.bridge.response.connect(lambda raw: self.answers.append(json.loads(raw)))

    def ask(self, action, **args):
        self.answers.clear()
        self.bridge.request(json.dumps({"id": "n", "method": "notes", "args": {"action": action, **args}}))
        spin_until(self.app, lambda: self.answers)
        answer = self.answers.pop()
        if answer.get("error"):
            raise ValueError(answer["error"])
        return answer["result"]

    def keep(self, text="Split the tests in five.", **more):
        return self.ask("add", text=text, chat=self.session["id"], message="a1", **more)["note"]

    def chat(self, project, title="Another"):
        (self.folder / project).mkdir(exist_ok=True)
        session = self.bridge.store.create(str(self.folder / project), {})
        session["title"] = title
        self.bridge.sessions[session["id"]] = session
        return session

    def texts(self, **scope):
        return [row["text"] for row in self.ask("list", **scope)["notes"]]


@pytest.fixture
def desk(tmp_path):
    made = Desk(tmp_path)
    yield made
    made.bridge.close()


def test_a_piece_of_a_chat_is_kept_with_where_it_came_from(desk):
    note = desk.keep("  Split the tests in five.\n")
    assert note["text"] == "Split the tests in five." and note["project"] == "atlas" and note["everywhere"] is False and note["made"]
    assert note["chat"] == {"id": desk.session["id"], "message": "a1", "title": "Why the build is slow"}
    view = desk.ask("list", chat=desk.session["id"], scope="chat")
    assert [row["id"] for row in view["notes"]] == [note["id"]] and view["total"] == 1 and view["project"] == "atlas"
    # The chat was renamed since: the note says its name of today.
    desk.session["title"] = "The slow build"
    assert desk.ask("list", chat=desk.session["id"], scope="chat")["notes"][0]["chat"]["title"] == "The slow build"


def test_what_is_written_among_a_chats_notes_is_that_chats(desk):
    note = desk.ask("add", text="My own words", chat=desk.session["id"], scope="chat")["note"]
    assert note["chat"] == {"id": desk.session["id"], "message": "", "title": "Why the build is slow"}
    assert desk.texts(chat=desk.session["id"], scope="chat") == ["My own words"]
    assert desk.ask("add", text="Of no chat", scope="chat")["note"]["chat"] is None  # none is open


def test_a_note_stays_in_its_project_until_it_is_shown_in_all(desk):
    other = desk.chat("shop")
    note = desk.keep()
    own = desk.ask("add", text="Ask about the old address", chat=desk.session["id"])["note"]  # written in the window: of no message
    assert own["chat"] is None and own["project"] == "atlas"
    assert desk.texts(chat=desk.session["id"], scope="project") == ["Ask about the old address", "Split the tests in five."]
    assert desk.texts(chat=other["id"], scope="project") == []
    assert desk.ask("everywhere", note=note["id"], on=True)["note"]["everywhere"] is True
    assert desk.texts(chat=other["id"], scope="project") == ["Split the tests in five."]
    row, = desk.ask("list", chat=other["id"], scope="project")["notes"]
    assert row["project"] == "atlas"  # it is still the note of its own project
    desk.ask("everywhere", note=note["id"], on=False)
    assert desk.texts(chat=other["id"], scope="project") == []
    assert len(desk.texts(chat=other["id"], scope="all")) == 2
    # With no chat open it is the project of the next one.
    assert len(desk.texts(scope="project")) == 2 and desk.texts(scope="chat") == []


def test_a_chat_on_a_branch_keeps_its_notes_in_the_project_itself(desk):
    branch = desk.chat("atlas-branch")
    branch["worktree"] = {"project": desk.session["project"], "branch": "try"}
    desk.ask("add", text="From the branch", chat=branch["id"])
    assert desk.texts(chat=desk.session["id"], scope="project") == ["From the branch"]


def test_a_note_outlives_its_chat_and_its_message(desk):
    desk.keep()
    desk.session["messages"].pop()
    note, = desk.ask("list", scope="all")["notes"]
    assert note["chat"]["id"] == desk.session["id"] and note["chat"]["message"] == ""  # to the chat, to no place in it
    desk.bridge.sessions.pop(desk.session["id"])
    note, = desk.ask("list", scope="all")["notes"]
    assert note["chat"] == {"id": "", "message": "", "title": "Why the build is slow"}


def test_words_are_changed_taken_away_and_given_back(desk):
    first, second = desk.keep("One"), desk.keep("Two")
    assert desk.ask("edit", note=first["id"], text="One, better")["note"]["text"] == "One, better"
    assert desk.texts(scope="all") == ["Two", "One, better"]  # it stays where it was
    desk.ask("remove", note=second["id"])
    assert desk.texts(scope="all") == ["One, better"]
    assert desk.ask("back", note=second["id"])["note"] == second
    assert desk.texts(scope="all") == ["Two", "One, better"]
    for wrong in ({"action": "edit", "note": "gone", "text": "x"}, {"action": "remove", "note": "gone"}, {"action": "everywhere", "note": "gone"}, {"action": "back", "note": "gone"}):
        with pytest.raises(ValueError, match="noteLost"):
            desk.ask(**wrong)
    for empty in ("", "  \n "):
        with pytest.raises(ValueError, match="noteEmpty"):
            desk.ask("add", text=empty)
        with pytest.raises(ValueError, match="noteEmpty"):
            desk.ask("edit", note=first["id"], text=empty)


def test_notes_of_one_moment_keep_their_order(desk, monkeypatch):
    """A clock may stand still for some milliseconds: a note had back came before those written after it."""
    monkeypatch.setattr("sim_gui.notes_hub.now", lambda: "2026-12-25T10:00:00+00:00")
    notes = [desk.keep(text) for text in ("One", "Two", "Three")]
    for note in (notes[1], notes[0], notes[2]):
        desk.ask("remove", note=note["id"])
        desk.ask("back", note=note["id"])
        assert desk.texts(scope="all") == ["Three", "Two", "One"]


def test_a_long_note_is_kept_whole_and_too_long_a_one_is_refused(desk):
    assert len(desk.keep("x" * 20_000)["text"]) == 20_000
    with pytest.raises(ValueError, match="noteLong"):
        desk.keep("x" * 20_001)


def test_many_notes_come_in_parts(desk):
    for number in range(130):
        desk.keep(f"note {number}")
    view = desk.ask("list", scope="all")
    assert (len(view["notes"]), view["total"]) == (100, 130) and view["notes"][0]["text"] == "note 129"
    assert len(desk.ask("list", scope="all", shown=200)["notes"]) == 130


def test_the_window_counts_the_bookmarks_of_the_same_place(desk):
    other = desk.chat("shop")
    other["messages"] = [{"id": "m", "role": "user", "text": "Mark", "bookmark": "2026-12-25T10:00:00+00:00"}]
    desk.bridge.set_bookmark({"id": desk.session["id"], "message_id": "a1", "value": True})
    count = lambda **where: desk.ask("list", **where)["bookmarks"]  # noqa: E731
    assert [count(chat=desk.session["id"], scope=scope) for scope in ("chat", "project", "all")] == [1, 1, 2]
    assert count(chat=other["id"], scope="project") == 1
    assert [row["message_id"] for row in desk.bridge.bookmarks(project=other["project"])] == ["m"]


def test_no_model_is_given_a_note(desk):
    """Neither its words nor that there are any: what goes to the engine with a message has no place for them."""
    desk.keep("Only for my own eyes 7319")
    assert "7319" not in json.dumps(desk.bridge.sessions[desk.session["id"]], ensure_ascii=False)
    assert "7319" not in json.dumps(desk.bridge.settings.values, ensure_ascii=False, default=str)


def test_notes_are_in_the_daily_copy_and_stay_after_a_restart(tmp_path):
    store = Store(tmp_path / "data")
    store.keep_note({"id": "n1", "made": "2026-12-25T10:00:00+00:00", "text": "Kept"})
    copy = store.backup(tmp_path / "copies", 3)
    store.close()
    again = Store(tmp_path / "data")
    assert [row["text"] for row in again.notes()] == ["Kept"]
    again.close()
    connection = sqlite3.connect(copy)
    assert connection.execute("SELECT COUNT(*) FROM notes").fetchone() == (1,)
    connection.close()


def test_a_data_folder_of_the_version_before_gets_its_place_for_notes(tmp_path):
    folder = tmp_path / "data"
    folder.mkdir()
    connection = sqlite3.connect(folder / "sessions.sqlite3")
    connection.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, updated TEXT, data TEXT NOT NULL)")
    connection.commit()
    connection.close()
    store = Store(folder)
    assert store.notes() == []
    store.close()
