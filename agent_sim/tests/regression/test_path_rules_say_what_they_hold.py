"""A path rule the settings page shows as in force holds in the engine: brackets in a name, a path written
another way round, "any file"; and none of that lets an allow rule through where it did not before."""
from __future__ import annotations

import os

import pytest

from agent_sim.core.permissions import (PermissionContext, check_tool_permission, isolated_permissions, path_is_blocked,
                                        tool_is_denied)


@pytest.fixture
def project(monkeypatch, tmp_path):
    root = tmp_path / "work" / "shop"
    root.mkdir(parents=True)
    (tmp_path / "work" / "other").mkdir()
    monkeypatch.setattr("agent_sim.core.config.get_files_base_path", lambda: root)
    return root


def told(tool, path=None, mode="bypassPermissions", **rules):
    with isolated_permissions(PermissionContext(mode=mode, **rules)):
        return check_tool_permission(tool, {} if path is None else {"path": str(path)}).behavior


# Brackets in a name --------------------------------------------------------------------------------------
@pytest.mark.parametrize("rule, path", [
    ("app/[id]/page.tsx", "app/[id]/page.tsx"), ("app/[id]/*", "app/[id]/page.tsx"), ("app/[id]/**", "app/[id]/new/page.tsx"),
    ("app/[...slug]/*.tsx", "app/[...slug]/page.tsx"), ("app\\[id]\\page.tsx", "./app/[id]/page.tsx"), ("[draft]*", "[draft] plan.md")])
def test_a_name_with_brackets_is_that_name(project, rule, path):
    assert told("edit_file", path, deny_rules=[f"edit_file({rule})"]) == "deny"
    assert told("write_file", path, ask_rules=[f"edit_file({rule})"]) == "ask"
    with isolated_permissions(PermissionContext(deny_rules=[f"read_file({rule})"])):
        assert path_is_blocked(path)


def test_brackets_as_a_choice_of_letters_still_work(project):
    assert told("edit_file", "src/a.c", deny_rules=["edit_file(*.[ch])"]) == "deny"
    assert told("edit_file", "src/a.py", deny_rules=["edit_file(*.[ch])"]) == "allow"
    assert told("edit_file", "app/other/page.tsx", deny_rules=["edit_file(app/[id]/*)"]) == "allow"


def test_a_command_that_names_a_folder_with_brackets_is_noticed(project):
    def run(command, **rules):
        with isolated_permissions(PermissionContext(mode="bypassPermissions", **rules)):
            return check_tool_permission("run_command", {"cmd_command": command}).behavior
    assert run("type app/[id]/page.tsx", deny_rules=["read_file(app/[id]/*)"]) == "deny"
    assert run("rm -r 'app/[id]'", deny_rules=["edit_file(app/[id]/*)"]) == "ask"
    # A rule about the project's whole path is about its files, not about every word of a command.
    whole = [f"read_file({project.as_posix()}/*)"]
    assert run("git status", deny_rules=whole) == "allow"
    assert run("type ./notes.md", deny_rules=whole) == "deny"


# Another way to the same file --------------------------------------------------------------------------------
def test_a_rule_about_a_folder_outside_holds_for_a_path_relative_to_the_project(project):
    other = (project.parent / "other").as_posix()
    for path in ("../other/a.txt", "src/../../other/a.txt", f"{other}/a.txt", f"{other}/../other/a.txt"):
        assert told("edit_file", path, deny_rules=[f"edit_file({other}/*)"]) == "deny", path
        with isolated_permissions(PermissionContext(deny_rules=[f"read_file({other}/*)"])):
            assert path_is_blocked(path), path
    assert told("edit_file", "../another/a.txt", deny_rules=[f"edit_file({other}/*)"]) == "allow"
    # The project's own file by its whole path in the rule and a short one in the call.
    assert told("edit_file", "src/a.txt", deny_rules=[f"edit_file({project.as_posix()}/src/*)"]) == "deny"


def test_a_link_does_not_lead_around_a_rule(project):
    other = project.parent / "other"
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(other), str(project / "linked"))  # needs no rights, unlike a symbolic link
    else:
        (project / "linked").symlink_to(other, target_is_directory=True)
    assert told("edit_file", "linked/a.txt", deny_rules=[f"edit_file({other.as_posix()}/*)"]) == "deny"
    assert told("edit_file", "./linked/a.txt", deny_rules=["edit_file(linked/*)"]) == "deny"


def test_a_home_folder_is_the_same_folder_written_whole(project):
    from pathlib import Path
    home = Path.home().as_posix()
    assert told("read_file", f"{home}/.ssh/id_rsa", deny_rules=["read_file(~/.ssh/*)"]) == "deny"
    assert told("read_file", "~/.ssh/id_rsa", deny_rules=[f"read_file({home}/.ssh/*)"]) == "deny"


def test_where_the_project_lies_does_not_make_a_loose_rule_hold_for_everything(project):
    # The project is in a folder called "work": the whole path of each of its files has that word.
    assert told("edit_file", "src/a.txt", deny_rules=["edit_file(*work*)"]) == "allow"
    assert told("edit_file", "src/a.txt", mode="default", allow_rules=["edit_file(*work*)"]) == "ask"
    assert told("edit_file", "src/a.txt", mode="default", allow_rules=["edit_file(*/src/*)"]) == "ask"


# Any file -----------------------------------------------------------------------------------------------------
def test_any_file_means_every_tool_that_does_the_same(project):
    for tool in ("edit_file", "write_file", "multi_edit", "delete_file"):
        assert told(tool, "a.txt", deny_rules=["edit_file(*)"]) == "deny", tool
        assert told(tool, "a.txt", ask_rules=["edit_file(*)"]) == "ask", tool
    assert told("read_file", "a.txt", deny_rules=["edit_file(*)"]) == "allow"
    for tool in ("read_file", "grep_search", "find_files", "list_directory", "write_file"):
        assert told(tool, "a.txt", deny_rules=["read_file(*)"]) == "deny", tool
    # Without a path a tool looks at the whole project: that is "any file" too.
    assert told("list_directory", deny_rules=["read_file(*)"]) == "deny"
    assert told("run_command", deny_rules=["read_file(*)"]) == "allow"
    with isolated_permissions(PermissionContext(deny_rules=["edit_file(*)"])):
        assert tool_is_denied("write_file") and tool_is_denied("edit_file") and not tool_is_denied("read_file")


# Allow rules let through no more ----------------------------------------------------------------------------------
def test_an_allow_rule_reads_the_path_as_it_leads(project):
    def allowed(rule, tool, path):
        return told(tool, path, mode="default", allow_rules=[rule]) == "allow"
    assert allowed("edit_file(src/*)", "edit_file", "src/a.txt")
    assert allowed("edit_file(src/*)", "edit_file", "lib/../src/a.txt")
    # It said "inside src" of a path that leaves it.
    assert not allowed("edit_file(src/*)", "edit_file", "src/../.env")
    assert not allowed("edit_file(src/*)", "edit_file", "src/../../other/a.txt")
    assert not allowed("edit_file(*)", "write_file", "a.txt")
    assert not allowed("edit_file(app/[id]/*)", "edit_file", "app/other/a.txt")
    assert allowed("edit_file(app/[id]/*)", "edit_file", "app/[id]/a.txt")
