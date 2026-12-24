"""What a turn really did, from its own record: which commands are checks and whose their exit code is, what
each program's last line says, and what follows for the turn. "Checked" is never said without proof."""
from __future__ import annotations

import json
from pathlib import Path
import time

import pytest

from sim_gui.services import turn_facts
from sim_gui.services.check_commands import changes_files, checks_in, heard, outcome, unwrapped
from sim_gui.services.outputs import Outputs
from sim_gui.services.store import apply_event

PYTEST_OK, PYTEST_BAD = "===== 124 passed, 2 skipped in 3.41s =====", "=== 2 failed, 122 passed in 3.41s ==="


def out(text="", code=0):
    return f"$ x\n[cwd: .]\n\n{text}\n\n[exit code: {code} | duration: 1.00s]"


# -- Commands --------------------------------------------------------------------------------------

@pytest.mark.parametrize("command,kinds", [
    ("pytest -q", ["tests"]), (r".venv\Scripts\python.exe -m pytest tests\a", ["tests"]), ("python3 -m unittest discover", ["tests"]),
    ("cd web && npm test", ["tests"]), ("npm run test:unit", ["tests"]), ("pnpm lint", ["lint"]), ("yarn run typecheck", ["types"]),
    ("npx vitest run", ["tests"]), ("npx --yes jest --ci", ["tests"]), ("uv run --with ruff ruff check .", ["lint"]),
    ("poetry run mypy src", ["types"]), ("cargo test --all", ["tests"]), ("cargo +nightly clippy", ["lint"]), ("go test ./...", ["tests"]),
    ("dotnet test App.sln", ["tests"]), ("./gradlew :app:test", ["tests"]), ("mvn -q verify", ["tests"]), ("ctest --output-on-failure", ["tests"]),
    ("npx tsc --noEmit", ["types"]), ("make -j 4 check", ["tests"]), ("make", ["build"]), ("npm run build && npm test", ["build", "tests"]),
    ("ruff check . ; mypy .", ["lint", "types"]), ('bash -lc "cd a && pytest"', ["tests"]), ('powershell -Command "npm test"', ["tests"]),
    ('& "C:\\Program Files\\Python\\python.exe" -m pytest', ["tests"]), ("$env:CI='1'; npx eslint src", ["lint"]), ("CI=1 pytest", ["tests"]),
    ("timeout 60 pytest", ["tests"]), ("if [ -d tests ]; then pytest; fi", ["tests"]), ("prettier --check src", ["lint"]),
    ("black --check .", ["lint"]), ("python manage.py test shop", ["tests"]), ("node --test", ["tests"]), ("python -m py_compile a.py", ["lint"]),
    # Not a check: another program, only its words, or a run that runs nothing.
    ("echo pytest", []), ("pip install pytest", []), ("grep -rn 'npm test' .", []), ("pytest --version", []), ("pytest --collect-only", []),
    ("npm ci", []), ("npm run dev", []), ("npm run test:watch", []), ("cat pytest.ini", []), ("make -n test", []), ("prettier --write src", []),
    ("npm run lint:fix", []), ("cat <<EOF > run.sh\npytest\nEOF", []), ("python -c \"import pytest; print('pytest')\"", []),
    ("# pytest\nls", []), ("git commit -m 'pytest && npm test'", []), ("", []),
])
def test_which_commands_are_checks(command, kinds):
    assert [check["kind"] for check in checks_in(command)] == kinds


def test_the_users_own_patterns_are_checks_too():
    assert checks_in("./smoke.sh --fast") == []
    found = checks_in("cd app && ./smoke.sh --fast", ["./smoke.sh*"])
    assert [row["text"] for row in found] == ["./smoke.sh --fast"]
    assert outcome(found[0], heard(out(code=0)))["result"] == "passed" and outcome(found[0], heard(out(code=3)))["result"] == "failed"


@pytest.mark.parametrize("command,text,code,result", [
    # The code is the check's own.
    ("pytest", "", 0, "passed"), ("pytest", "", 1, "failed"), ("cd a && pytest", "", 1, "failed"), ("ls; pytest", "", 1, "failed"),
    ("pytest && echo ok", "ok", 0, "passed"), ("pytest || exit 1", "", 0, "passed"), ("npx tsc --noEmit", "", 0, "passed"),
    ("set -o pipefail; pytest | tee log.txt", "", 0, "passed"),
    # It is another's: the program's own last line decides.
    ("pytest | tail -3", PYTEST_OK, 0, "passed"), ("pytest | tail -3", PYTEST_BAD, 0, "failed"), ("pytest; echo done", PYTEST_BAD, 0, "failed"),
    ("pytest || true", PYTEST_BAD, 0, "failed"), ("npm test; echo ok", "Test Suites: 3 passed, 3 total\nTests:       12 passed, 12 total\nok", 0, "passed"),
    ("npm test | Select-Object -Last 4", "Tests:       1 failed, 11 passed, 12 total", 0, "failed"),
    # Neither says it: unknown, not passed.
    ("pytest | grep -c passed", "1", 0, "unknown"), ("pytest || true", "", 0, "unknown"), ("npx tsc --noEmit; echo done", "done", 0, "unknown"),
    ("npm test; echo ok", "ok", 0, "unknown"), ("pytest & sleep 1", "", 0, "unknown"), ("test -f a || pytest", "", 0, "unknown"),
    ("npm ci && npm test", "npm ERR! network", 1, "unknown"), ("pytest && deploy.sh", "", 1, "unknown"),
    ("if x; then pytest; fi", "", 0, "unknown"), ("pytest", "", "unknown", "unknown"),
    # A line of its own for each package or file: a cut output may hide the one that failed.
    ("go test ./... | head -2", "ok  \tapp/a\t0.1s\nok  \tapp/b\t0.1s", 0, "unknown"), ("go test ./... | tail", "FAIL\tapp/c\t0.1s", 0, "failed"),
    ("npx jest | grep Tests:", "Tests:       5 passed, 5 total", 0, "unknown"),
    ("npx jest; echo", "Test Suites: 1 failed, 2 passed, 3 total\nTests:       5 passed, 5 total", 0, "failed"),
    ("npx playwright test | tail -1", "  5 passed (3.2s)", 0, "unknown"),
    # The code is good and the words are not: the words win.
    ("npm test", PYTEST_BAD, 0, "failed"), ("make check", "Found 3 errors in 1 file (checked 9 source files)", 0, "failed"),
    # Nothing was run.
    ("pytest -k nothing", "=== 12 deselected in 0.10s ===", 5, "unknown"), ("pytest", "no tests ran in 0.01s", 5, "unknown"),
    ("python -m unittest", "Ran 0 tests in 0.000s\n\nOK", 0, "unknown"),
    ("pytest", "[TIMEOUT after 60s: the whole process tree was killed; output above is partial.]", 1, "unknown"),
])
def test_how_a_check_ended(command, text, code, result):
    assert outcome(checks_in(command)[-1], heard(out(text, code)))["result"] == result


@pytest.mark.parametrize("family,good,bad", [
    ("pytest", "12 passed in 0.31s", "1 failed, 2 passed, 1 error in 0.31s"), ("pytest", "= 1 passed, 3 warnings in 61.20s (0:01:01) =", "= 1 error in 0.1s ="),
    ("unittest", "Ran 3 tests in 0.001s\n\nOK (skipped=1)", "Ran 3 tests in 0.001s\n\nFAILED (failures=1, errors=1)"),
    ("jest", " Test Files  2 passed (2)\n      Tests  9 passed (9)", " Test Files  1 failed | 1 passed (2)\n      Tests  8 passed (8)"),
    ("mocha", "  12 passing (30ms)", "  11 passing (30ms)\n  1 failing"),
    ("cargo", "test result: ok. 4 passed; 0 failed; 0 ignored", "test result: ok. 4 passed; 0 failed;\ntest result: FAILED. 1 passed; 1 failed;"),
    ("go", "ok  \tapp/a\t0.1s", "ok  \tapp/a\t0.1s\n--- FAIL: TestX (0.00s)\nFAIL\tapp/b\t0.1s"),
    ("dotnet", "Passed!  - Failed:     0, Passed:    12, Skipped:     0", "Failed!  - Failed:     2, Passed:    10, Skipped:     0"),
    ("maven", "[INFO] BUILD SUCCESS", "[INFO] BUILD FAILURE"), ("gradle", "BUILD SUCCESSFUL in 2s", "BUILD FAILED in 2s"),
    ("ctest", "100% tests passed, 0 tests failed out of 12", "91% tests passed, 1 tests failed out of 12"),
    ("ruff", "All checks passed!", "Found 3 errors."), ("ruff", "All checks passed!", "Found 5 errors (3 fixed, 2 remaining)."),
    ("mypy", "Success: no issues found in 9 source files", "Found 2 errors in 1 file (checked 9 source files)"),
    ("pyright", "0 errors, 0 warnings, 0 informations", "2 errors, 0 warnings"),
    ("rspec", "12 examples, 0 failures", "12 examples, 1 failure"), ("phpunit", "OK (12 tests, 30 assertions)", "FAILURES!\nTests: 12, Failures: 1."),
    ("node", "# pass 5\n# fail 0", "# pass 4\n# fail 1"),
])
def test_what_the_programs_say(family, good, bad):
    assert heard(good)["said"][family][0] is True and heard(bad)["said"][family][0] is False
    # Coloured, as a terminal has it, and with Windows line ends.
    assert heard("\x1b[32m" + good.replace("\n", "\x1b[0m\r\n\x1b[1m") + "\x1b[0m")["said"][family][0] is True


def test_a_huge_output_is_heard_at_once():
    for noise in ("1" * 3_000_000, "line 1 passed the gate in 3\n" * 200_000, "Tests: " * 300_000):
        started = time.monotonic()
        told = heard(out(noise + "\n" + PYTEST_OK))
        assert told["said"]["pytest"][1] == 124 and told["exit_code"] == 0 and time.monotonic() - started < 3
    # What came before the part that was heard may have been a failure.
    assert told["short"] is True and outcome(checks_in("go test ./...; echo")[0], heard("x\n" * 200_000 + "ok  \tapp/a\t0.1s"))["result"] == "unknown"


def test_the_end_of_a_long_output_is_kept_with_its_call(tmp_path):
    long = out("line of output\n" * 2000 + PYTEST_OK)
    session = {"messages": [], "stats": {}}
    apply_event(session, {"type": "tool_call", "payload": {"name": "run_command", "args": {"cmd_command": "pytest | cat"}, "call_id": "c"}})
    apply_event(session, {"type": "tool_result", "payload": Outputs(tmp_path).capture({"name": "run_command", "call_id": "c", "content": long})})
    block = session["messages"][0]["blocks"][0]
    assert "passed" not in block["result"] and block["heard"]["exit_code"] == 0
    assert turn_facts.facts(session["messages"][0])["check"]["passed"] == 124
    # A chat from before: only the beginning is there, so nothing is claimed.
    del block["heard"]
    assert turn_facts.facts(session["messages"][0])["state"] == "unknown"


@pytest.mark.parametrize("command,changes", [
    ("sed -i s/a/b/ x.py", True), ("echo hi > a.txt", True), ("git checkout -- .", True), ("black .", True), ("npm run format", True),
    ("eslint --fix src", True), ("Set-Content a.txt hi", True), ("mv a b", True), ("cat a | tee b.txt", True),
    ("pytest 2>&1", False), ("pytest > /dev/null", False), ("pytest *> $null", False), ("git status", False), ("grep x a.py", False),
    ("black --check .", False), ("sed -n 1,5p a.py", False), ("git diff > /tmp/x.diff", False),
])
def test_which_commands_may_change_files(command, changes):
    assert any(changes_files(part) for part in unwrapped(command)) is changes


# -- Turns -----------------------------------------------------------------------------------------

def edit(path="src/a.py", name="edit_file", state="done", result="ok", **more):
    return {"type": "tool", "name": name, "args": {"path": path}, "state": state, "result": result, **more}


def run(command="pytest", text=PYTEST_OK, code=0, state="done", args=None, **more):
    return {"type": "tool", "name": "run_command", "args": {"cmd_command": command, **(args or {})}, "state": state, "result": out(text, code), **more}


def turn(*blocks, **more):
    return {"role": "assistant", "complete": True, "blocks": list(blocks), "commands_followed": True, **more}


def said(text):
    return {"type": "content", "text": text}


def tell(*blocks, agents=(), tasks=(), patterns=(), **more):
    found = turn_facts.facts(turn(*blocks, **more), agents=agents, tasks=tasks, patterns=patterns)
    json.dumps(found)  # it goes to the page and to webhooks as it is
    return found


BAD = {"text": PYTEST_BAD, "code": 1}


@pytest.mark.parametrize("blocks,state", [
    ([said("Hello")], ""), ([run("git status", "")], ""), ([run("grep x a.py", "", 1)], ""),
    ([edit()], "unchecked"), ([edit(), run("git diff", "")], "unchecked"),
    ([edit(), run()], "checked"), ([run()], "checked"), ([run(), edit()], "stale"), ([edit(), run(), edit("src/b.py")], "stale"),
    ([edit(), run(**BAD)], "failed"), ([edit(), run(**BAD), edit(), run()], "checked"), ([edit(), run(**BAD), edit()], "stale"),
    ([edit(), run("pytest | cat", "")], "unknown"), ([edit(), run("pytest | cat", ""), run("ruff check .", "All checks passed!")], "checked"),
    # Another check that passed does not take back the one that failed; the same one run again does.
    ([edit(), run(**BAD), run("pytest tests/test_a.py")], "failed"), ([edit(), run(**BAD), run()], "checked"),
    ([edit(), run(), run("ruff check .", "Found 2 errors.", 1)], "failed"),
    ([edit("README.md")], ""), ([edit(), run(), edit("CHANGELOG.md")], "checked"), ([edit("docs/a.rst"), run()], "checked"),
    ([edit(state="error", result="Error: old_string was not found")], "undone"),
    ([edit(state="error", result="Error: old_string was not found"), edit(), run()], "checked"),
    ([edit(state="error", result="Tool call denied by the user")], "undone"),
    ([run("rm -rf build", "", state="error"), edit(), run()], "checked"),
    ([edit(name="mcp__files__write_file")], "unchecked"), ([edit(name="mcp__files__read_file")], ""),
    ([edit(args={"path": "a.py", "dry_run": True})], ""),
])
def test_what_there_is_to_say_first(blocks, state):
    assert tell(*blocks)["state"] == state


def test_the_facts_name_the_check_its_numbers_and_its_place():
    found = tell(edit(), run("cd app && pytest -q tests", BAD["text"], 1))
    assert found["check"] == {**found["check"], "text": "pytest -q tests", "code": 1, "failures": 2, "passed": 122, "block": 1, "agent": "", "result": "failed"}
    assert found["edits"][0]["path"] == "src/a.py" and found["changed"] == 1
    assert tell(edit(), run(), edit("notes.md"))["later"] is True and tell(edit(), run())["later"] is False


def test_a_refused_command_is_said_beside_what_was_checked():
    refused = {**run("git push", ""), "state": "error", "result": "Tool call denied: the user refused this action"}
    found = tell(edit(), run(), refused)
    assert (found["state"], found["also"]) == ("checked", ["undone"])
    assert [(row["text"], row["why"], row["block"]) for row in found["undone"]] == [("git push", "refused", 2)]
    # Refused at first, then allowed.
    assert tell(refused, run("git push", ""))["undone"] == []
    stopped = tell(edit(), {**run("npm run deploy", ""), "state": "interrupted"})
    assert stopped["undone"][0]["why"] == "stopped" and stopped["state"] == "unchecked"


def test_an_answer_cut_off_says_it_first():
    found = tell(edit(), run(**BAD), ended_as="length")
    assert (found["state"], found["also"]) == ("cut", ["failed"])
    assert tell(said("Half"), ended_as="length")["state"] == "cut"


def test_files_a_command_changed_after_the_check():
    seen = {"turn_files": [{"path": "/w/src/a.py", "command": True, "by": "black ."}]}
    assert tell(run(), run("black .", "1 file reformatted"), **seen)["state"] == "stale"
    assert tell(run("black .", ""), run(), **seen)["state"] == "checked"
    # On one line with the check: before it, after it, and by the check itself.
    for command, state in (("black . && pytest", "checked"), ("pytest && black .", "stale"), ("pytest --cov", "checked")):
        files = [{"path": "/w/a.py", "command": True, "by": command}]
        assert tell(run(command), turn_files=files)["state"] == state, command
    # A change whose command is not known is never taken for checked.
    assert tell(run(), turn_files=[{"path": "/w/src/a.py", "command": True}])["state"] == "stale"
    assert tell(run(), turn_files=[{"path": "/w/src/a.py"}])["state"] == "stale"
    # The same file by the edit's own call: one edit, in its place.
    found = tell(edit("src/a.py"), run(), turn_files=[{"path": "C:\\w\\src\\a.py"}])
    assert found["state"] == "checked" and len(found["edits"]) == 1


def test_commands_the_app_could_not_follow_are_judged_by_what_they_are():
    blind = {"commands_followed": False}
    assert tell(run(), run("sed -i s/a/b/ x.py", ""), **blind)["state"] == "stale"
    assert tell(run("sed -i s/a/b/ x.py", ""), run(), **blind)["state"] == "checked"
    assert tell(run(), run("git log", ""), **blind)["state"] == "checked"
    assert tell(run(), run("sed -i s/a/b/ x.py", ""))["state"] == "checked"  # followed: it was seen to change nothing


def test_a_background_check_the_agent_waited_for():
    block, _ = background("running")
    waited = {"type": "tool", "name": "task_wait", "args": {"task_id": "t1"}, "state": "done",
              "result": '{"task_id": "t1", "status": "completed", "exit_code": 1}\n' + PYTEST_BAD}
    found = tell(edit(), block, waited)
    assert found["state"] == "failed" and found["check"]["block"] == 1 and found["check"]["code"] == 1
    # What the agent read says more than a list of the chat's commands that is not up to date yet.
    assert tell(edit(), block, waited, tasks=background("running")[1])["running"] == []


def background(status, code=None):
    block = {**run("npm test", "", args={"background": True}), "result": '{"task_id": "t1", "status": "running"}'}
    return block, [{"id": "t1", "label": "npm test", "status": status, "exit_code": code, "output": "/data/tasks/t1.txt"}]


@pytest.mark.parametrize("status,code,state", [("running", None, "running"), ("completed", 0, "checked"), ("error", 1, "failed"), ("stopped", None, "unknown"),
                                               ("timeout", None, "unknown")])
def test_a_check_left_in_the_background(status, code, state):
    block, tasks = background(status, code)
    found = tell(edit(), block, tasks=tasks)
    assert found["state"] == state and [row["text"] for row in found["running"]] == (["npm test"] if status == "running" else [])
    # Edited on while it ran: it saw the files as they were.
    assert tell(edit(), block, edit("src/b.py"), tasks=tasks)["state"] == "stale"


def test_a_check_the_user_sent_to_the_background_is_still_at_work():
    from agent_sim.tools.console_tools import _to_background  # its words are what this goes by
    import inspect
    from sim_gui.services import turn_facts
    assert turn_facts.MOVED in inspect.getsource(_to_background)
    block = {**run("npm test", ""), "result": f"$ npm test\n\n(no output yet)\n\n[{turn_facts.MOVED} after 9s; it goes on as background task 0123456789ab. Go on …]"}
    tasks = lambda status, code=None: [{"id": "0123456789ab", "label": "npm test", "status": status, "exit_code": code, "output": "x"}]  # noqa: E731
    found = tell(edit(), block, tasks=tasks("running"))
    assert found["state"] == "running" and [row["text"] for row in found["running"]] == ["npm test"]
    assert tell(edit(), block, tasks=tasks("error", 1))["state"] == "failed"


def test_a_subagents_checks_and_edits_count_by_the_clock():
    def at(block, started, ended):
        return {**block, "started": started, "ended": ended}
    mine = [at(edit(), 10, 11)]
    assert tell(*mine, agents=[("Tester", [at(run(), 20, 25)])])["state"] == "checked"
    assert tell(*mine, agents=[("Tester", [at(run(), 5, 25)])])["state"] == "stale"  # it began before the edit
    found = tell(at(run(), 20, 25), agents=[("Writer", [at(edit("src/b.py"), 21, 22)])])
    assert found["state"] == "stale" and found["edits"][0]["agent"] == "Writer"
    # Without times nothing is known of what came first.
    assert tell(edit(), agents=[("Tester", [run()])])["state"] == "stale"


def test_the_projects_own_check_counts():
    def check(ok, skipped=False, code=0):
        return {"type": "check", "ok": ok, "skipped": skipped, "steps": [{"command": "npm test", "ok": ok, "code": code, "skipped": skipped}]}
    assert tell(edit(), check(True))["state"] == "checked" and tell(edit(), check(False, code=2))["check"]["code"] == 2
    assert tell(edit(), check(False, code=2))["state"] == "failed" and tell(edit(), check(False, skipped=True))["state"] == "unknown"
    assert tell(edit(), run(**BAD), check(True))["state"] == "failed"  # what the agent ran itself did fail


def test_a_check_on_another_computer_says_nothing_of_the_files_here():
    remote = {**run(), "name": "ssh_run_command", "args": {"command": "pytest"}}
    found = tell(edit(), remote)
    assert found["state"] == "unchecked" and found["checks"][0]["elsewhere"] is True


def test_checks_the_answer_only_names():
    found = tell(edit(), run(), said("All good. Run `npm run lint` too, or:\n```bash\n$ pytest\n$ cargo test\n```\n`pytest` is done. `config.py` too."))
    assert sorted(found["named"]) == ["cargo test", "npm run lint"] and found["state"] == "checked"


def test_a_program_named_by_its_whole_path_is_told_by_its_name():
    texts = {'"C:/My apps/.venv/Scripts/python.exe" -m pytest -q': "python -m pytest -q", "& 'C:\\tools\\ruff.exe' check .": "ruff check .",
             "/usr/bin/python3 -m pytest": "python3 -m pytest", ".venv/bin/pytest -q": ".venv/bin/pytest -q", 'pytest "/a/b c.py"': 'pytest "/a/b c.py"'}
    assert {command: checks_in(command)[0]["text"] for command in texts} == texts
    assert tell(edit(), run('"C:/v/python.exe" -m ruff check . && "C:/v/python.exe" -m pytest', "", 1))["check"]["text"] == \
        "python -m ruff check . && python -m pytest"


def test_a_command_that_was_never_run_is_no_check():
    wrong = {"type": "tool", "name": "run_command", "args": {"command": "pytest -q"}, "state": "error",
             "result": "Error invoking tool 'run_command' with kwargs {'command': 'pytest -q'} with error:\n cmd_command: Field required\n Please fix the error and try again."}
    found = tell(edit(), wrong)
    assert (found["state"], found["also"], found["checks"]) == ("unchecked", ["undone"], [])
    assert [(row["text"], row["why"]) for row in found["undone"]] == [("pytest -q", "failed")]
    found = tell(edit(), wrong, run("pytest -q"))  # called again as it should be
    assert (found["state"], found["also"]) == ("checked", [])


def test_a_row_of_failed_calls_is_counted():
    bad = {"type": "tool", "name": "read_file", "args": {"path": "x"}, "state": "error", "result": "Error: path not found"}
    assert tell(bad, bad, run("ls", ""), bad, bad, bad)["errors"] == 3


def test_a_chats_answer_with_its_subagents():
    session = {"background_tasks": [], "subagents": {
        "s1": {"id": "s1", "name": "Tester", "messages": [{"role": "assistant", "blocks": [{**run(), "started": 1766318430, "ended": 1766318440}]}]},
        "s2": {"id": "s2", "name": "Old", "messages": [{"role": "assistant", "blocks": [{**run(**BAD), "started": 1766310000, "ended": 1766310005}]}]}}}
    message = turn({**edit(), "started": 1766318410, "ended": 1766318411}, at="2025-12-21T12:00:00+00:00", ended="2025-12-21T12:01:00+00:00")
    found = turn_facts.of(session, message)
    assert found["state"] == "checked" and [row["agent"] for row in found["checks"]] == ["Tester"]


# -- Turns recorded with the real engine (tests/record_turns.py) ---------------------------------------

RECORDED = sorted((Path(__file__).with_name("recorded_turns")).glob("*.json"))


def test_there_are_recorded_turns():
    assert len(RECORDED) >= 30


@pytest.mark.parametrize("path", RECORDED, ids=[path.stem for path in RECORDED])
def test_a_recorded_turn_is_told_as_it_was(path):
    record = json.loads(path.read_text(encoding="utf-8"))
    found = turn_facts.of(record["session"], record["session"]["messages"][-1], record.get("patterns") or ())
    assert found["state"] == record["expected"], json.dumps(found, ensure_ascii=False, indent=1)
    assert found["also"] == record.get("also", [])
    if "checked" in (found["state"], *found["also"]):
        # The truth was asked of the project itself when the turn was recorded.
        assert record["truth"] is True, "said to be checked, and it was not"
