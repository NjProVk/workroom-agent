from __future__ import annotations

import base64
import json
from pathlib import Path
import subprocess
import time

import pytest

from sim_gui.services.changes import ChangeTracker, counts
from sim_gui.services.outputs import Outputs
from sim_gui.services.store import Store, apply_event


def test_changes_use_session_baseline_instead_of_head_and_survive_reload(tmp_path):
    project=tmp_path/"project"
    project.mkdir()
    def git(*args):
        subprocess.run(["git","-C",str(project),*args],check=True,capture_output=True,stdin=subprocess.DEVNULL)
    git("init")
    git("config","user.name","fixture")
    git("config","user.email","test@localhost")
    (project/"old.py").write_text("committed\n",encoding="utf-8",newline="\n")
    git("add",".")
    git("commit","-m","baseline")
    # The user's existing uncommitted change must not appear as the agent's edit.
    (project/"old.py").write_text("already dirty\n",encoding="utf-8",newline="\n")
    tracker=ChangeTracker(project,tmp_path/"runtime")
    assert tracker.summary()["count"]==0
    (project/"old.py").write_text("already dirty\nnew строка\n",encoding="utf-8",newline="\n")
    (project/"новый.txt").write_text("АБ😀\n",encoding="utf-8",newline="\n")
    summary=tracker.summary()
    assert summary["count"]==2
    assert summary["added"]==2 and summary["removed"]==0
    assert summary["chars_added"]==len("new строка\nАБ😀\n")
    assert summary["chars_removed"]==0
    assert "+new строка" in tracker.diff("old.py")["content"]
    assert "-committed" not in tracker.diff("old.py")["content"]
    assert ChangeTracker(project,tmp_path/"runtime").summary()==summary
    # Changed once more with the same counts and the same size: the row's mark alone tells the page.
    time.sleep(0.02)  # a disk's clock ticks some milliseconds apart: a change in the same tick could not be told
    (project/"old.py").write_text("already dirty\nnew стокра\n",encoding="utf-8",newline="\n")
    before,after=dict(summary["files"][0]),dict(tracker.summary()["files"][0])
    assert before["path"]=="old.py" and before.pop("mark")!=after.pop("mark") and before==after


def test_non_git_delete_binary_and_unchanged_file_counts(tmp_path):
    project=tmp_path/"project";project.mkdir()
    (project/"delete.txt").write_bytes(b"old\n")
    (project/"keep.txt").write_bytes(b"same\n")
    tracker=ChangeTracker(project,tmp_path/"runtime")
    (project/"delete.txt").unlink()
    (project/"binary.bin").write_bytes(b"\0abc")
    result=tracker.summary()
    assert result["count"]==2
    assert result["removed"]==1 and result["chars_removed"]==4
    assert next(file for file in result["files"] if file["path"]=="binary.bin")["binary"]
    with pytest.raises(ValueError):tracker.diff("../outside")


@pytest.mark.parametrize("git", [False, True])
def test_what_the_agent_threw_away_is_no_changed_file(tmp_path, git):
    """Its trash lies in the project itself: a file made for a check and deleted was counted from there."""
    project = tmp_path / "project"
    project.mkdir()
    if git:
        subprocess.run(["git", "-C", str(project), "init", "-q"], check=True, capture_output=True, stdin=subprocess.DEVNULL)
    tracker = ChangeTracker(project, tmp_path / "runtime")
    (project / "cart.js").write_bytes(b"1\n")
    trash = project / ".agent_sim" / "trash" / "20261227-183100"
    trash.mkdir(parents=True)
    (trash / "try.js").write_bytes(b"go();\n")
    assert [file["path"] for file in tracker.summary()["files"]] == ["cart.js"]


def test_full_tool_output_round_trips_unicode_without_silent_truncation(tmp_path):
    repository=Outputs(tmp_path)
    original="АБ😀\n"*20000
    payload=repository.capture({"name":"browser_parse","content":original})
    assert len(payload["content"])==4000
    assert payload["result_bytes"]==len(original.encode("utf-8"))
    value=payload["content"];offset=4000
    while offset<len(original):
        page=repository.read(payload["output"]["id"],offset,7777)
        value+=page["text"];offset=page["next_offset"]
    assert value==original
    assert page["remaining_chars"]==page["remaining_bytes"]==0
    with pytest.raises(ValueError):repository.read("../private.txt")


def test_vision_media_kept_separate_from_text_and_only_raster_allowed(tmp_path):
    repository=Outputs(tmp_path)
    raw=base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9Zf1sAAAAASUVORK5CYII=")
    payload=repository.capture({"content":json.dumps({"is_vision_content":True,"screenshot_base64":base64.b64encode(raw).decode(),"url":"fixture.png"})})
    assert payload["content"]=="[Image: fixture.png]"
    assert repository.media(payload["media"][0]["id"]).startswith("data:image/png;base64,")
    assert repository.raster(b"<svg onload='alert(1)'></svg>") is None


def test_subagent_transcripts_and_output_references_survive_storage(tmp_path):
    store=Store(tmp_path);session=store.create(str(tmp_path),{})
    apply_event(session,{"type":"subagent_status","payload":{"id":"worker","name":"Explore","status":"running","task":"Inspect"}})
    apply_event(session,{"type":"subagent_event","payload":{"id":"worker","event":{"type":"tool_call","payload":{"name":"read_file","args":{"path":"a.py"},"call_id":"a"}}}})
    apply_event(session,{"type":"subagent_event","payload":{"id":"worker","event":{"type":"tool_result","payload":{"name":"read_file","call_id":"a","content":"preview","output":{"id":"a"*32+".txt","chars":9999,"bytes":10000}}}}})
    apply_event(session,{"type":"worker_exit"})
    store.save(session)
    agent=store.get(session["id"])["subagents"]["worker"]
    assert agent["status"]=="interrupted"
    assert agent["messages"][0]["blocks"][0]["output"]["chars"]==9999
    store.close()


def test_a_continued_subagent_keeps_its_tab_and_shows_the_follow_up():
    from sim_gui.services.store import apply_event
    session = {"messages": [], "stats": {}, "status": "running"}
    status = lambda **row: apply_event(session, {"type": "subagent_status", "payload": {"id": "w1", "name": "Worker", **row}})
    status(status="running", run=1, task="Inspect")
    status(status="completed", run=1, task="Inspect")
    status(status="running", run=1)  # a late report of the finished run
    agent = session["subagents"]["w1"]
    assert agent["status"] == "completed"
    status(status="running", run=2, task="Inspect", followup="Now count the lines")
    status(status="running", run=2, task="Inspect", followup="Now count the lines")
    assert agent["status"] == "running" and agent["task"] == "Inspect"
    assert [row["text"] for row in agent["messages"] if row["role"] == "user"] == ["Now count the lines"]
    status(status="completed", run=2)
    assert agent["status"] == "completed"
