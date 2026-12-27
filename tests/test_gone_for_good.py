"""A chat that is deleted for good leaves nothing on the disk, and one that comes back from the trash comes back whole."""
from __future__ import annotations

from datetime import datetime, timedelta
import json
import os

import pytest

from test_folders import ALL, files, filled
from test_qt_bridge import bridge_with_chat


def ask(bridge, method, **args):
    said = []
    bridge.response.connect(said.append)
    try:
        bridge.request(json.dumps({"id": "t", "method": method, "args": args}))
        bridge.pool.waitForDone(20000)
    finally:
        bridge.response.disconnect(said.append)
    return json.loads(said[-1])


@pytest.fixture
def chat(tmp_path):
    _app, bridge, session = bridge_with_chat(tmp_path)
    data = tmp_path / "data"
    filled(data / "runtime" / session["id"])
    yield bridge, session["id"], data
    bridge.close()


def test_a_chat_deleted_for_good_leaves_nothing_behind(chat):
    bridge, sid, data = chat
    ask(bridge, "session_action", id=sid, action="delete")
    assert files(data / "trash" / sid) == ALL and not (data / "runtime" / sid).exists()
    assert ask(bridge, "trash_purge", id=sid)["error"] is None
    assert not (data / "trash" / sid).exists()


def test_what_the_agent_deleted_goes_with_its_chat_and_after_a_month(chat, tmp_path):
    bridge, sid, _data = chat
    trash = tmp_path / ".agent_sim" / "trash"
    old, young = (f"{datetime.now() - timedelta(days=days):%Y%m%d-%H%M%S}" for days in (31, 3))
    for name in (f"{old}-aaaaaa", f"{young}-{sid[:8]}-bbbbbb", f"{young}-another0-cccccc"):
        filled(trash / name)
    bridge.maintain_storage()
    bridge.pool.waitForDone(20000)
    assert {folder.name for folder in trash.glob("*/")} == {f"{young}-{sid[:8]}-bbbbbb", f"{young}-another0-cccccc"}
    ask(bridge, "session_action", id=sid, action="delete")
    ask(bridge, "trash_purge", id=sid)
    assert {folder.name for folder in trash.glob("*/")} == {f"{young}-another0-cccccc"}


def test_what_an_earlier_time_left_is_cleared_and_the_trash_itself_is_not(chat):
    bridge, sid, data = chat
    ask(bridge, "session_action", id=sid, action="delete")
    filled(data / "trash" / "deleted-by-an-older-version")
    bridge.maintain_storage()
    bridge.pool.waitForDone(20000)
    assert not (data / "trash" / "deleted-by-an-older-version").exists()
    assert files(data / "trash" / sid) == ALL  # its month is not over
    assert ask(bridge, "trash_restore", id=sid)["error"] is None
    assert files(data / "runtime" / sid) == ALL and not (data / "trash" / sid).exists()


@pytest.mark.skipif(os.name != "nt", reason="only Windows holds back a file that is open")
def test_a_chat_deleted_while_a_file_of_it_was_open_comes_back_whole_and_goes_whole(chat):
    bridge, sid, data = chat
    with open(data / "runtime" / sid / "memory.json", "rb"):
        ask(bridge, "session_action", id=sid, action="delete")
        assert files(data / "trash" / sid) == ALL and files(data / "runtime" / sid) == {"memory.json"}
    ask(bridge, "trash_restore", id=sid)
    assert files(data / "runtime" / sid) == ALL
    with open(data / "runtime" / sid / "memory.json", "rb"):
        ask(bridge, "session_action", id=sid, action="delete")
    ask(bridge, "trash_purge", id="")
    assert not (data / "trash" / sid).exists() and not (data / "runtime" / sid).exists()


def test_a_folder_that_does_not_come_back_leaves_the_chat_in_the_trash(chat, monkeypatch):
    from agent_sim.core import folders
    bridge, sid, data = chat
    ask(bridge, "session_action", id=sid, action="delete")
    monkeypatch.setattr(folders, "carry", lambda *_paths: (_ for _ in ()).throw(OSError(28, "No space left on device")))
    assert "No space" in ask(bridge, "trash_restore", id=sid)["error"]
    bridge.maintain_storage()
    bridge.pool.waitForDone(20000)
    assert bridge.store.in_trash() == {sid} and files(data / "trash" / sid) == ALL
