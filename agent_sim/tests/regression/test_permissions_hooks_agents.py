"""Permission precedence, hook isolation, explicit plan approval and worker limits."""
import asyncio
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from agent_sim.core import confirmation, hooks, plan_mode
from agent_sim.core.permissions import (
    PermissionContext, check_tool_permission, isolated_permissions, permission_granted,
    resolve_allowed_path, tool_is_denied,
)
from agent_sim.core.subagents import AgentDefinition, SubagentManager, load_agent_definitions, select_agent_tools


def test_deny_overrides_allow_modes_and_chained_commands():
    context = PermissionContext(mode="bypassPermissions", allow_rules=["Bash(git *)"],
                                deny_rules=["run_command(git push *)"])
    with isolated_permissions(context):
        assert check_tool_permission("run_command", {"cmd_command": "git status"}).behavior == "allow"
        assert check_tool_permission("run_command", {"cmd_command": "git push --force"}).behavior == "deny"
        assert check_tool_permission("run_command", {"cmd_command": "git status; git push --force"}).behavior == "deny"
    with isolated_permissions(PermissionContext(allow_rules=["Bash(git *)"])):
        assert check_tool_permission("run_command", {"cmd_command": "git status; Remove-Item x"}).behavior == "ask"


@pytest.mark.parametrize("command", [
    "git status $(Write-Output dangerous)", "git status > output.txt",
    "git status `whoami", "git status { Remove-Item x }", "git status < input.txt",
])
def test_shell_expression_never_matches_prefix_allow_rule(command):
    with isolated_permissions(PermissionContext(allow_rules=["run_command(git status*)"])):
        assert check_tool_permission("run_command", {"cmd_command": command}).behavior == "ask"


@pytest.mark.skipif(os.name != "nt", reason="PowerShell commands are case-insensitive on Windows")
def test_windows_command_case_cannot_bypass_deny():
    with isolated_permissions(PermissionContext(mode="bypassPermissions", deny_rules=["run_command(git push *)"])):
        assert check_tool_permission("run_command", {"cmd_command": "GIT Push --force"}).behavior == "deny"


@pytest.mark.parametrize("parent,requested,expected", [
    ("default", "acceptEdits", "default"),
    ("default", "bypassPermissions", "default"),
    ("acceptEdits", "bypassPermissions", "acceptEdits"),
    ("plan", "default", "plan"),
    ("plan", "acceptEdits", "plan"),
    ("plan", "bypassPermissions", "plan"),
    ("acceptEdits", "default", "default"),
    ("bypassPermissions", "acceptEdits", "acceptEdits"),
    ("bypassPermissions", "default", "default"),
    ("bypassPermissions", "plan", "plan"),
    ("default", None, "default"),
])
def test_agent_definition_cannot_elevate_inherited_permission_mode(parent, requested, expected):
    child = PermissionContext(mode=parent).for_worker(requested)
    assert child.mode == expected
    assert child.avoid_permission_prompts


def test_plan_mode_and_background_cannot_use_legacy_grants(monkeypatch):
    calls = []

    @confirmation.require_confirmation(skip_if=lambda _: True)
    def edit_file(path):
        calls.append(path)
        return "edited"

    monkeypatch.setattr(confirmation, "CONFIRMATION_INTERACTIVE", False)
    with isolated_permissions(PermissionContext(mode="plan", allow_rules=["edit_file(*)"])):
        assert "Plan mode" in edit_file("x")
    with isolated_permissions(PermissionContext(avoid_permission_prompts=True)):
        assert "Background" in edit_file("x")
        assert not confirmation.confirm_action("Should never show UI")
    assert calls == []


def test_blanket_deny_hides_tools_but_argument_rules_do_not():
    with isolated_permissions(PermissionContext(deny_rules=["mcp__server", "edit_file(secret/**)"])):
        assert tool_is_denied("mcp__server__write")
        assert not tool_is_denied("edit_file")


def test_mcp_server_rules_match_actual_unprefixed_and_collision_names(monkeypatch):
    from agent_sim.core import tool_meta

    for name in ("click", "browser__click"):
        monkeypatch.setitem(tool_meta.TOOL_META, name,
                            tool_meta.ToolMeta(name=name, is_mcp=True, server="browser", read_only=True))
    with isolated_permissions(PermissionContext(deny_rules=["mcp__browser"])):
        assert tool_is_denied("click") and tool_is_denied("browser__click")
        assert check_tool_permission("click", {}).behavior == "deny"
    with isolated_permissions(PermissionContext(deny_rules=["mcp__browser__*"])):
        assert tool_is_denied("click")


def test_argument_scoped_approval_reaches_bound_defaults_without_extra_prompt(monkeypatch):
    @confirmation.require_confirmation()
    def write_file(path, content="default"):
        return content

    monkeypatch.setattr(confirmation, "confirm_action", lambda *a, **k: pytest.fail("Duplicate confirmation"))
    with isolated_permissions(PermissionContext()), permission_granted("write_file", {"path": "x"}):
        assert write_file("x") == "default"


def test_file_edit_session_grant_covers_later_arguments(monkeypatch):
    from agent_sim.ui import prompt_bridge

    answers = iter(["a", "n"])
    monkeypatch.setattr(prompt_bridge, "request", lambda *a, **k: (True, next(answers)))
    monkeypatch.setattr(confirmation, "CONFIRMATION_INTERACTIVE", True)
    monkeypatch.setattr(confirmation, "_session_scoped_calls", set())
    monkeypatch.setattr(confirmation, "_session_allowed_tools", set())
    calls = []

    @confirmation.require_confirmation()
    def write_file(path, content):
        calls.append((path, content))
        return "written"

    with isolated_permissions(PermissionContext()):
        assert write_file("x", "one") == "written"
        assert write_file("x", "one") == "written"
        assert write_file("x", "changed") == "written"
    assert calls == [("x", "one"), ("x", "one"), ("x", "changed")]


def test_resolved_path_boundary_and_additional_directories(tmp_path, monkeypatch):
    from agent_sim.core import config

    root, extra = tmp_path / "root", tmp_path / "extra"
    root.mkdir()
    extra.mkdir()
    monkeypatch.setattr(config, "get_settings", lambda: SimpleNamespace(files_sandbox_enabled=True))
    monkeypatch.setattr(confirmation, "confirm_action", lambda *a, **k: False)
    with isolated_permissions(PermissionContext()):
        assert resolve_allowed_path("a.txt", root) == root / "a.txt"
        with pytest.raises(PermissionError):
            resolve_allowed_path("../extra/a.txt", root)
    with isolated_permissions(PermissionContext(additional_working_directories=[extra])):
        assert resolve_allowed_path(extra / "a.txt", root) == extra / "a.txt"


def test_own_session_artifacts_are_readable_from_project_root(tmp_path, monkeypatch):
    from agent_sim.core import config, tool_results

    root, session = tmp_path / "project", tmp_path / "session"
    root.mkdir()
    session.mkdir()
    monkeypatch.setattr(config, "get_settings", lambda: SimpleNamespace(files_sandbox_enabled=True))
    monkeypatch.setattr(tool_results, "get_session_dir", lambda: session)
    with isolated_permissions(PermissionContext()):
        assert resolve_allowed_path(session / "tool-results" / "a.txt", root) == session / "tool-results" / "a.txt"


def test_hooks_preserve_api_input_and_deny_wins():
    args = {"path": "a"}
    payload = {"args": args}

    def mutate(observed):
        observed["args"]["path"] = "b"
        return {"updatedInput": observed["args"], "behavior": "deny", "reason": "policy"}

    with hooks.isolated_hooks({"pre_tool_use": [mutate, {"behavior": "allow"}]}):
        result = hooks.dispatch("pre_tool_use", payload)
    assert result == {"updated_input": {"path": "b"}, "behavior": "deny", "reason": "policy"}
    assert args == {"path": "a"}


def test_after_a_refusal_the_other_hooks_are_not_asked():
    """The next hook may show the user a card about a call that will not run."""
    asked = []
    refuse = {"behavior": "deny", "reason": "policy"}
    with hooks.isolated_hooks({"pre_tool_use": [refuse, lambda payload: asked.append(payload)]}):
        assert hooks.dispatch("pre_tool_use", {"name": "x"}) == refuse
        assert asyncio.run(hooks.adispatch("pre_tool_use", {"name": "x"})) == refuse
    assert asked == []


def test_async_hook_callbacks():
    async def callback(payload):
        await asyncio.sleep(0)
        return {"behavior": "ask", "reason": payload["name"]}

    with hooks.isolated_hooks({"pre_tool_use": [callback]}):
        assert asyncio.run(hooks.adispatch("pre_tool_use", {"name": "x"}))["reason"] == "x"


def test_plan_requires_human_approval_and_restores_mode(tmp_path, monkeypatch):
    from agent_sim.core import tool_results

    monkeypatch.setattr(tool_results, "get_session_dir", lambda: tmp_path)
    monkeypatch.setattr(confirmation, "confirm_action", lambda *a, **k: False)
    with isolated_permissions(PermissionContext(mode="acceptEdits")) as context:
        assert "Plan ID:" in plan_mode.enter_plan_mode()
        assert context.mode == "plan"
        assert "not approved" in plan_mode.exit_plan_mode("1. Update module\n2. Run tests")
        state = plan_mode.get_plan_state()
        assert state.path.read_text().startswith("1. Update module")
        assert state.status == "pending_approval" and context.mode == "plan"
        assert "The plan is approved. Permission mode: acceptEdits." in plan_mode.plan_command("approve")
        assert "No plan waits for approval." in plan_mode.plan_command("approve")
        assert context.mode == "acceptEdits"


def test_definitions_validate_and_tools_cannot_delegate(tmp_path):
    folder = tmp_path / "worker"
    folder.mkdir()
    (folder / "prompt.md").write_text("Explore only", encoding="utf-8")
    (folder / "meta.yaml").write_text("description: Worker\ntools: [read_file, delegate_task, edit_file]\ndisallowed_tools: [edit_file]\nmax_turns: 8\npermission_mode: plan", encoding="utf-8")
    definition = load_agent_definitions(tmp_path)["worker"]
    assert definition.max_turns == 8
    with isolated_permissions(PermissionContext()):
        selected = select_agent_tools([SimpleNamespace(name=name) for name in ["read_file", "delegate_task", "edit_file"]], definition)
    assert [tool.name for tool in selected] == ["read_file"]
    (folder / "meta.yaml").write_text("description: Worker\nmax_turns: 0", encoding="utf-8")
    with pytest.raises(ValueError, match="positive integer"):
        load_agent_definitions(tmp_path)


@pytest.mark.parametrize("mode", ["plan", "default", "acceptEdits", "bypassPermissions"])
def test_a_role_that_works_may_do_what_its_agent_may(monkeypatch, mode):
    """general-purpose works "under inherited permissions": it was put back to asking, and in the background nobody
    is there to ask, so in a chat that accepts edits it could not write a file."""
    async def run():
        manager, seen = SubagentManager(None, []), {}
        manager.set_enabled(True)

        async def execute(task, control):
            from agent_sim.core.permissions import get_permission_context
            seen[task] = get_permission_context().mode
            return "done"

        monkeypatch.setattr(manager, "_execute", execute)
        with isolated_permissions(PermissionContext(mode=mode)):
            for role in ("general-purpose", "verification", "explore", "plan"):
                await manager.delegate(role, agent=role, background=False)
        return seen

    assert asyncio.run(run()) == {"general-purpose": mode, "verification": mode, "explore": "plan", "plan": "plan"}


def test_the_role_that_checks_has_no_tool_that_changes_files():
    from agent_sim.core.permissions import _WRITE_TOOLS
    checks = load_agent_definitions()["verification"]
    with isolated_permissions(PermissionContext(mode="bypassPermissions")):
        left = select_agent_tools([SimpleNamespace(name=name) for name in [*sorted(_WRITE_TOOLS), "run_command", "read_file"]], checks)
    assert [tool.name for tool in left] == ["run_command", "read_file"]


def test_a_role_says_nothing_of_the_mode_and_keeps_the_agents(tmp_path):
    folder = tmp_path / "worker"
    folder.mkdir()
    (folder / "prompt.md").write_text("Work", encoding="utf-8")
    (folder / "meta.yaml").write_text("description: Worker", encoding="utf-8")
    assert load_agent_definitions(tmp_path)["worker"].permission_mode == "inherit"


def test_background_worker_inherits_narrowed_policy_and_returns_result(monkeypatch):
    async def run():
        manager = SubagentManager(None, [])
        manager.set_enabled(True)
        manager.definitions["inspect"] = AgentDefinition("inspect", "Inspect", "Only read", permission_mode="plan")
        release = asyncio.Event()

        async def execute(task, control):
            from agent_sim.core.permissions import get_permission_context
            assert get_permission_context().mode == "plan"
            assert get_permission_context().avoid_permission_prompts
            await release.wait()
            return "finding"

        monkeypatch.setattr(manager, "_execute", execute)
        with isolated_permissions(PermissionContext()):
            reply = await manager.delegate("task", agent="inspect", background=True)
        assert "task_id:" in reply
        job = next(iter(manager.jobs.values()))
        assert job["status"] == "running"
        release.set()
        await job["monitor"]
        assert '"result": "finding"' in manager.output(job["id"])

    asyncio.run(run())
