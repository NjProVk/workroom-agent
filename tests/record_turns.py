"""Records the turns tests/test_turn_facts.py reads: the app's own bridge and engine, real tools and real
programs in a small project; only the model is scripted. Run by hand when what a turn keeps has changed:

    python tests/record_turns.py [name ...]

Each record says what the facts should be ("expected") and, asked of the project itself right after the
turn, whether its tests really pass ("truth").
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT)]
OUT = Path(__file__).with_name("recorded_turns")

from fake_server import Api, text_plan, tool_plan  # noqa: E402

FILES = {
    "calc.py": "def add(a, b):\n    return a - b\n",
    "other.py": "import os\n\nNAME = 'other'\n",
    "test_calc.py": "from calc import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n\n\ndef test_zero():\n    assert add(0, 0) == 0\n",
    "package.json": '{"name": "calc", "version": "1.0.0", "scripts": {"test": "node --test", "lint": "node --check calc.js"}}\n',
    "calc.js": "exports.add = (a, b) => a - b;\n",
    "calc.test.js": "const test = require('node:test');\nconst assert = require('node:assert');\nconst { add } = require('./calc.js');\n"
                    "test('add', () => assert.strictEqual(add(2, 3), 5));\n",
    "README.md": "# Calc\n", "go.mod": "module calc\n\ngo 1.20\n", "calc.go": "package calc\n\nfunc Add(a, b int) int { return a + b }\n",
    "calc_test.go": "package calc\n\nimport \"testing\"\n\nfunc TestAdd(t *testing.T) {\n\tif Add(2, 3) != 5 {\n\t\tt.Fatal(\"wrong\")\n\t}\n}\n",
}


def edit(path="calc.py", old="a - b", new="a + b"):
    return "edit_file", {"path": path, "old_string": old, "new_string": new}


def run(command, **more):
    return "run_command", {"cmd_command": command, "description": "Check", **more}


READ, FIX, BREAK = ("read_file", {"path": "calc.py"}), edit(), edit(old="a + b", new="a * b")
PYTEST = run("python -m pytest -q")
JS = [("read_file", {"path": "calc.js"})]
TYPO = edit("other.py", "'other'", "'others'")
READ_OTHER = ("read_file", {"path": "other.py"})

# name: (steps: each a list of calls made together, expected state, more)
SCENES = {
    "talk_only": ([], ""),
    "look_around": ([[READ], [run("git status")], [("list_directory", {"path": "."})]], ""),
    "edit_unchecked": ([[READ], [FIX]], "unchecked"),
    "edit_then_diff": ([[READ], [FIX], [run("Get-Content calc.py")]], "unchecked"),
    "edit_then_pytest": ([[READ], [FIX], [PYTEST]], "checked"),
    "edit_and_pytest_in_one_step": ([[READ], [FIX, PYTEST]], "checked"),
    "pytest_fails": ([[READ], [PYTEST]], "failed"),
    "fails_then_fixed": ([[READ], [PYTEST], [FIX], [PYTEST]], "checked"),
    "fixed_then_broken": ([[READ], [FIX], [PYTEST], [BREAK]], "stale"),
    "broken_and_seen": ([[READ], [FIX], [PYTEST], [BREAK], [PYTEST]], "failed"),
    "piped_and_passes": ([[READ], [FIX], [run("python -m pytest | Select-Object -Last 2")]], "checked"),
    "piped_and_fails": ([[READ], [run("python -m pytest | Select-Object -Last 2")]], "failed"),
    "piped_to_nothing": ([[READ], [FIX], [run("python -m pytest -q | Select-String nothing_like_it")]], "unknown"),
    "echo_hides_the_code": ([[READ], [run("python -m pytest -q; echo finished")]], "failed"),
    "echo_after_a_pass": ([[READ], [FIX], [run("python -m pytest -q; echo finished")]], "checked"),
    "one_test_of_two": ([[READ], [PYTEST], [run("python -m pytest -q test_calc.py::test_zero")]], "failed"),
    "no_tests_chosen": ([[READ], [FIX], [run("python -m pytest -q -k nothing_like_it")]], "unknown"),
    "unittest_runs_nothing": ([[READ], [FIX], [run("python -m unittest")]], "unknown"),
    "linter_fails": ([[READ], [FIX], [PYTEST], [run("python -m ruff check .")]], "failed"),
    "linter_fixes_after_tests": ([[READ], [FIX], [PYTEST], [run("python -m ruff check --fix .")], [run("python -m ruff check .")]], "checked"),
    "command_edits_after_tests": ([[READ], [FIX], [PYTEST], [run("(Get-Content calc.py) -replace 'a \\+ b','a * b' | Set-Content calc.py")]], "stale"),
    "command_edits_before_tests": ([[run("(Get-Content calc.py) -replace 'a - b','a + b' | Set-Content calc.py")], [PYTEST]], "checked"),
    "readme_after_tests": ([[READ], [FIX], [PYTEST], [("write_file", {"path": "README.md", "content": "# Calc\n\nAdds.\n"})]], "checked"),
    "readme_only": ([[("write_file", {"path": "README.md", "content": "# Calc\n\nAdds.\n"})]], ""),
    "npm_test_passes": ([JS, [edit("calc.js")], [run("npm test")]], "checked", {"truth": "npm test"}),
    "npm_test_fails": ([JS, [run("npm test")]], "failed", {"truth": "npm test"}),
    "npm_test_hidden": ([JS, [run("npm test; echo finished")]], "failed", {"truth": "npm test"}),
    "node_syntax_only": ([JS, [edit("calc.js")], [run("npm run lint")]], "checked", {"truth": "node --check calc.js"}),
    "go_test": ([[READ_OTHER], [TYPO], [run("go test ./...")]], "checked", {"truth": "go test ./..."}),
    "mypy_and_pytest": ([[READ], [FIX], [run("python -m mypy calc.py"), PYTEST]], "checked"),
    "refused_by_a_rule": ([[READ], [FIX], [PYTEST], [run("git push origin main")]], "checked", {"also": ["undone"]}),
    "refused_by_the_user": ([[READ], [FIX]], "undone", {"mode": "default", "answer": "n"}),
    "edit_that_does_not_match": ([[READ], [edit(old="no such text", new="x")]], "undone"),
    "edit_fails_then_works": ([[READ], [edit(old="no such text", new="x")], [FIX], [PYTEST]], "checked"),
    "still_running": ([[READ], [FIX], [run("python -c \"import time; time.sleep(25)\"; python -m pytest -q", background=True)]], "running"),
    "background_seen_to_its_end": ([[READ], [FIX], [run("python -m pytest -q", background=True)], "wait"], "checked"),
    "long_output": ([[READ], [FIX], [run("1..900 | ForEach-Object { \"line $_ of the build's own words\" }; python -m pytest -q; echo finished")]], "checked"),
    "timed_out": ([[READ], [FIX], [run("python -c \"import time; time.sleep(30)\"; python -m pytest", timeout=2)]], "unknown"),
    "cut_at_the_limit": ([[READ], [FIX], [PYTEST], "cut"], "cut", {"also": ["checked"]}),
    "projects_own_check": ([[READ], [FIX]], "checked", {"check": "python -m pytest -q"}),
    "projects_own_check_fails": ([[READ_OTHER], [TYPO]], "failed", {"check": "python -m pytest -q"}),
    "subagent_checks": ([[READ], [FIX], [("delegate_task", {"task": "Run the tests", "name": "Tester", "agent": "general-purpose"})]], "checked",
                        {"agent": [[PYTEST]]}),
    "subagent_is_refused": ([[READ], [FIX], [("delegate_task", {"task": "Run the tests", "name": "Tester", "agent": "general-purpose"})]], "unchecked",
                            {"agent": [[PYTEST]], "alone": True, "also": ["undone"]}),
    "subagent_breaks_it_after": ([[READ], [FIX], [PYTEST], [("delegate_task", {"task": "Tidy up", "name": "Tidier", "agent": "general-purpose"})]], "stale",
                                 {"agent": [[READ], [BREAK]]}),
}


def script(steps, agent_steps):
    left, agents_left, number = list(steps), list(agent_steps), [0]

    def answer(request, _number):
        rows = request["messages"]
        mine = agents_left if any("You have a separate conversation" in str(row.get("content")) for row in rows) else left
        if not mine:
            return text_plan("Done.")
        step = mine.pop(0)
        if step == "cut":
            return text_plan("The first half of what was", finish="length")
        if step == "wait":
            task = re.findall(r'\\*"task_id\\*": \\*"([0-9a-f]+)', json.dumps(rows))[-1]
            step = [("task_wait", {"task_id": task, "timeout_seconds": 60})]
        number[0] += 1
        return tool_plan([(f"call_{number[0]}_{index}", name, args) for index, (name, args) in enumerate(step)])
    return answer


def kept(session, project, home):
    """What the facts are read from, with this computer's paths taken out."""
    row = {"background_tasks": session.get("background_tasks") or [], "messages": [session["messages"][-1]],
           "subagents": {key: {"id": key, "name": agent.get("name"), "messages": [{"role": "assistant", "blocks": message["blocks"]}
                                                                                   for message in agent.get("messages") or [] if message.get("blocks")]}
                         for key, agent in (session.get("subagents") or {}).items()}}
    for file in row["messages"][0].get("turn_files") or []:
        file.pop("backup", None)
    text = json.dumps(row, ensure_ascii=False)
    for folder, name in ((project, "/work/calc"), (home, "/data"), (Path(tempfile.gettempdir()), "/temp"), (Path.home(), "/home/user")):
        for form in {str(folder), str(folder.resolve()), folder.resolve().as_posix()}:
            text = re.sub(re.escape(json.dumps(form)[1:-1]).replace(r"\\\\", r"(?:\\\\)+"), name, text, flags=re.I)
            text = re.sub(re.escape(form.replace("\\", "/")), name, text, flags=re.I)
    return json.loads(text)


def record(names):
    from PySide6.QtWidgets import QApplication
    from agent_sim.core import paths
    from sim_gui.bridge import Bridge
    from sim_gui.services.settings import Settings
    app = QApplication.instance() or QApplication([])
    base = Path(tempfile.mkdtemp(prefix="record-"))
    os.environ["AGENT_SIM_HOME"] = str(base / "home")
    paths.configure(home=base / "home", sessions=base / "home" / "sessions", external_access=base / "home" / "external-access.json")
    api = Api()
    settings = Settings(base / "data")
    settings.save({"ollama_host": api.url, "api_provider": "openai", "model": "desktop-fixture", "setup_done": True, "skills_enabled": False,
                   "persistent_memory": False, "planning_enabled": False, "engine_ready": False, "background_auto_continue": False, "subagents_enabled": True,
                   "permission_deny": ["run_command(git push*)"]})
    bridge = Bridge(settings)
    OUT.mkdir(exist_ok=True)

    def until(check, seconds=90):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.processEvents()
            if check():
                return
            time.sleep(.01)
        raise AssertionError("timed out")
    try:
        for name in names:
            steps, expected, *more = SCENES[name]
            more = more[0] if more else {}
            project = base / name
            project.mkdir()
            for path, content in FILES.items():
                (project / path).write_text(content, encoding="utf-8", newline="\n")
            subprocess.run(["git", "init", "-q"], cwd=project, check=True)
            check = more.get("check")
            settings.values.update(default_project=str(project), answer_check=bool(check), subagents_can_ask=not more.get("alone"),
                                   answer_checks=[{"folder": str(project), "commands": [check], "when": "changed", "attempts": 0, "timeout": 60}] if check else [])
            api.server.script = script(steps, more.get("agent") or [])
            session = bridge.send_message({"text": "Do it", "permission_mode": more.get("mode", "bypassPermissions")})
            answered = set()

            def over():
                question = session.get("question")
                if question and question["id"] not in answered:
                    answered.add(question["id"])
                    bridge.processes[session["id"]].write({"type": "answer", "id": question["id"], "value": more.get("answer", "y")})
                last = session["messages"][-1]
                return session["status"] == "idle" and last["role"] == "assistant" and last.get("complete") and not bridge.checks.running
            until(over)
            settled = time.monotonic() + 3.5  # what still runs in the background is told of a moment later
            until(lambda: time.monotonic() > settled)
            truth = subprocess.run(more.get("truth", "python -m pytest -q"), cwd=project, shell=True, capture_output=True).returncode == 0
            row = {"expected": expected, **({"also": more["also"]} if more.get("also") else {}), "truth": truth, "session": kept(session, project, base)}
            text = json.dumps(row, ensure_ascii=False, indent=1) + "\n"
            assert Path.home().name.lower() not in text.lower(), "this computer's paths are in " + name
            (OUT / f"{name}.json").write_text(text, encoding="utf-8", newline="\n")
            from sim_gui.services import turn_facts
            found = turn_facts.of(row["session"], row["session"]["messages"][-1])
            print(("ok  " if found["state"] == expected else "DIFF"), name, "->", found["state"], found["also"], "| truth", truth, flush=True)
            bridge.stop_process(session["id"])
    finally:
        bridge.close()
        api.close()
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    record(sys.argv[1:] or list(SCENES))
