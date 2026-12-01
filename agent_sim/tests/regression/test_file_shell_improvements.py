"""File boundaries, context-friendly reads, checkpoints, search and owned jobs."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from agent_sim.core import background_tasks as jobs
from agent_sim.core.file_history import FileHistory, get_file_history
from agent_sim.core.permissions import PermissionContext, isolated_permissions
from agent_sim.tools import console_tools, file_tools


@pytest.fixture
def project(monkeypatch, tmp_path):
    monkeypatch.setattr("agent_sim.core.config.get_files_base_path", lambda: tmp_path)
    monkeypatch.setattr(file_tools, "get_files_base_path", lambda: tmp_path)
    monkeypatch.setattr(console_tools, "get_files_base_path", lambda: tmp_path)
    monkeypatch.setattr("agent_sim.core.config.get_settings", lambda: SimpleNamespace(
        files_sandbox_enabled=True, file_checkpoint_limit=100, file_checkpointing_enabled=True,
        command_default_timeout_ms=10000, command_max_timeout_ms=20000))
    monkeypatch.setattr("agent_sim.core.tool_results._session_dir", tmp_path / ".session")
    monkeypatch.setattr("agent_sim.core.confirmation.CONFIRMATION_INTERACTIVE", False)
    monkeypatch.setattr("agent_sim.ui.console.stream_file_write_preview", lambda *a, **k: None)
    file_tools.clear_read_cache()
    with isolated_permissions(PermissionContext(mode="bypassPermissions")):
        yield tmp_path
    for task in list(jobs.background_tasks.tasks.values()):
        if not task.done.is_set():
            jobs.background_tasks.stop(task.id)


def test_read_numbers_cache_refresh_empty_and_force(project):
    path = project / "code.py"
    path.write_text("first\nsecond\nthird\n", encoding="utf-8")
    args = {"path": "code.py", "start_line": 2, "max_lines": 1}
    assert "     2\tsecond" in file_tools.read_file.invoke(args)
    assert file_tools.FILE_UNCHANGED_STUB == file_tools.read_file.invoke(args)
    assert "second" in file_tools.read_file.invoke({**args, "force": True})
    path.write_text("first\nchanged line\nthird\n", encoding="utf-8")
    assert "changed line" in file_tools.read_file.invoke(args)
    file_tools.clear_read_cache()
    assert "changed line" in file_tools.read_file.invoke(args)
    (project / "empty.txt").touch()
    assert "[Empty file]" in file_tools.read_file.invoke({"path": "empty.txt"})


def test_full_read_remains_token_guarded(project, monkeypatch):
    (project / "huge.txt").write_text("a whole line of text\n" * 100, encoding="utf-8")
    monkeypatch.setattr(file_tools, "FULL_READ_MAX_TOKENS", 15)
    result = file_tools.read_file.invoke({"path": "huge.txt", "full": True, "max_lines": 2})
    assert "[PARTIAL READ]" in result
    # Numbering contributes tokens too; the tokenizer may fit only part of the
    # second line. Verify the real continuation instead of assuming two lines.
    import re
    cursor = re.search(r"start_line=(\d+), start_column=(\d+)", result)
    assert cursor and tuple(map(int, cursor.groups())) > (1, 1)
    body = result.split("\n\n", 1)[1].split("\n\n...[To continue", 1)[0]
    assert file_tools.count_tokens(body) <= 15
    assert len(result) < 1000


def test_long_line_is_bounded_and_resumes_without_losing_characters(project):
    (project / "line.txt").write_text("0123456789abcdefghij\nnext\n", encoding="utf-8")
    result = file_tools.read_file.invoke({"path": "line.txt", "max_chars": 10})
    assert "0123456789" in result and "abcdefghij" not in result
    assert "start_line=1, start_column=11" in result
    following = file_tools.read_file.invoke({"path": "line.txt", "max_chars": 10, "start_column": 11})
    assert "abcdefghij" in following
    assert "start_line=1, start_column=21" in following


def test_path_boundary_and_extra_directory(project):
    sibling = project.parent / "outside.txt"
    assert "Access denied" in file_tools.read_file.invoke({"path": str(sibling)})
    assert "Access denied" in file_tools.read_file.invoke({"path": "../outside.txt"})
    result = console_tools.run_command.invoke({"cmd_command": "echo ignored", "cwd": ".."})
    assert "Access denied" in result


def test_glob_language_modes_and_crossline_regex(project):
    (project / "main.py").write_text("def alpha():\n    return 42\nalpha()\n", encoding="utf-8")
    (project / "other.js").write_text("alpha();\n", encoding="utf-8")
    (project / "nested").mkdir()
    (project / "nested" / "more.py").write_text("alpha()\n", encoding="utf-8")
    names = file_tools.grep_search.invoke({"path": ".", "query": "alpha", "file_type": "py",
                                         "file_pattern": "**/*.py"})
    assert "main.py" in names and "nested/more.py" in names and "other.js" not in names
    counts = file_tools.grep_search.invoke({"path": ".", "query": "alpha", "output_mode": "count", "file_type": "py"})
    assert "main.py:2" in counts and "nested/more.py:1" in counts
    content = file_tools.grep_search.invoke({"path": "main.py", "query": "def alpha.*?return 42",
        "is_regex": True, "multiline": True, "output_mode": "content", "context_lines": 0})
    assert "main.py:1: def alpha():" in content and "main.py:2:     return 42" in content
    invalid = file_tools.grep_search.invoke({"path": ".", "query": "[", "is_regex": True})
    assert "invalid regular expression" in invalid


def test_actual_changes_checkpoint_creation_edit_and_rewind(project):
    path = project / "new.txt"
    assert file_tools.write_file.invoke({"path": "new.txt", "content": "first"}).startswith("Created: new.txt")
    assert len(get_file_history().snapshots) == 1
    assert "unchanged" in file_tools.write_file.invoke({"path": "new.txt", "content": "first"})
    assert len(get_file_history().snapshots) == 1
    assert file_tools.edit_file.invoke({"path": "new.txt", "old_string": "first", "new_string": "second"}).startswith("Updated new.txt")
    assert path.read_text() == "second"
    assert "Restored 1" in get_file_history().rewind(1)
    assert path.read_text() == "first"
    assert "Restored 1" in get_file_history().rewind(1)
    assert not path.exists()


def test_rewind_preflights_external_edits_and_multiple_versions(project):
    path = project / "file.txt"
    path.write_text("zero", encoding="utf-8")
    history = FileHistory(project / "history", max_snapshots=2)
    history.write(path, b"one")
    history.write(path, b"two")
    path.write_text("external edit", encoding="utf-8")
    assert "refused" in history.rewind(2)
    assert path.read_text() == "external edit" and len(history.snapshots) == 2
    path.write_text("two", encoding="utf-8")
    assert "Restored 2" in history.rewind(2)
    assert path.read_text() == "zero"


def test_history_bound_and_optimistic_edit_check(project):
    path = project / "file.txt"
    path.write_text("zero", encoding="utf-8")
    history = FileHistory(project / "history", max_snapshots=2)
    for data in (b"one", b"two", b"three"):
        history.write(path, data)
    assert len(history.snapshots) == 2
    assert len(list((project / "history").glob("*.bak"))) == 2
    with pytest.raises(RuntimeError, match="changed since"):
        history.write(path, b"not written", expected=b"old")
    assert path.read_bytes() == b"three"


def _python_command(source):
    if os.name == "nt":
        return f'& "{sys.executable}" -c "{source}"'
    return f"{shlex.quote(sys.executable)} -c {shlex.quote(source)}"


def test_background_output_is_disk_backed_bounded_and_has_exit_status(project):
    result = console_tools.run_command.invoke({"cmd_command": _python_command("print('Z' * 100000)"), "background": True})
    info = json.loads(result)
    task = jobs.background_tasks.tasks[info["task_id"]]
    assert task.done.wait(10)
    output = jobs.task_output.invoke({"task_id": task.id, "max_chars": 2000})
    header, text = output.split("\n", 1)
    assert json.loads(header)["status"] == "completed"
    assert json.loads(header)["truncated"]
    assert len(text) <= 2000
    assert task.output.stat().st_size > 100000
    assert "already finished" in jobs.task_stop.invoke({"task_id": task.id})


def test_background_stop_targets_owned_process_and_timeout_is_validated(project):
    command = _python_command("import time; time.sleep(60)")
    info = json.loads(console_tools.run_command.invoke({"cmd_command": command, "run_in_background": True}))
    task = jobs.background_tasks.tasks[info["task_id"]]
    assert "Stopped task" in jobs.task_stop.invoke({"task_id": task.id})
    assert task.done.wait(5) and task.process.poll() is not None
    # A foreground timeout above the limit is clamped, and the agent is told how to run longer work.
    clamped = console_tools.run_command.invoke({"cmd_command": "echo x", "timeout": 21})
    assert "timeout clamped to 20s (requested 21s)" in clamped and "background=True" in clamped
    assert "unknown background task" in jobs.task_output.invoke({"task_id": "invalid"})


def test_network_facade_uses_live_mcp_implementation_and_preserves_proxy_schema():
    # The network tools are an MCP server of the owner's own (agent_sim/mcp_tools, not in the repository).
    server = pytest.importorskip("agent_sim.mcp_tools.network.server")
    from agent_sim.tools import internet

    assert internet.http_request.func is server.http_request
    assert internet.dns_lookup.func is server.dns_lookup
    assert internet.check_internet.func is server.check_internet
    assert "proxy" in internet.http_request.args
    assert "Invalid URL" in internet.http_request.invoke({"method": "GET", "url": "invalid"})


def test_archive_is_excluded_from_search(project):
    archive = project / "_archive"
    archive.mkdir()
    (archive / "old.py").write_text("uniquely_archived_symbol", encoding="utf-8")
    assert "No matches" in file_tools.grep_search.invoke({"path": ".", "query": "uniquely_archived_symbol"})
