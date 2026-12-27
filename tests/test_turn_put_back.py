"""Putting a turn back when the agent also deleted files with its tool (agent_sim/core/file_history.py, sim_gui/services/turns.py)."""
from __future__ import annotations

import os
from pathlib import Path
import stat
import sys

import pytest

from sim_gui.services import turns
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
    there = lambda: {path.relative_to(project).as_posix(): path.read_bytes() for path in project.rglob("*") if path.is_file() and ".agent_sim" not in path.parts}  # noqa: E731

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
def test_a_folder_too_large_to_copy_is_said_as_well(work):
    for at in range(301):
        (work.project / "lib" / f"{at}.txt").write_bytes(b"1\n")
    told = work.turn(("edit_file", {"path": "kept.txt", "old_string": "kept", "new_string": "changed"}), ("delete_file", {"path": "lib"}))
    assert not told["complete"] and not (work.project / "lib").exists()
