"""Commands the agent leaves running in the background: a host hears when one ends, the agent
can block on one like a normal call, and a background task outlives the foreground limits."""
from __future__ import annotations

import asyncio
import subprocess
import sys
import threading

import pytest

from agent_sim.core import tool_results
from agent_sim.core.background_tasks import BackgroundTaskManager, background_tasks, task_wait


@pytest.fixture(autouse=True)
def session_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(tool_results, "_session_dir", tmp_path / "session")


def start(manager, seconds, text="built"):
    code = f"import time; time.sleep({seconds}); print({text!r})"
    return manager.start([sys.executable, "-c", code], {"stdin": subprocess.DEVNULL}, 30, label=f"build ({seconds}s)")


def test_a_host_hears_when_a_task_ends_with_its_result():
    manager, heard, ended = BackgroundTaskManager(), [], threading.Event()
    manager.notifies = True
    manager.listeners.append(lambda task: (heard.append(manager.notice(task)), ended.set()))
    reply = start(manager, 0.2)
    assert "told automatically when it ends" in reply and "task_wait" in reply
    assert ended.wait(10)
    notice = heard[0]
    assert "has finished: completed, exit code 0" in notice and "build (0.2s)" in notice and "built" in notice


def test_task_wait_blocks_until_the_end_and_marks_the_result_delivered():
    async def run():
        reply = start(background_tasks, 0.5, "tests passed")
        identifier = reply.split('"task_id": "')[1].split('"')[0]
        task = background_tasks.tasks[identifier]
        result = await task_wait.ainvoke({"task_id": identifier})
        assert '"status": "completed"' in result and "tests passed" in result
        assert task.delivered and task.waiting == 0
        # A limit returns early; the task itself keeps running.
        slow = start(background_tasks, 3).split('"task_id": "')[1].split('"')[0]
        early = await task_wait.ainvoke({"task_id": slow, "timeout_seconds": 0.3})
        assert early.startswith("Still running after 0.3s") and not background_tasks.tasks[slow].done.is_set()
        background_tasks.stop(slow)
    asyncio.run(run())


def test_a_background_command_has_no_foreground_time_limit(monkeypatch):
    from agent_sim.tools import console_tools
    from agent_sim.ui import prompt_bridge
    monkeypatch.setattr(prompt_bridge, "request", lambda *a, **k: (True, "y"))
    captured = {}
    monkeypatch.setattr(background_tasks, "start", lambda command, kwargs, timeout, label="", description="": captured.update(
        timeout=timeout, label=label, description=description) or '{"task_id": "x"}')
    console_tools.run_command.invoke({"cmd_command": "echo hi", "background": True})
    assert captured["timeout"] == console_tools.BACKGROUND_MAX_SECONDS and captured["label"] == "echo hi"
    assert captured["description"] == ""


def test_a_background_command_keeps_what_the_agent_said_it_is_for():
    """The agent's few words for the user ("Dev server for the site") stay with the task beside its
    command, on one line and short, for the app's list of background commands."""
    manager = BackgroundTaskManager()
    code = "print('ready')"
    manager.start([sys.executable, "-c", code], {"stdin": subprocess.DEVNULL}, 30, label="python -c ...",
                  description="  Dev server\n for the site " + "x" * 200)
    task = next(iter(manager.tasks.values()))
    assert task.label == "python -c ..." and task.description.startswith("Dev server for the site x")
    assert len(task.description) == 120
    assert task.done.wait(10)
    # The tool takes it as an argument: the schema offers it, beside the command.
    from agent_sim.tools import console_tools
    fields = console_tools.RUN_COMMAND_ARGS.model_fields
    assert "description" in fields and "user's language" in fields["description"].description


def test_the_approval_says_the_time_limit_the_command_really_gets(monkeypatch):
    """Without a timeout from the agent, the card read "(timeout None s)": now it says the default
    for a foreground command and a day for one in the background."""
    from agent_sim.tools import console_tools
    from agent_sim.ui import prompt_bridge
    asked = []
    monkeypatch.setattr(prompt_bridge, "request", lambda *a, **k: (asked.append(" ".join(map(str, a)) + str(k)), (False, "n"))[1])
    console_tools.run_command.invoke({"cmd_command": "echo hi", "background": True})
    console_tools.run_command.invoke({"cmd_command": "echo there"})
    console_tools.run_command.invoke({"cmd_command": "echo given", "timeout": 42})
    assert len(asked) == 3 and not any("None" in text for text in asked)
    assert str(console_tools.BACKGROUND_MAX_SECONDS) in asked[0]
    assert f"{console_tools._num('command_default_timeout_ms') / 1000:g}" in asked[1] and "42" in asked[2]
