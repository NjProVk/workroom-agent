"""File tools confirm through helpers (_edit_confirmed and the like); permissions still name the tool:
acceptEdits writes without asking, and rules about edit_file apply inside the tool as well."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent_sim.core import confirmation
from agent_sim.core.permissions import PermissionContext, isolated_permissions
from agent_sim.tools import file_tools
from agent_sim.ui import prompt_bridge


@pytest.fixture
def project(monkeypatch, tmp_path):
    monkeypatch.setattr("agent_sim.core.config.get_files_base_path", lambda: tmp_path)
    monkeypatch.setattr(file_tools, "get_files_base_path", lambda: tmp_path)
    monkeypatch.setattr("agent_sim.core.config.get_settings", lambda: SimpleNamespace(
        files_sandbox_enabled=True, file_checkpoint_limit=100, file_checkpointing_enabled=True,
        external_access_mode="deny"))
    monkeypatch.setattr(confirmation, "CONFIRMATION_INTERACTIVE", True)
    monkeypatch.setattr(confirmation, "_session_allowed_tools", set())
    monkeypatch.setattr(confirmation, "_session_scoped_calls", set())
    monkeypatch.setattr("agent_sim.ui.console.stream_file_write_preview", lambda *a, **k: None)
    file_tools.clear_read_cache()
    return tmp_path


@pytest.fixture
def asked(monkeypatch):
    questions = []

    def request(kind, message, default=None, check=None):
        questions.append(kind)
        return True, "n"
    monkeypatch.setattr(prompt_bridge, "request", request)
    return questions


def test_accept_edits_writes_and_edits_without_asking(project, asked):
    with isolated_permissions(PermissionContext(mode="acceptEdits")):
        assert file_tools.write_file.invoke({"path": "a.txt", "content": "one"}).startswith("Created")
        assert file_tools.edit_file.invoke({"path": "a.txt", "old_string": "one", "new_string": "two"}).startswith("Updated")
        assert file_tools.multi_edit.invoke({"path": "a.txt", "edits": [{"old_string": "two", "new_string": "three"}]})
        assert "Created directory" in file_tools.create_directory.invoke({"path": "sub"})
    assert (project / "a.txt").read_text() == "three"
    assert asked == []


def test_default_mode_still_asks_and_n_refuses(project, asked):
    (project / "a.txt").write_text("one", encoding="utf-8")
    with isolated_permissions(PermissionContext()):
        file_tools.edit_file.invoke({"path": "a.txt", "old_string": "one", "new_string": "two"})
    assert asked == ["tool_confirm"]
    assert (project / "a.txt").read_text() == "one"


def test_a_deny_rule_for_the_tool_holds_inside_it_even_in_accept_edits(project, asked):
    (project / "a.txt").write_text("one", encoding="utf-8")
    with isolated_permissions(PermissionContext(mode="acceptEdits", deny_rules=["edit_file(a.txt)"])):
        result = file_tools.edit_file.invoke({"path": "a.txt", "old_string": "one", "new_string": "two"})
    assert "edit_file(a.txt)" in result
    assert (project / "a.txt").read_text() == "one"
    assert asked == []
