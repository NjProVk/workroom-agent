"""A rule of the user's holds for whoever works and however the command is written: a subagent that runs already, a
session the agent started in a folder of the project, "git  push" and cmd /c "git push"."""
from __future__ import annotations

import base64

import pytest

from agent_sim.core import permissions
from agent_sim.core.command_split import deny_prefixes
from agent_sim.core.permissions import PermissionContext, check_tool_permission, isolated_permissions, path_is_blocked


@pytest.fixture
def shop(monkeypatch, tmp_path):
    root = tmp_path / "shop"
    for name in ("config/keys.json", "config/deep/a.txt", "config/open.json", "src/a.txt"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text("{}", encoding="utf-8")
    monkeypatch.setattr("agent_sim.core.config.get_files_base_path", lambda: root)
    return root


def judged(tool, args, context):
    with isolated_permissions(context):
        return check_tool_permission(tool, args).behavior


# A subagent at work --------------------------------------------------------------------------------------------
def test_a_change_of_the_rules_reaches_a_subagent_at_its_next_call(shop):
    main = PermissionContext("bypassPermissions", allow_rules=["run_command(npm test*)"])
    helper = main.for_worker()
    below = helper.for_worker()  # a subagent of a subagent
    push, write = ("run_command", {"cmd_command": "git push --force"}), ("write_file", {"path": "src/a.txt"})
    assert judged(*push, helper) == judged(*write, below) == "allow"
    main.deny_rules[:] = ["run_command(git push*)"]  # as the app's words come in (sim_gui/engine/worker.py)
    assert judged(*push, helper) == judged(*push, below) == "deny" and judged(*write, helper) == "allow"
    main.ask_rules.append("edit_file(src/*)")
    assert judged(*write, helper) == "deny"  # nobody to ask
    main.ask_rules.clear()
    main.mode = "plan"
    assert helper.mode == below.mode == "plan" and judged(*write, helper) == judged(*write, below) == "deny"
    main.mode = "default"
    assert helper.mode == "default"
    main.mode = "bypassPermissions"
    assert judged(*write, helper) == "allow"
    with isolated_permissions(helper):
        main.deny_rules[:] = ["read_file(config/*)"]
        assert path_is_blocked("config/keys.json")


def test_a_subagent_never_gets_more_than_it_was_given(shop):
    main = PermissionContext("default")
    helper = main.for_worker()
    planner = main.for_worker("plan")
    main.mode = "bypassPermissions"
    assert helper.mode == "default" and planner.mode == "plan"
    helper.mode = "plan"  # its own setting (Settings -> Subagents)
    assert main.mode == "bypassPermissions" and helper.mode == "plan"
    assert judged("write_file", {"path": "src/a.txt"}, helper) == "deny"


# A session started in a folder of the project ---------------------------------------------------------------------
@pytest.mark.parametrize("rule", ["config/keys.json", "./config/keys.json", "config/*", "config", "*/keys.json", "config/**/*.json"])
def test_rules_of_the_chat_that_started_it_are_read_from_that_chats_folder(shop, monkeypatch, rule):
    child = shop / "config"
    monkeypatch.setattr("agent_sim.core.config.get_files_base_path", lambda: child)
    for kind in ("read_file", "edit_file"):
        context = PermissionContext("bypassPermissions", deny_rules=[f"{kind}({rule})"], rule_roots=[shop])
        for path in ("keys.json", "./keys.json", child / "keys.json", "../config/keys.json"):
            assert judged("read_file" if kind == "read_file" else "write_file", {"path": str(path)}, context) == "deny", (rule, path)
            assert judged("delete_file", {"path": str(path)}, context.for_worker()) == "deny"
        assert judged("delete_file", {"path": "."}, context) == "deny"
    read = PermissionContext("bypassPermissions", deny_rules=[f"read_file({rule})"], rule_roots=[shop])
    assert judged("run_command", {"cmd_command": "type keys.json"}, read) == "deny"
    with isolated_permissions(read):
        assert path_is_blocked(child / "keys.json")


def test_its_own_folder_counts_as_well_and_the_rest_stays_open(shop, monkeypatch):
    child = shop / "config"
    monkeypatch.setattr("agent_sim.core.config.get_files_base_path", lambda: child)
    context = PermissionContext("bypassPermissions", deny_rules=["read_file(config/keys.json)", "read_file(deep/*)"], rule_roots=[shop])
    assert judged("read_file", {"path": "deep/a.txt"}, context) == "deny"
    assert judged("read_file", {"path": "open.json"}, context) == "allow"
    # An allow rule is not read from there: it would let through what it did not.
    allowed = PermissionContext("default", allow_rules=["edit_file(config/*)"], rule_roots=[shop])
    assert judged("edit_file", {"path": "open.json"}, allowed) == "ask"


# A command, however it is written ------------------------------------------------------------------------------------
ENCODED = base64.b64encode("git push --force".encode("utf-16-le")).decode()
PUSHES = ["git push", "git push --force", "git  push --force", " git\tpush", "git.exe push", "GIT.EXE push" if permissions.ANY_CASE else "git push", '"git" push', "'git' push", "& git push",
          '& "C:\\Program Files\\Git\\cmd\\git.exe" push', "/usr/bin/git push", "(git push --force)", "$(git push)", 'echo "$(git push)"', "`git push`", "gi`t push", "g^it push", "git p\"us\"h",
          "cmd /c git push --force", 'cmd /c "git push"', "cmd.exe /s /c \"git  push\"", "powershell -NoProfile -Command git push", "pwsh -c 'git push'", f"powershell -enc {ENCODED}", "bash -lc 'git push'",
          "cmd /c powershell -c git push", "git -C . push --force", "git -C 'my repo' -c a.b=c push", "git --git-dir=.git --no-pager push", "git --work-tree . push", "if ($true) { git push --force }",
          "cd src && git push", "npm test; git push", "npm test | git push", "sudo git push", "env A=1 git push", "A=1 git push", "timeout 5 git push", "xargs -n1 git push", "start /b git push",
          "Start-Process git -ArgumentList 'push --force'", "iex 'git push'", "eval \"git push\"", "g\\it push"]


@pytest.mark.parametrize("command", PUSHES)
def test_a_deny_on_a_command_holds_however_it_is_written(shop, command):
    for rule in ("run_command(git push*)", "run_command(git  push*)", "run_command(git.exe push*)"):
        assert judged("run_command", {"cmd_command": command}, PermissionContext("bypassPermissions", deny_rules=[rule])) == "deny", rule
        assert judged("terminal_run", {"command": command}, PermissionContext("bypassPermissions", ask_rules=[rule])) == "ask", rule


@pytest.mark.parametrize("command", ["git status", "git  pull", "git log --grep push", "echo git push", 'echo "git push"', "git stash push", "git commit -m 'git push later'", "legit push", "git-lfs push",
                                     "npm run push", "rg 'git push' docs", "git config push.default simple"])
def test_other_commands_are_not_taken_for_it(shop, command):
    assert judged("run_command", {"cmd_command": command}, PermissionContext("bypassPermissions", deny_rules=["run_command(git push*)"])) == "allow"


@pytest.mark.parametrize("command", [one for one in PUSHES if not one.startswith("GIT")])
def test_an_allow_rule_reads_a_command_as_it_did(shop, command):
    plain = command.strip() in ("git push", "git push --force", "& git push")
    assert judged("run_command", {"cmd_command": command}, PermissionContext("default", allow_rules=["run_command(git push*)"])) == ("allow" if plain else "ask")


@pytest.mark.parametrize("command", [*PUSHES, "python script.py --all", "npm run build", "rm -rf build", "del [draft].txt", "node -e \"console.log(1)\"", "x" * 500, "A=1", "(", "ls *.py", "cd src", "cd src && npm test"])
def test_deny_always_makes_a_rule_that_holds_for_the_command_itself(shop, command):
    offered = deny_prefixes(command)
    assert 1 <= len(offered) <= 4
    for prefix in offered:
        assert prefix and len(prefix) <= 270 and prefix == " ".join(prefix.split())
        context = PermissionContext("bypassPermissions", deny_rules=[f"run_command({prefix}*)"])
        assert judged("run_command", {"cmd_command": command}, context) == "deny", prefix
    if "push" in command and command != "g\\it push":
        assert "git push" in [one.lower() for one in offered], offered


def test_deny_always_names_what_is_done():
    assert deny_prefixes("cd src && npm test") == ["npm test"]
    assert deny_prefixes("npm test && git push --force") == ["npm test", "git push"]
    assert deny_prefixes('cmd /c "git  push" --force') == ["git push"]
    assert deny_prefixes("sudo rm -rf build") == ["rm -rf"]
    assert deny_prefixes("git  push --force") == deny_prefixes('& "C:\\Git\\cmd\\git.exe" -C . push') == ["git push"]


# A disk that does not tell .ENV from .env -------------------------------------------------------------------------------
def test_on_a_mac_a_deny_holds_in_any_case_and_an_allow_does_not_widen(shop, monkeypatch):
    monkeypatch.setattr(permissions, "ANY_CASE", True)
    monkeypatch.setattr(permissions, "ALLOW_ANY_CASE", False)
    permissions._pattern.cache_clear()
    for path in (".ENV", ".env", "Config/Keys.JSON"):
        assert judged("read_file", {"path": path}, PermissionContext("bypassPermissions", deny_rules=["read_file(.env)", "read_file(config/keys.json)"])) == "deny", path
    # One letter written as one sign or as two.
    assert judged("read_file", {"path": "cafe\u0301.txt"}, PermissionContext("bypassPermissions", deny_rules=["read_file(caf\u00e9.txt)"])) == "deny"
    assert judged("edit_file", {"path": ".ENV"}, PermissionContext("default", allow_rules=["edit_file(.env)"])) == "ask"
    assert judged("edit_file", {"path": ".env"}, PermissionContext("default", allow_rules=["edit_file(.env)"])) == "allow"
    permissions._pattern.cache_clear()
