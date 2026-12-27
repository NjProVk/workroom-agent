"""Putting a turn back when the agent also deleted files with its tool (agent_sim/core/file_history.py, sim_gui/services/turns.py)."""
from __future__ import annotations

import os
from pathlib import Path
import stat
import sys

import pytest

from agent_sim.core import folders
from sim_gui.services import turns
from sim_gui.services.wrong import Wrong
from test_cache_hooks_snapshots import ENGINE
from test_locks_worker import moves
from test_worker_integration import Client, api  # noqa: F401 (fixture: a scripted model server)

PATCH = "--- a/patched.txt\n+++ /dev/null\n@@ -1 +0,0 @@\n-patched\n"


@pytest.fixture
def work(tmp_path, api):  # noqa: F811
    """A turn of the real engine in a project: the files as they were, and what it told of the turn."""
    project = tmp_path / "project"
    (project / "lib").mkdir(parents=True)
    for name, text in {"kept.txt": "kept\n", "old.txt": "old\n", "patched.txt": "patched\n", "lib/a.js": "a\n", "lib/b.js": "b\n", ".env": "KEY=1\n"}.items():
        (project / name).write_bytes(text.encode())
    (project / ".env").chmod(0o600)
    there = lambda: {path.relative_to(project).as_posix(): path.read_bytes() for path in project.rglob("*") if path.is_file()}  # noqa: E731

    def turn(*steps):
        api.main_script = moves(*steps)
        client = Client(tmp_path, api, mode="agent", permission="bypassPermissions")
        try:
            client.send(type="send", text="Do it", planning=False)
            client.until("turn_finished", timeout=90)
            return next((event["payload"] for event in client.seen if event["type"] == "turn_files"), {"files": []})
        finally:
            client.close()
    return type("Work", (), {"project": project, "there": staticmethod(there), "turn": staticmethod(turn), "runtime": tmp_path})


def put_back(work, told):
    messages = [{"role": "user"}, {"role": "assistant", "turn_files": told["files"], "turn_files_partial": not told["complete"]}]
    return turns.revert(messages, 1, work.runtime)


@ENGINE
def test_a_turn_that_deleted_files_is_put_back_whole(work):
    before = work.there()
    told = work.turn(("write_file", {"path": "try.js", "content": "check();\n"}), ("delete_file", {"path": "try.js"}), ("edit_file", {"path": "kept.txt", "old_string": "kept", "new_string": "changed"}),
                     ("edit_file", {"path": "old.txt", "old_string": "old", "new_string": "older"}), ("delete_file", {"path": "old.txt"}), ("delete_file", {"path": "lib"}), ("apply_patch", {"patch": PATCH}), ("delete_file", {"path": ".env"}))
    assert set(work.there()) == {"kept.txt"}
    names = {Path(row["path"]).name for row in told["files"]}
    assert names == {"kept.txt", "old.txt", "a.js", "b.js", "patched.txt", ".env"}  # what was made for a check and put away is no change
    put_back(work, told)
    assert work.there() == before
    if sys.platform != "win32":
        assert stat.S_IMODE(os.stat(work.project / ".env").st_mode) == 0o600  # a private file comes back private


@ENGINE
def test_what_was_to_go_for_good_is_not_copied(work):
    told = work.turn(("edit_file", {"path": "kept.txt", "old_string": "kept", "new_string": "changed"}), ("write_file", {"path": "try.js", "content": "check();\n"}), ("delete_file", {"path": "try.js", "permanent": True}),
                     ("delete_file", {"path": ".env", "permanent": True}))
    assert {Path(row["path"]).name for row in told["files"]} == {"kept.txt"}
    assert not [path for path in work.runtime.rglob("file-history/*") if b"KEY=1" in path.read_bytes()]
    with pytest.raises(ValueError, match="cannot be put back as a whole"):
        put_back(work, told)  # nothing brings .env back, and that is said instead of half of the turn


@ENGINE
def test_a_folder_too_large_to_copy_is_put_back_as_well(work):
    for at in range(301):
        (work.project / "lib" / f"{at}.txt").write_bytes(b"1\n")
    before = work.there()
    told = work.turn(("edit_file", {"path": "lib/a.js", "old_string": "a", "new_string": "changed"}), ("delete_file", {"path": "lib"}), ("write_file", {"path": "lib/a.js", "content": "new\n"}))
    assert told["complete"] and [path.name for path in (work.project / "lib").iterdir()] == ["a.js"]
    lies = Path(next(row["moved"] for row in told["files"] if row.get("moved")))
    assert turns.diff(told["files"][1]) == {"path": str(work.project / "lib"), "content": "", "moved": str(lies), "kept": True}
    # Something the user made there meanwhile stands in the way: it is named, and nothing is touched.
    (work.project / "lib" / "mine.txt").write_bytes(b"mine\n")
    with pytest.raises(Wrong) as refused:
        put_back(work, told)
    assert refused.value.told["key"] == "turnRevertWay" and refused.value.told["values"] == {"path": str(work.project / "lib")}
    assert {path.name for path in (work.project / "lib").iterdir()} == {"a.js", "mine.txt"} and (lies / "0.txt").is_file()
    (work.project / "lib" / "mine.txt").unlink()
    put_back(work, told)
    assert work.there() == before and turns.diff(told["files"][1]) == {"path": str(work.project / "lib"), "content": ""}


@ENGINE
def test_a_revert_that_cannot_be_finished_leaves_the_deleted_folder_where_it_was(work, monkeypatch):
    for at in range(301):
        (work.project / "lib" / f"{at}.txt").write_bytes(b"1\n")
    told = work.turn(("edit_file", {"path": "lib/a.js", "old_string": "a", "new_string": "changed"}), ("delete_file", {"path": "lib"}))
    lies, real = Path(told["files"][-1]["moved"]), Path.write_bytes

    def full(path, data):
        if path == work.project / "lib" / "a.js" and data == b"a\n":
            raise OSError(28, "No space left on device")
        return real(path, data)
    monkeypatch.setattr(Path, "write_bytes", full)
    with pytest.raises(ValueError, match="nothing was changed"):
        put_back(work, told)
    assert not (work.project / "lib").exists() and (lies / "a.js").read_bytes() == b"changed\n" and (lies / "300.txt").is_file()
    monkeypatch.undo()
    # A month later it is gone, and that is what is said.
    folders.remove(lies)
    with pytest.raises(Wrong) as refused:
        put_back(work, told)
    assert refused.value.told["key"] == "turnRevertGone" and turns.diff(told["files"][-1])["kept"] is False
