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


# In a Git repository nothing is read for the beginning of a chat ------------------------------------------------------------------
@pytest.fixture()
def repository(tmp_path):
    project = tmp_path / "project"
    project.mkdir()

    def git(*args):
        return subprocess.run(["git", "-C", str(project), *args], check=True, capture_output=True, stdin=subprocess.DEVNULL).stdout.decode("utf-8")
    git("init", "-q")
    for name, value in (("user.name", "fixture"), ("user.email", "test@localhost"), ("core.autocrlf", "false"), ("core.quotepath", "true")):
        git("config", name, value)
    for name in ("a.py", "b.py", "src/c.py", "src/имя с пробелом.txt", "gone.txt"):
        (project / name).parent.mkdir(exist_ok=True)
        (project / name).write_bytes(f"one of {name}\ntwo\n".encode())
    git("add", "-A")
    git("commit", "-qm", "all")
    return project, git


def listed(tracker, **more):
    return [(file["path"], file["status"], file["added"], file["removed"]) for file in tracker.summary(**more)["files"]]


def test_a_repository_is_not_read_when_a_chat_begins(repository, tmp_path, monkeypatch):
    project, git = repository
    (project / "a.py").write_bytes(b"changed before the chat\n")
    (project / "gone.txt").unlink()
    (project / "untracked.txt").write_bytes(b"mine\n")
    read, real = [], Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda self: read.append(self.name) or real(self))
    tracker = ChangeTracker(project, tmp_path / "runtime")
    assert sorted(read) == ["a.py", "untracked.txt"], "only what Git has not"
    assert listed(tracker) == [] and listed(tracker, force_hash=True) == []
    monkeypatch.undo()
    # An edit, a commit of it, another branch: all of it is told against the beginning of the chat.
    (project / "b.py").write_bytes(b"one of b.py\nTWO\n")
    (project / "src" / "имя с пробелом.txt").write_bytes("one of src/имя с пробелом.txt\ntwo\nthree\n".encode())
    (project / "new.txt").write_bytes(b"new\n")
    (project / "src" / "c.py").unlink()
    told = [("b.py", "M", 1, 1), ("new.txt", "A", 1, 0), ("src/c.py", "D", 0, 2), ("src/имя с пробелом.txt", "M", 1, 0)]
    assert listed(tracker) == told
    git("add", "-A")
    git("commit", "-qm", "what the agent did, and what was there")
    assert listed(tracker) == told and listed(ChangeTracker(project, tmp_path / "runtime"), force_hash=True) == told
    assert "-two\n+TWO" in tracker.diff("b.py")["content"] and "+three" in tracker.diff("src/имя с пробелом.txt")["content"]
    (project / "gone.txt").write_bytes(b"back\n")
    assert ("gone.txt", "A", 1, 0) in listed(tracker), "it was not there when the chat began"
    git("checkout", "-q", "HEAD~1", "--", "b.py", "src")
    assert [row[0] for row in listed(tracker)] == ["gone.txt", "new.txt"]


def test_line_ends_are_no_changes(repository, tmp_path):
    project, git = repository
    git("config", "core.autocrlf", "true")
    (project / "b.py").unlink()
    git("checkout", "-q", "--", "b.py")
    assert (project / "b.py").read_bytes() == b"one of b.py\r\ntwo\r\n" and (project / "a.py").read_bytes() == b"one of a.py\ntwo\n"
    tracker = ChangeTracker(project, tmp_path / "runtime")
    (project / "b.py").write_bytes(b"one of b.py\r\nTWO\r\n")
    (project / "a.py").write_bytes(b"one of a.py\nTWO\n")  # it stands with the ends Git would not have given it
    assert listed(tracker) == [("a.py", "M", 1, 1), ("b.py", "M", 1, 1)]
    (project / "b.py").write_bytes(b"one of b.py\r\ntwo\r\nthree\n")  # a tool that ends its own line its own way
    assert listed(tracker) == [("a.py", "M", 1, 1), ("b.py", "M", 1, 0)]


def test_files_git_was_told_to_pass_by(repository, tmp_path):
    project, git = repository
    git("update-index", "--skip-worktree", "a.py", "b.py")
    (project / "a.py").write_bytes(b"one of a.py\nmy own line\n")  # as people keep a setting of their own out of git
    (project / "b.py").unlink()
    tracker = ChangeTracker(project, tmp_path / "runtime")
    assert listed(tracker) == []
    (project / "a.py").write_bytes(b"one of a.py\nmy own line\nthe agent's\n")
    assert listed(tracker) == [("a.py", "M", 1, 0)]


def test_a_content_too_large_to_show_is_not_fetched(repository, tmp_path, monkeypatch):
    project, git = repository
    (project / "film.bin").write_bytes(b"x\n" * 4000)
    git("add", "-A")
    git("commit", "-qm", "film")
    monkeypatch.setattr("sim_gui.services.changes.MAX_BYTES", 1000)
    tracker = ChangeTracker(project, tmp_path / "runtime")
    (project / "film.bin").write_bytes(b"short\n")
    row = tracker.summary()["files"][0]
    assert row["path"] == "film.bin" and row["limited"] and tracker.contents["film.bin"] is None and row["old_bytes"] == 8000
    # What it was is not to be had, and that is said: not that the file is binary.
    assert tracker.diff("film.bin") == {"path": "film.bin", "content": "", "large": True, "lost": True, "old_bytes": 8000, "new_bytes": 6}


def test_a_folder_inside_a_repository_and_files_git_does_not_look_at(repository, tmp_path):
    project, git = repository
    (project / ".gitattributes").write_bytes(b"*.big filter=none-such\n")
    (project / "x.big").write_bytes(b"big\n")
    git("add", "-A")
    git("commit", "-qm", "more")
    git("update-index", "--assume-unchanged", "a.py")
    tracker = ChangeTracker(project, tmp_path / "runtime")
    assert {"a.py", "x.big"} <= set(tracker.index["files"]), "copied, as their contents cannot be had from Git"
    (project / "a.py").write_bytes(b"one of a.py\ntwo\nthree\n")
    (project / "x.big").write_bytes(b"bigger\n")
    assert listed(tracker) == [("a.py", "M", 1, 0), ("x.big", "M", 1, 1)]
    inner = ChangeTracker(project / "src", tmp_path / "inner")
    (project / "src" / "c.py").write_bytes(b"one of src/c.py\n")
    (project / "b.py").write_bytes(b"outside\n")
    assert listed(inner) == [("c.py", "M", 0, 1)]


def test_a_chat_of_an_earlier_version_goes_on(repository, tmp_path):
    project, _git = repository
    root = tmp_path / "runtime" / "baseline"
    root.mkdir(parents=True)
    (root / "abc.blob").write_bytes(b"one of b.py\ntwo\n")
    (root / "index.json").write_text(json.dumps({"files": {"b.py": {"bytes": 16, "hash": "abc", "binary": False, "blob": "abc.blob", "mtime_ns": 1}}, "limited": False, "bytes": 16}), encoding="utf-8")
    (project / "b.py").write_bytes(b"one of b.py\nTWO\n")
    tracker = ChangeTracker(project, tmp_path / "runtime")
    assert ("b.py", "M", 1, 1) in listed(tracker) and "+TWO" in tracker.diff("b.py")["content"]


def test_a_content_git_has_thrown_away_is_said_to_be_unknown(repository, tmp_path):
    project, git = repository
    tracker = ChangeTracker(project, tmp_path / "runtime")
    tracker.listed["b.py"] = ("100644", "0" * 40)
    row = tracker.summary()["files"][0]
    assert row["path"] == "b.py" and row["limited"] and tracker.diff("b.py")["binary"]


@pytest.mark.parametrize("folder, said", [("C:\\Users\\Olena\\work\\atlas", "atlas"), ("/home/olena/work/atlas", "atlas"), ("", "")])
def test_a_saved_chat_does_not_tell_where_the_folder_is(folder, said):
    from sim_gui.i18n import text as words
    from sim_gui.services import export
    labels = export.labels_from(lambda key: words("en", key))
    assert dict(export._header({"project": folder}, labels))[labels["project"]] == said
    for text in (export.to_markdown({"title": "Report", "project": folder, "messages": []}, labels), export.to_html({"title": "Report", "project": folder, "messages": []}, labels, "en")):
        assert said in text and "lena" not in text
