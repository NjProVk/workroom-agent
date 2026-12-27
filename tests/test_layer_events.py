"""The engine tells the app of every change of a file: whose lines are whose is known from that (sim_gui/layers.py)."""
from __future__ import annotations

from pathlib import Path
import shutil
import sys

import pytest

from sim_gui.engine import layer_events
from sim_gui.engine.layer_events import LayerEvents, unpacked
from test_cache_hooks_snapshots import ENGINE
from test_locks_worker import moves
from test_worker_integration import Client, api  # noqa: F401 (fixture: a scripted model server)


@pytest.fixture
def told(tmp_path, monkeypatch):
    """The file tools at work in a project, and what the app hears of it."""
    from agent_sim.core import config, file_history, tool_results
    from agent_sim.tools import file_tools
    project = tmp_path / "shop"
    project.mkdir()
    monkeypatch.setattr(config, "get_files_base_path", lambda: project)
    monkeypatch.setattr(file_tools, "get_files_base_path", lambda: project)
    monkeypatch.setattr(file_history, "listeners", [])
    monkeypatch.setattr(file_tools, "skip_write_confirmation", lambda *_a, **_k: True)
    kept = tool_results._session_dir
    tool_results.set_session_dir(tmp_path / "data" / "runtime" / "one" / "core")
    events = LayerEvents(lambda kind, payload: heard.append((kind, payload)), project, tmp_path / "data" / "runtime" / "one")
    heard = []
    file_history.listeners.append(events.wrote)
    yield type("Told", (), {"project": project, "heard": heard, "events": events, "tools": file_tools, "data": tmp_path / "data",
                            "rows": staticmethod(lambda: [(Path(row["path"]).name, unpacked(row["before"]), unpacked(row["after"])) for kind, row in heard if "path" in row])})
    tool_results.set_session_dir(kept)
    file_tools.forget_files()


def test_every_file_tool_tells_of_what_it_did(told):
    tools, root = told.tools, told.project
    tools.write_file.func("cart.js", "one\n")
    tools.read_file.func("cart.js")
    tools.edit_file.func("cart.js", "one", "два")
    tools.multi_edit.func("cart.js", [{"old_string": "два", "new_string": "3"}])
    tools.apply_patch.func("--- a/cart.js\n+++ b/cart.js\n@@ -1 +1 @@\n-3\n+4\n")
    assert told.rows() == [("cart.js", None, b"one\n"), ("cart.js", b"one\n", "два\n".encode()), ("cart.js", "два\n".encode(), b"3\n"), ("cart.js", b"3\n", b"4\n")]
    told.heard.clear()
    (root / "x").mkdir()
    (root / "x" / "a.txt").write_bytes(b"a")
    (root / "x" / "b.txt").write_bytes(b"\0b")
    assert "trash" in tools.delete_file.func("cart.js")
    assert "trash" in tools.delete_file.func("x")
    assert sorted(told.rows()) == [("a.txt", b"a", None), ("b.txt", b"\0b", None), ("cart.js", b"4\n", None)]
    told.heard.clear()
    (root / "gone.txt").write_bytes(b"1\n")
    tools.apply_patch.func("--- a/gone.txt\n+++ /dev/null\n@@ -1 +0,0 @@\n-1\n")
    tools.write_file.func("for-good.txt", "1\n")
    tools.delete_file.func("for-good.txt", permanent=True)
    assert told.rows() == [("gone.txt", b"1\n", None), ("for-good.txt", None, b"1\n"), ("for-good.txt", b"1\n", None)]


def test_what_puts_files_back_is_no_new_work(told):
    from agent_sim.core.file_history import rewind
    told.tools.write_file.func("a.txt", "1\n")
    told.heard.clear()
    assert rewind(1).startswith("Restored") and not (told.project / "a.txt").exists()
    assert not told.heard  # the app looks at the folder itself and knows the state again


def test_the_apps_own_files_and_the_trash_are_left_out(told):
    told.events.wrote(told.data / "runtime" / "one" / "plan.md", None, b"a plan")
    told.events.wrote(told.project / ".agent_sim" / "trash" / "a.txt", None, b"a")
    assert not told.heard


def test_one_that_is_too_large_is_told_of_by_its_name(told, monkeypatch):
    monkeypatch.setattr(layer_events, "LARGEST", 10)
    told.events.wrote(told.project / "film.mp4", None, b"0123456789!")
    assert told.heard == [("layer_write", {"skipped": [str(told.project / "film.mp4")], "agent": ""})]


def test_a_listener_that_fails_harms_no_write(told):
    from agent_sim.core import file_history
    file_history.listeners.insert(0, lambda *_a: 1 / 0)
    assert "a.txt" in told.tools.write_file.func("a.txt", "1\n")
    assert (told.project / "a.txt").read_bytes() == b"1\n" and told.rows() == [("a.txt", None, b"1\n")]


def test_a_subagents_change_says_whose_it_is(told):
    from sim_gui.engine.subagents import CURRENT_SUBAGENT
    token = CURRENT_SUBAGENT.set({"id": "sub1"})
    try:
        told.tools.write_file.func("a.txt", "1\n")
    finally:
        CURRENT_SUBAGENT.reset(token)
    assert told.heard[0][1]["agent"] == "sub1"


# What a console command does ---------------------------------------------------------------------------------------------
def by_command(told, line, work):
    from sim_gui.engine.command_snapshots import CommandSnapshots
    copies = CommandSnapshots(told.project, told.data / "runtime" / "one")
    copies.told = told.events.command
    call = {"name": "run_command", "args": {"cmd_command": line}}
    copies.pre_tool_use(call)
    work()
    copies.post_tool_use(call)
    return copies


needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is needed")


@needs_git
def test_a_commands_changes_are_told_when_it_ends(told):
    root = told.project
    (root / "a.py").write_bytes(b"x=1\n")
    (root / "old.py").write_bytes(b"def total():\n    return 1\n")
    (root / "gone.py").write_bytes(b"1\n")

    def work():
        (root / "a.py").write_bytes(b"x = 1\n")
        (root / "old.py").rename(root / "new.py")
        (root / "gone.py").unlink()
        (root / "made.py").write_bytes(b"2\n")
    by_command(told, "black .", work)
    assert sorted(told.rows(), key=str) == sorted([("a.py", b"x=1\n", b"x = 1\n"), ("gone.py", b"1\n", None), ("made.py", None, b"2\n"),
                                                   ("new.py", None, b"def total():\n    return 1\n")], key=str)
    moved = next(row for _kind, row in told.heard if row.get("path", "").endswith("new.py"))
    assert Path(moved["old"]).name == "old.py"
    assert all(row["command"] for _kind, row in told.heard)  # a tool's own work is told apart from it
    told.heard.clear()
    told.tools.write_file.func("made.py", "3\n")
    assert [row.get("command") for _kind, row in told.heard] == [None]


@needs_git
def test_what_git_moves_about_is_nobodys_work(told):
    (told.project / "a.py").write_bytes(b"1\n")
    by_command(told, "cd . && git -C . stash push", lambda: (told.project / "a.py").write_bytes(b"0\n"))
    assert told.heard == [("layer_write", {"look": [str(told.project / "a.py")], "agent": ""})]


@pytest.mark.parametrize("line, moves", [
    ("git checkout main", True), ("git -c core.x=1 switch -", True), ('git -C "my dir" pull --rebase', True), ("cd a; git.exe reset --hard", True), ("npm test && git stash pop", True),
    ("git commit -m 'merge the cart'", False), ("git apply fix.patch", False), ("python reset.py", False), ("git status", False), ("git log --merges", False), ("legit checkout", False),
])
def test_which_commands_move_whole_states(line, moves):
    assert bool(layer_events.GIT.search(line)) is moves


@needs_git
def test_a_command_that_changes_very_much_and_what_git_ignores(told, monkeypatch):
    root = told.project
    (root / ".gitignore").write_text("local.db\n", encoding="utf-8")
    (root / "local.db").write_bytes(b"1")
    by_command(told, "python app.py", lambda: (root / "local.db").write_bytes(b"2"))
    assert not told.heard  # a local database is no work of the request
    monkeypatch.setattr(layer_events, "MANY", 3)
    by_command(told, "codegen", lambda: [(root / f"{at}.py").write_bytes(b"1\n") for at in range(5)])
    assert len(told.heard) == 1 and told.heard[0][1]["count"] == 5 and len(told.heard[0][1]["skipped"]) == 3


@needs_git
@ENGINE
def test_a_turn_of_the_real_engine_tells_of_its_files_as_it_goes(tmp_path, api):  # noqa: F811
    project = tmp_path / "project"
    project.mkdir()
    (project / "make.py").write_bytes(b"open('made.txt', 'w').write('by a command')\n")
    api.main_script = moves(("write_file", {"path": "notes.txt", "content": "one\n"}), ("edit_file", {"path": "notes.txt", "old_string": "one", "new_string": "two"}),
                            ("run_command", {"cmd_command": ("& " if sys.platform == "win32" else "") + f'"{sys.executable}" make.py'}))
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions")
    try:
        client.send(type="send", text="Write it", planning=False)
        client.until("turn_finished", timeout=90)
        rows = [event["payload"] for event in client.seen if event["type"] == "layer_write"]
        assert [(Path(row["path"]).name, unpacked(row["before"]), unpacked(row["after"])) for row in rows] == [
            ("notes.txt", None, b"one\n"), ("notes.txt", b"one\n", b"two\n"), ("made.txt", None, b"by a command")]
    finally:
        client.close()
