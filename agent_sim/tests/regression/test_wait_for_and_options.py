"""A background command can be waited on until it prints its "ready" line, and the agent's
question (ask_user) can offer answers the user picks with one click."""
from __future__ import annotations

import json
import subprocess
import sys

import pytest

from agent_sim.core import tool_results
from agent_sim.core.background_tasks import BackgroundTaskManager, background_tasks


@pytest.fixture(autouse=True)
def session_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(tool_results, "_session_dir", tmp_path / "session")


def server(manager, lines, delay=0.3, stay=5):
    """A stand-in server: prints its lines with a pause before each, then keeps running."""
    code = ("import sys, time\n"
            f"for line in {lines!r}:\n"
            f"    time.sleep({delay}); print(line, flush=True)\n"
            f"time.sleep({stay})\n")
    reply = manager.start([sys.executable, "-c", code], {"stdin": subprocess.DEVNULL}, 30, label="server")
    return json.loads(reply)["task_id"]


def test_wait_for_returns_once_the_ready_line_appears_and_the_command_keeps_running():
    manager = BackgroundTaskManager()
    identifier = server(manager, ["compiling", "Server Listening on http://127.0.0.1:8000"])
    result = manager.wait_for(identifier, "listening on", 10)
    task = manager.tasks[identifier]
    assert result["ready"] is True and "127.0.0.1:8000" in result["matched_line"] and result["waited_seconds"] < 10
    assert [task.serves for task in manager.tasks.values()] == [True]  # the app does not keep the computer on for it
    assert not task.done.is_set() and task.waiting == 0
    manager.stop(identifier)


def test_wait_for_stops_early_when_the_command_ends_or_time_runs_out():
    manager = BackgroundTaskManager()
    crashed = manager.start([sys.executable, "-c", "print('Error: port in use'); raise SystemExit(3)"],
                            {"stdin": subprocess.DEVNULL}, 30)
    result = manager.wait_for(json.loads(crashed)["task_id"], "listening", 10)
    assert result["ready"] is False and "exit code 3" in result["reason"]
    assert manager.tasks[json.loads(crashed)["task_id"]].delivered  # its end is already told
    slow = server(manager, ["starting"], delay=0.1, stay=5)
    result = manager.wait_for(slow, "ready", 0.5)
    assert result["ready"] is False and "still running" in result["reason"]
    # The text shows up in an error and the command fails at once: not ready.
    echoed = manager.start([sys.executable, "-c", "print('cannot run: ready in 3 s'); raise SystemExit(1)"],
                           {"stdin": subprocess.DEVNULL}, 30)
    result = manager.wait_for(json.loads(echoed)["task_id"], "ready in", 10)
    assert result["ready"] is False and "exit code 1" in result["reason"]
    # Text that is not a valid regular expression is looked for as it is.
    braces = server(manager, ["ready (1/1"], delay=0.1)
    assert manager.wait_for(braces, "(1/1", 5)["ready"] is True
    for task in (slow, braces):
        manager.stop(task)


def test_run_command_with_wait_for_starts_in_the_background_and_waits(monkeypatch, tmp_path):
    from agent_sim.tools import console_tools
    from agent_sim.ui import prompt_bridge
    monkeypatch.setattr(prompt_bridge, "request", lambda *a, **k: (True, "y"))
    script = tmp_path / "serve.py"
    script.write_text("import time\ntime.sleep(0.3)\nprint('ready in ' + str(300) + ' ms', flush=True)\ntime.sleep(5)\n",
                      encoding="utf-8")
    command = f'& "{sys.executable}" "{script}"' if console_tools.IS_WINDOWS else f'"{sys.executable}" "{script}"'
    reply = console_tools.run_command.invoke({"cmd_command": command, "wait_for": "ready in", "wait_timeout": 20})
    data = json.loads(reply)
    try:
        assert data["ready"] is True and "ready in 300 ms" in data["matched_line"] and "ready in" in data["output_tail"]
        assert data["status"] == "running" and data["wait_for"] == "ready in"
    finally:
        background_tasks.stop(data["task_id"])
    assert "wait_for" in console_tools.RUN_COMMAND_ARGS.model_fields
    assert "Error" in console_tools.run_command.invoke({"cmd_command": "echo hi", "wait_for": "x", "wait_timeout": -1})


def test_the_agents_question_offers_its_answers_to_the_host(monkeypatch):
    from agent_sim.core import confirmation
    from agent_sim.ui import prompt_bridge
    asked = []
    monkeypatch.setattr(prompt_bridge, "request", lambda kind, message, default=None: asked.append((kind, message, default))
                        or (True, "SQLite"))
    assert confirmation.ask_text("Which database?", ["PostgreSQL", " SQLite ", "SQLite", "", "x" * 300]) == "SQLite"
    kind, message, options = asked[-1]
    assert kind == "text" and message == "Which database?"
    assert options == ["PostgreSQL", "SQLite", "x" * 120]  # cleaned, without repeats or blanks
    confirmation.ask_text("Open question?")
    assert asked[-1][2] is None
