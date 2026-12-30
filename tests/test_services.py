from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess

import pytest

from sim_gui.services.settings import DEFAULT_ENGINE, Settings
from sim_gui.services.store import Store, apply_event
from sim_gui.services.workspace import attached, list_directory, diff_file, git_status, inside
from sim_gui.services.secrets import protect, unprotect


def test_sessions_survive_restart_and_preserve_tool_results(tmp_path):
    store = Store(tmp_path)
    session = store.create(str(tmp_path), {"model": "fixture"})
    session["messages"].append({"id": "user", "role": "user", "text": "Do it"})
    for kind, payload in [
        ("content", "Before."),
        ("tool_call", {"name": "read_file", "args": {"path": "a.py"}, "call_id": "a"}),
        ("tool_call", {"name": "read_file", "args": {"path": "b.py"}, "call_id": "b"}),
        ("tool_result", {"name": "read_file", "call_id": "b", "content": "B result"}),
        ("tool_result", {"name": "read_file", "call_id": "a", "content": "A result"}),
        ("content", "After."), ("done", "MEMORY SUMMARY SHOULD NOT BE SHOWN"),
        ("stats", {"in_tok": 123}), ("turn_finished", None),
    ]:
        apply_event(session, {"type": kind, "payload": payload})
    store.save(session)
    store.save_draft(session["id"], {"text": "Незаконченная задача", "attachments": [{"path": "a.py", "size": 10}]})
    store.close()
    reopened = Store(tmp_path)
    restored = reopened.get(session["id"])
    blocks = restored["messages"][-1]["blocks"]
    assert [block.get("text") for block in blocks if block["type"] == "content"] == ["Before.", "After."]
    assert [block["result"] for block in blocks if block["type"] == "tool"] == ["A result", "B result"]
    assert restored["stats"]["in_tok"] == 123
    assert restored["status"] == "idle"
    assert restored["messages"][-1]["complete"]
    assert reopened.drafts()[session["id"]]["text"] == "Незаконченная задача"
    reopened.close()


def test_a_tool_result_goes_to_its_own_call(tmp_path):
    """Two calls of one tool in a step: each result finds its call by the id, and a result with an
    id is never given to another call that has its own. Without an id the name pairs them."""
    store = Store(tmp_path)
    session = store.create(str(tmp_path), {})
    for kind, payload in [
        ("tool_call", {"name": "read_file", "args": {"path": "a.py"}, "call_id": "a"}),
        ("tool_call", {"name": "read_file", "args": {"path": "b.py"}, "call_id": "b"}),
        ("tool_result", {"name": "read_file", "call_id": "gone", "content": "Nobody's"}),
        ("tool_result", {"name": "read_file", "call_id": "b", "content": "B"}),
        ("tool_call", {"name": "grep", "args": {"pattern": "x"}}),
        ("tool_result", {"name": "grep", "call_id": "g", "content": "G"}),
        ("tool_call", {"name": "list_directory", "args": {"path": "."}, "call_id": "l"}),
        ("tool_result", {"name": "list_directory", "content": "L"}),
    ]:
        apply_event(session, {"type": kind, "payload": payload})
    blocks = session["messages"][-1]["blocks"]
    assert [(block["args"].get("path"), block["state"], block["result"]) for block in blocks if block["name"] == "read_file"] == [
        ("a.py", "running", ""), ("b.py", "done", "B"), (None, "done", "Nobody's")]
    assert [(block["args"], block["result"]) for block in blocks if block["name"] == "grep"] == [({"pattern": "x"}, "G")]
    assert [(block["args"], block["result"]) for block in blocks if block["name"] == "list_directory"] == [({"path": "."}, "L")]
    store.close()


def test_question_clears_after_process_crash(tmp_path):
    store = Store(tmp_path)
    session = store.create(str(tmp_path), {})
    apply_event(session, {"type": "question", "payload": {"id": "question", "message": "Allow?"}})
    assert session["status"] == "waiting"
    apply_event(session, {"type": "worker_exit"})
    assert "question" not in session
    assert session["status"] == "idle"
    store.close()


def test_file_browser_rejects_traversal_and_tells_what_is_no_text(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    (tmp_path / "outside.txt").write_text("private")
    with pytest.raises(ValueError, match="outside"):
        inside(str(project), "../outside.txt")
    (project / "binary").write_bytes(b"\x00\x01")
    with pytest.raises(ValueError, match="outside"):
        attached(str(project), "../outside.txt")
    assert attached(str(project), "binary") == {"path": "binary", "size": 2, "content": None, "why": "binary"}
    (project / "unicode.py").write_text("привет\n", encoding="utf-8", newline="\n")
    assert attached(str(project), "unicode.py")["content"] == "привет\n"
    (project / "node_modules").mkdir()
    assert "node_modules" not in [entry["name"] for entry in list_directory(str(project))]


def test_git_changes_cover_staged_untracked_renamed_and_deleted(tmp_path):
    def run(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)
    run("init")
    run("config", "user.name", "Desktop test")
    run("config", "user.email", "test@localhost")
    (tmp_path / "old name.txt").write_text("before\n")
    (tmp_path / "delete.txt").write_text("delete\n")
    run("add", ".")
    run("commit", "-m", "fixture")
    run("mv", "old name.txt", "new name.txt")
    (tmp_path / "delete.txt").unlink()
    (tmp_path / "новый.py").write_text("print('new')\n", encoding="utf-8")
    files = git_status(str(tmp_path))["files"]
    assert {row["path"] for row in files} == {"new name.txt", "delete.txt", "новый.py"}
    assert "+print('new')" in diff_file(str(tmp_path), "новый.py")["content"]
    assert "-delete" in diff_file(str(tmp_path), "delete.txt")["content"]


@pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")
def test_gui_settings_do_not_modify_engine_config(tmp_path):
    config = DEFAULT_ENGINE / "config.ini"
    # A fresh checkout has none (it is the owner's, never in git): then none may appear.
    state = lambda: config.read_bytes() if config.exists() else None  # noqa: E731
    before = state()
    settings = Settings(tmp_path)
    settings.save({"theme": "dark", "model": "local-test-model", "mcp_enabled": ["fixture"]})
    assert state() == before
    restored = Settings(tmp_path)
    assert restored.values["theme"] == "dark"
    assert restored.values["model"] == "local-test-model"
    with pytest.raises(ValueError):
        restored.save({"ollama_host": "javascript:bad"})
    with pytest.raises(ValueError):
        restored.save({"max_tool_concurrency": 100000})


@pytest.mark.skipif(os.name != "nt", reason="Windows DPAPI")
def test_saved_api_key_is_protected_and_never_returned_to_frontend(tmp_path):
    settings = Settings(tmp_path)
    settings.save({"api_key": "fixture-secret-7821"})
    assert "fixture-secret-7821" not in settings.path.read_text(encoding="utf-8")
    assert "fixture-secret-7821" not in json.dumps(settings.public())
    assert settings.public()["has_api_key"]
    assert settings.api_key() == "fixture-secret-7821"
    settings.save({"clear_api_key": True})
    assert settings.api_key() == ""
