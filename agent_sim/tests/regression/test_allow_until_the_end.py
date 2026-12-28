"""What "Allow such until the end of the chat" allows: this command with other arguments, never any command at all."""
import os

import pytest

from agent_sim.core.command_split import allow_patterns
from agent_sim.core.permissions import PermissionContext, check_tool_permission, isolated_permissions, same_command


def rules(*patterns):
    return [f"run_command({one})" for pattern in patterns for one in ((pattern, pattern[:-2]) if pattern.endswith(" *") else (pattern,))]


def allowed(command, *patterns, **more):
    with isolated_permissions(PermissionContext(allow_rules=rules(*patterns), **more)):
        return check_tool_permission("run_command", {"cmd_command": command}).behavior == "allow"


@pytest.mark.parametrize("command, patterns", [
    ("python scripts/recount.py --from 2026-01-01 --dry-run", ["python scripts/recount.py *"]),
    ("python scripts/recount.py --from 2026-01-01 | tee /tmp/recount.txt", ["python scripts/recount.py *", "tee /tmp/recount.txt *"]),
    ("python -m pytest -q tests/test_cart.py", ["python -m pytest *"]),
    ("pytest -q tests/test_cart.py 2>&1 | tail -5", ["pytest *", "tail *"]),
    ("npm run build", ["npm run build *"]),
    ("npm test", ["npm test *"]),
    ("git status", ["git status *"]),
    ("cd web && npm run lint", ["cd *", "npm run lint *"]),
    ("docker compose up -d", ["docker compose up *"]),
    ("ls -la src", ["ls *"]),
    ("python3.12 -m pytest", ["python3.12 -m pytest *"]),
])
def test_such_is_the_program_and_what_it_is_told_to_do(command, patterns):
    assert allow_patterns(command) == patterns
    assert allowed(command, *patterns)


@pytest.mark.parametrize("command", [
    "python -c \"import shutil\"", "node -e 1", "sudo apt install jq", "bash -c ls", "cmd /c dir", "powershell -Command ls", "rm -rf build", "git -C ../other push", "FOO=1 npm test",
    "\"C:/Program Files/tool.exe\" --go", "xargs rm", "curl -s https://example.com/x", "kill -9 12", "git push", "npm publish",
])
def test_what_runs_anything_or_takes_away_is_allowed_word_for_word(command):
    assert allow_patterns(command) == [command]
    assert allowed(command, *allow_patterns(command))
    assert not allowed(command + " more", *allow_patterns(command))


def test_signs_of_a_pattern_in_a_command_are_only_signs():
    command = "rm -rf build/*.tmp file[1].txt what?"
    patterns = allow_patterns(command)
    assert allowed(command, *patterns)
    assert not allowed("rm -rf build/precious.tmp file1.txt whatx", *patterns)


@pytest.mark.parametrize("command", ["pytest > report.txt", "echo $(cat key)", "echo `id`", "for x in a b; do echo $x; done", "cat <<EOF\nx\nEOF", "echo \"a; b\"", "", "rm " + "x" * 300])
def test_no_rule_is_offered_where_none_can_hold(command):
    assert allow_patterns(command) == []


def test_a_line_no_pattern_can_hold_for_is_allowed_word_for_word_and_nothing_else_is():
    """python -c "print('3 passed')": its brackets make no pattern possible. Allowed until the end of the chat it is this very command, and the
    script after it is asked about."""
    line = "python -c \"print('3 passed')\""
    rule = [f"run_command({same_command({'cmd_command': line})})"]

    def may(command, name="run_command", **more):
        with isolated_permissions(PermissionContext(allow_rules=rule)):
            return check_tool_permission(name, {"cmd_command": command, **more}).behavior == "allow"
    assert may(line) and may(line + "\n") and may(line, description="said otherwise", timeout=5)
    with isolated_permissions(PermissionContext(allow_rules=rule)):
        assert check_tool_permission("terminal_run", {"command": line}).behavior == "allow"  # the chat's console runs the same
    for other in ("python - <<'EOF'\nprint(1)\nEOF", "python -c \"print('4 passed')\"", line + " ", line + " && rm -rf build", "cd .. && " + line, line.upper(), ""):
        assert may(other) is (other.strip() == line), other
    assert not may(line, cwd="..") and not may(line, env={"PATH": "/tmp/evil"})  # in another folder it is another command
    assert not may(line, name="ssh_run_command")
    with isolated_permissions(PermissionContext(allow_rules=rule, deny_rules=["run_command(python*)"])):
        assert check_tool_permission("run_command", {"cmd_command": line}).behavior == "deny"


def test_every_part_of_a_line_needs_a_rule_of_its_own():
    mine = ("python scripts/recount.py *", "tail *")
    assert allowed("python scripts/recount.py --all 2>&1 | tail -3", *mine)
    assert allowed("python scripts/recount.py", *mine)
    assert not allowed("python scripts/recount.py --all && rm -rf /", *mine)
    assert not allowed("python scripts/recount.pyc", *mine)
    assert not allowed("python scripts/recount.py > /etc/passwd", *mine)
    assert not allowed("python scripts/recount.py $(rm -rf /)", *mine)
    assert not allowed("tail -3 & python other.py", *mine)
    assert not allowed("python scripts/recount.py --all\nrm -rf /", *mine)


def test_what_is_refused_or_asked_by_a_rule_stays_so():
    assert not allowed("git push origin main", "git push origin main", deny_rules=["run_command(git push*)"])
    assert not allowed("git push origin main", "git push origin main", ask_rules=["run_command(git push*)"])


def test_a_redirect_into_nowhere_is_the_same_command():
    for end in ("2>&1", ">/dev/null", "2>/dev/null", "> /dev/null 2>&1", *(("> nul", ">$null", "*>$null") if os.name == "nt" else ())):
        assert allowed(f"pytest -q {end}", "pytest *"), end
    for end in (">/dev/nullx", "2>errors.txt", ">&errors.txt", "2>&1 >out", "</dev/null"):
        assert not allowed(f"pytest -q {end}", "pytest *"), end


def test_a_card_that_waits_is_answered_by_the_rule_the_one_before_it_brought(monkeypatch):
    """Three commands of one step ask one after another: allowed "until the end of the chat" at the first, the others are not asked about."""
    from agent_sim.core import confirmation
    asked = []

    def ask(kind, message, default=None, check=None, **_more):
        asked.append(bool(check and check()))
        return "y"
    monkeypatch.setattr(confirmation, "CONFIRMATION_INTERACTIVE", True)
    context = PermissionContext()
    with isolated_permissions(context):
        @confirmation.require_confirmation("{cmd_command}", tool="run_command")
        def run_command(cmd_command):
            return "ran " + cmd_command
        seen = []

        def confirm(message, **about):
            seen.append(about["is_allowed"]())
            context.allow_rules.extend(rules("python scripts/recount.py *"))
            seen.append(about["is_allowed"]())
            return confirmation.Decision(True) if hasattr(confirmation, "Decision") else True
        monkeypatch.setattr(confirmation, "confirm_action", confirm)
        assert run_command("python scripts/recount.py --b") == "ran python scripts/recount.py --b"
    assert seen == [False, True]
