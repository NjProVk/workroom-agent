"""Several look at the chats at once: the window's page and consoles in terminals. Each hears of the chat they have open, by what
is new for them, and of the others by their rows; an answer goes to the one who asked."""
from __future__ import annotations

import json

from PySide6.QtWidgets import QFileDialog
import pytest

from sim_gui.console.chats import Chats
from test_qt_bridge import bridge_with_chat


class Looks:
    """A console at the bridge: its copy of the chats is kept by the news alone."""
    def __init__(self, bridge):
        self.bridge, self.answers, self.news, self.chats, self.still = bridge, {}, [], Chats(), False
        self.viewer = self.come_in()

    def come_in(self):
        return self.bridge.join(self.hear, full=lambda: self.still)

    def hear(self, channel, raw):
        row = json.loads(raw)
        if channel == "r":
            self.answers[row["id"]] = row
        else:
            self.news.append(row)
            assert self.chats.take(row) != "lost"

    def send(self, raw):
        self.bridge.serve(self.viewer, raw)

    def ask(self, method, number="1", paths=None, **args):
        self.answers.pop(number, None)
        self.send(json.dumps({"id": number, "method": method, "args": args, **({} if paths is None else {"paths": paths})}))
        return self.answers[number]

    def opens(self, session):
        self.chats.show(self.ask("get_session", id=session["id"])["result"])
        self.news.clear()

    def kinds(self):
        return [row["type"] for row in self.news]

    def of_chats(self):
        return [kind for kind in self.kinds() if kind.startswith("session")]


class Page(Looks):
    """The window's page, which hears the bridge's signals."""
    def come_in(self):
        self.bridge.response.connect(lambda raw: self.hear("r", raw))
        self.bridge.changed.connect(lambda raw: self.hear("c", raw))

    def send(self, raw):
        self.bridge.request(raw)


@pytest.fixture
def desk(tmp_path):
    _app, bridge, session = bridge_with_chat(tmp_path)
    yield bridge, session
    bridge.close()


def another(bridge, session, title="Another"):
    chat = bridge.store.create(session["project"], {})
    chat.update(title=title, messages=[{"id": title + "-m", "role": "user", "text": title, "attachments": [], "images": []}])
    bridge.sessions[chat["id"]] = chat
    return chat


def test_a_chat_is_looked_at_in_a_list_and_stays_as_new_as_it_was(desk):
    bridge, session = desk
    other = another(bridge, session)
    other["messages"].append({"id": "a", "role": "assistant", "complete": True, "blocks": [{"type": "content", "text": "Считаю."}, {"type": "tool", "name": "x", "args": {}}, {"type": "content", "text": "Готово: 12 из 12."}]})
    other.update(unread=True)
    console = Looks(bridge)
    console.opens(session)
    glance = console.ask("chat_glance", id=other["id"])["result"]
    assert glance == {"id": other["id"], "project": other["project"], "question": None, "answer": "Готово: 12 из 12.", "error": "", "asked": "Another"}
    assert other["unread"] and console.viewer.visible == session["id"]
    assert console.ask("chat_states")["result"][other["id"]] == "done"
    other["messages"][-1].update(interrupted=True, blocks=[{"type": "error", "text": "Connection error."}])
    other.update(status="waiting", question={"id": "q", "kind": "text", "message": "?"})
    assert console.ask("chat_states", ids=[other["id"], "gone"])["result"] == {other["id"]: "waiting"}
    glance = console.ask("chat_glance", id=other["id"])["result"]
    assert glance["question"]["id"] == "q" and glance["error"] == "Connection error." and glance["answer"] == ""


def works(bridge, session, *events):
    for kind, payload in events:
        bridge.receive(session["id"], {"type": kind, "payload": payload})


def words(messages):
    return [(row["id"], row.get("text"), [(block["type"], block.get("text"), block.get("name"), block.get("state")) for block in row.get("blocks") or []])
            for row in messages]


def test_the_window_and_two_consoles_see_the_same(desk):
    bridge, session = desk
    page, first, second = Page(bridge), Looks(bridge), Looks(bridge)
    everyone = (page, first, second)
    for one in everyone:
        one.ask("bootstrap", incremental=True)
        one.opens(session)
    session["status"] = "running"
    steps = [(("content", "The parser reads"),), (("content", " one line too many."), ("tool_call", {"name": "read_file", "call_id": "a", "args": {"path": "parser.py"}})),
             (("tool_result", {"name": "read_file", "call_id": "a", "content": "def parse(): ..."}), ("tool_call", {"name": "run_command", "call_id": "b", "args": {"command": "pytest"}})),
             (("subagent_status", {"id": "helper", "name": "helper", "status": "running"}),),
             (("tool_result", {"name": "run_command", "call_id": "b", "content": "12 passed"}), ("content", "Now it "), ("content", "is right."))]
    for step in steps:
        works(bridge, session, *step)
        bridge.publish_dirty()
        for one in everyone:
            assert words(one.chats.open["messages"]) == words(session["messages"])
            assert one.chats.open["subagents"].keys() == (session.get("subagents") or {}).keys()
            assert one.chats.rows[session["id"]]["agents_running"] == bridge.summary(session)["agents_running"]
    assert all(set(one.kinds()) == {"session_delta"} for one in everyone)  # nobody was given the whole chat again
    works(bridge, session, ("turn_finished", None))
    assert all(one.chats.open["status"] == "idle" and one.chats.open["messages"][-1]["complete"] for one in everyone)


def test_an_answer_goes_to_the_one_who_asked(desk):
    bridge, session = desk
    other = another(bridge, session)
    page, first, second = Page(bridge), Looks(bridge), Looks(bridge)
    assert page.ask("get_session", id=session["id"])["result"]["id"] == session["id"]
    assert first.ask("get_session", id=other["id"])["result"]["id"] == other["id"]
    assert second.ask("get_session", id="nothing")["error"]
    # The numbers are the same; each still has the answer to their own.
    assert [one.answers["1"]["result"] and one.answers["1"]["result"]["id"] for one in (page, first, second)] == [session["id"], other["id"], None]


def test_an_answer_that_takes_time_finds_the_one_who_asked(desk):
    from test_qt_bridge import spin_until
    from PySide6.QtCore import QCoreApplication
    bridge, session = desk
    page, console = Page(bridge), Looks(bridge)
    for one, query in ((page, "parser"), (console, "nothing at all")):
        one.answers.clear()
        one.send(json.dumps({"id": "7", "method": "search", "args": {"query": query}}))
    spin_until(QCoreApplication.instance(), lambda: page.answers and console.answers)
    assert session["id"] in json.dumps(page.answers["7"]["result"]) and session["id"] not in json.dumps(console.answers["7"]["result"])


def test_each_has_a_chat_of_their_own_open(desk):
    bridge, session = desk
    other = another(bridge, session)
    page, first, second = Page(bridge), Looks(bridge), Looks(bridge)
    for one, chat in ((page, session), (first, other), (second, session)):
        one.ask("bootstrap", incremental=True)
        one.opens(chat)
    session["status"] = "running"
    works(bridge, session, ("content", "Three lines"))
    bridge.publish_dirty()
    assert page.kinds() == second.kinds() == ["session_delta"] and first.kinds() == ["session_summary"]
    assert first.chats.rows[session["id"]]["status"] == "running" and first.chats.open["id"] == other["id"]
    bridge.publish_dirty()
    works(bridge, session, ("content", " and a fourth"))
    bridge.publish_dirty()
    assert first.kinds() == ["session_summary"]  # its row is as it was: nothing to tell
    assert words(second.chats.open["messages"]) == words(session["messages"])


def test_what_is_new_is_not_lost_when_another_asks_for_the_chat(desk):
    bridge, session = desk
    first, second = Looks(bridge), Looks(bridge)
    for one in (first, second):
        one.ask("bootstrap", incremental=True)
    first.opens(session)
    session["status"] = "running"
    works(bridge, session, ("content", "Half of"), ("subagent_status", {"id": "helper", "name": "helper", "status": "running"}))
    second.opens(session)  # it has these words already, and the first one not yet
    bridge.publish_dirty()
    assert words(first.chats.open["messages"]) == words(session["messages"]) and first.chats.open["subagents"]["helper"]["status"] == "running"
    assert second.kinds() == []
    works(bridge, session, ("content", " an answer"))
    bridge.publish_dirty()
    assert words(first.chats.open["messages"]) == words(second.chats.open["messages"]) == words(session["messages"])


@pytest.mark.parametrize("looks", [True, False])
def test_an_answer_somebody_has_before_them_is_not_unread(desk, looks):
    bridge, session = desk
    page, console, other = Page(bridge), Looks(bridge), another(bridge, session)
    page.opens(other)
    console.opens(session if looks else other)
    session["status"] = "running"
    works(bridge, session, ("content", "Done."), ("turn_finished", None))
    assert bool(session.get("unread")) is not looks
    bridge.leave(console.viewer)
    session["status"] = "running"
    works(bridge, session, ("content", "Again."), ("turn_finished", None))
    assert session["unread"]  # nobody looks at it now


def test_an_approval_waits_with_the_phone_while_anybody_is_in_front(desk):
    bridge, _session = desk
    page, console = Page(bridge), Looks(bridge)
    page.ask("window_focus", focused=False)
    assert not bridge.window_focused
    console.ask("window_focus", focused=True)
    assert bridge.window_focused
    page.ask("window_focus", focused=False)
    assert bridge.window_focused  # the terminal still is
    bridge.leave(console.viewer)
    assert not bridge.window_focused


def test_one_who_takes_no_news_gets_them_as_one(desk):
    """A terminal that stands still (Ctrl+S, Ctrl+Z): nothing piles up for it, and afterwards it has every word."""
    bridge, session = desk
    console, other = Looks(bridge), Looks(bridge)
    for one in (console, other):
        one.ask("bootstrap", incremental=True)
        one.opens(session)
    session["status"], console.still = "running", True
    for piece in range(200):
        works(bridge, session, ("content", f"word{piece} "))
        bridge.publish_dirty()
    assert console.news == [] and len(other.news) == 200
    works(bridge, session, ("turn_finished", None))
    assert console.of_chats() == []  # told at once, but not to it
    console.still = False
    bridge.publish_dirty()
    assert len(console.of_chats()) == 1 and words(console.chats.open["messages"]) == words(session["messages"])
    assert console.chats.open["status"] == "idle"


def test_who_left_is_told_nothing(desk):
    bridge, session = desk
    console, other = Looks(bridge), Looks(bridge)
    console.opens(session)
    bridge.leave(console.viewer)
    bridge.leave(console.viewer)  # said twice: its line broke, and it was closed
    works(bridge, session, ("content", "Nobody hears"))
    bridge.publish_dirty()
    bridge.notify("toast", "words for everybody")
    assert console.news == [] and other.kinds() == ["session_summary", "toast"]


def test_what_waits_for_the_window_is_not_taken_by_a_console(desk):
    bridge, _session = desk
    bridge.page_connected = lambda: False
    bridge.page_command({"action": "settings", "tab": "tray"})
    console = Looks(bridge)
    told = console.ask("bootstrap", incremental=True)["result"]
    assert "translations" not in told and "commands" not in told and told["version"] and told["sessions"]
    assert Page(bridge).ask("bootstrap", incremental=True)["result"]["commands"] == [{"action": "settings", "tab": "tray"}]


def test_a_chat_that_goes_is_gone_for_everybody(desk):
    bridge, session = desk
    page, console, other = Page(bridge), Looks(bridge), another(bridge, session)
    for one in (page, console):
        one.opens(session)
    assert page.ask("session_action", id=session["id"], action="delete")["error"] is None
    assert bridge.page.visible is None and console.viewer.visible is None and session["id"] not in console.viewer.published
    assert "session_gone" in console.kinds() and session["id"] not in console.chats.rows
    works(bridge, other, ("content", "x"))
    bridge.publish_dirty()


# No window opens for a terminal ----------------------------------------------------------------------------------------
DIALOGS = [("settings_export", {}), ("settings_import", {}), ("skill_choose", {}), ("skill_install", {"kind": "folder"}), ("skill_install", {"kind": "zip"}),
           ("workspace_folder", {}), ("project_file", {}), ("project_file", {"folder": True}), ("open_svg", {}), ("choose_project", {}), ("own_model_file", {}),
           ("own_model_file", {"kind": "folder"}), ("library", {"action": "choose_files"}), ("library", {"action": "choose_folder"}), ("server_file", {}),
           ("choose_engine", {}), ("choose_python", {}), ("attach", {"project": "."}), ("save_text_file", {"text": "x"}), ("open_text_file", {}),
           ("export", {"id": True}), ("import", {}), ("research_export", {"id": True}), ("folder_moved", {"id": True})]


@pytest.fixture
def no_windows(monkeypatch):
    for name in ("getOpenFileName", "getOpenFileNames", "getSaveFileName", "getExistingDirectory"):
        monkeypatch.setattr(QFileDialog, name, lambda *_args, **_more: pytest.fail("a window was opened"))
    from sim_gui import qt_parts
    monkeypatch.setattr(qt_parts.QDesktopServices, "openUrl", lambda *_args: pytest.fail("something was opened on the screen"))


@pytest.mark.parametrize("method,args", DIALOGS)
def test_a_console_is_told_that_a_path_is_wanted(desk, no_windows, method, args):
    bridge, session = desk
    bridge.dialog_owner = lambda: pytest.fail("a window was brought to the front")
    answer = Looks(bridge).ask(method, **{key: session["id"] if value is True and key == "id" else value for key, value in args.items()})
    assert answer["wrong"]["key"].startswith("pathWanted") and answer["wrong"]["values"]["kind"] and answer["result"] is None
    assert answer["wrong"]["values"]["what"] or answer["wrong"]["key"] != "pathWanted"


def test_a_path_that_came_with_the_request_is_taken(desk, no_windows, tmp_path):
    from PySide6.QtCore import QCoreApplication
    from test_qt_bridge import spin_until
    bridge, session = desk
    console, file, folder = Looks(bridge), tmp_path / "kept" / "chat.md", tmp_path / "work"
    file.parent.mkdir()
    folder.mkdir()
    chosen = bridge.settings.values["default_project"]
    assert console.ask("choose_project", paths=[str(folder)])["result"] == str(folder) == console.viewer.folder
    assert bridge.settings.values["default_project"] == chosen  # the window's own choice stays
    console.answers.clear()
    console.send(json.dumps({"id": "2", "method": "export", "args": {"id": session["id"]}, "paths": [str(file)]}))
    spin_until(QCoreApplication.instance(), lambda: console.answers)
    assert console.answers["2"]["result"]["path"] == str(file) and "fix the parser" in file.read_text(encoding="utf-8")
    # The next request brings none: the one before is not taken for it.
    assert console.ask("choose_project")["wrong"]["key"] == "pathWanted"


@pytest.mark.parametrize("method,args", [("open_data", {}), ("open_url", {"url": "https://example.com"}), ("reveal_project", {}), ("open_backups", {})])
def test_nothing_opens_on_the_screen_for_a_console(desk, no_windows, method, args):
    bridge, _session = desk
    bridge.make_way = lambda: pytest.fail("a window was brought to the front")
    answer = Looks(bridge).ask(method, **args)
    assert answer["wrong"]["key"] == "consoleOpensNothing" and answer["wrong"]["values"]["what"]


# A folder of one's own -------------------------------------------------------------------------------------------------
def test_a_console_works_in_the_folder_it_was_opened_in(desk, tmp_path, monkeypatch):
    """Whatever is chosen in the window; and the window's choice stays the window's."""
    from sim_gui.engine.process import AgentProcess
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    bridge, session = desk
    mine, theirs = tmp_path / "mine", tmp_path / "theirs"
    for folder in (mine, theirs):
        folder.mkdir()
        (folder / "AGENTS.md").write_text(folder.name, encoding="utf-8")
    page, console, other = Page(bridge), Looks(bridge), Looks(bridge)
    page.ask("workspace", action="save", name="Mine", folders=[str(mine)])
    page.ask("use_folder", folder=str(theirs))
    chosen = bridge.settings.values["default_project"], bridge.settings.values["active_workspace"]
    assert console.ask("use_folder", folder=str(mine))["result"] == {"folder": str(mine)}
    assert (bridge.settings.values["default_project"], bridge.settings.values["active_workspace"]) == chosen
    assert console.ask("instructions")["result"]["files"][0]["text"] if "files" in console.answers["1"]["result"] else "mine" in json.dumps(console.answers["1"]["result"])
    chats = [bridge.sessions[one.ask("send", text="Привет")["result"]["id"]] for one in (console, page, other)]
    assert [chat["project"] for chat in chats] == [str(mine), str(theirs), str(theirs)] and bridge.settings.values["default_project"] == str(theirs)
    assert chats[0]["workspace_id"] == bridge.settings.values["workspaces"][0]["id"] and not chats[1]["workspace_id"]
    assert (console.viewer.visible, bridge.page.visible, other.viewer.visible) == tuple(chat["id"] for chat in chats)
    # Without a folder: one of its own in Temp, for this console alone.
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path / "temp"))
    assert console.ask("use_temporary")["result"] == {"folder": ""}
    assert bridge.sessions[console.ask("send", text="Ещё")["result"]["id"]]["temporary"] and bridge.settings.values["default_project"] == str(theirs)
    assert console.ask("use_folder", folder=str(tmp_path / "gone"))["error"]


def test_the_engine_that_waits_for_a_console_is_for_its_folder(desk, tmp_path, monkeypatch):
    from sim_gui.engine.process import AgentProcess
    from sim_gui import ready_engines
    started = []
    monkeypatch.setattr(AgentProcess, "start", lambda self: started.append(self.init["project"]))
    monkeypatch.setattr(ready_engines, "memory_to_spare", lambda: True)
    bridge, _session = desk
    bridge.ready.active = True
    mine = tmp_path / "mine"
    mine.mkdir()
    console = Looks(bridge)
    console.ask("use_folder", folder=str(mine))
    assert console.ask("warm")["result"] is True and bridge.ready.draft["session"]["project"] == str(mine)
    waiting = bridge.ready.draft["session"]["id"]
    assert console.ask("send", text="Привет")["result"]["id"] == waiting  # and it takes the chat over
