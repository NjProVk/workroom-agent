"""A command that runs in the foreground, sent to the background by the user: the very same process goes on, nothing of its
output is lost, and the agent has its number to wait for it."""
from __future__ import annotations

import asyncio
import re
import sys
import threading
import time

import pytest

from agent_sim.core import tool_control, tool_results
from agent_sim.core.background_tasks import background_tasks, task_wait
from agent_sim.core.run_control import RunControl
from agent_sim.tools import console_tools


@pytest.fixture(autouse=True)
def alone(monkeypatch, tmp_path):
    from agent_sim.ui import prompt_bridge
    monkeypatch.setattr(tool_results, "_session_dir", tmp_path / "session")
    monkeypatch.setattr(prompt_bridge, "request", lambda *a, **k: (True, "y"))
    monkeypatch.setattr(background_tasks, "tasks", {})


def script(tmp_path, body):
    path = tmp_path / "work.py"
    path.write_text("import sys, time\nopen(sys.argv[1], 'a').write('x')\n" + body, encoding="utf-8")
    return f'"{sys.executable}" "{path}" "{tmp_path / "runs"}"' if sys.platform != "win32" else f'& "{sys.executable}" "{path}" "{tmp_path / "runs"}"'


def moved(command, after=lambda call: time.sleep(0.8), **args):
    """What the agent gets when the user sends the command to the background after a while."""
    async def run():
        control = RunControl()
        control.reset_for_turn()

        class Request:
            tool_call = {"id": "c1", "name": "run_command"}

        async def handler(_request):
            return await console_tools.run_command.ainvoke({"cmd_command": command, **args})
        work = asyncio.create_task(tool_control.run_cancellable_tool(Request(), handler, control))
        while not control.can_move():
            await asyncio.sleep(0.02)
        await asyncio.to_thread(after, None)
        began = time.monotonic()
        assert control.request_tool_background()
        return await work, time.monotonic() - began
    return asyncio.run(run())


def number(reply):
    return re.search(r"background task ([0-9a-f]{12})", reply)[1]


def test_the_same_process_goes_on_and_the_agent_has_its_number(tmp_path):
    heard = []
    background_tasks.listeners.append(heard.append)
    try:
        reply, took = moved(script(tmp_path, "print('one', flush=True)\ntime.sleep(2.5)\nprint('two', flush=True)\nprint('trouble', file=sys.stderr, flush=True)\nsys.exit(3)\n"), description="Long build")
        assert took < 1.5 and "The user moved this command to the background" in reply
        assert "one" in reply and "two" not in reply and "task_wait" in reply
        task = background_tasks.tasks[number(reply)]
        assert not task.done.is_set() and task.description == "Long build" and "work.py" in task.label
        result = asyncio.run(task_wait.ainvoke({"task_id": task.id}))
        # From its first word to its last, in order, and the program was run once.
        assert result.index("one") < result.index("two") and "trouble" in result and '"exit_code": 3' in result and '"status": "error"' in result
        assert (tmp_path / "runs").read_text() == "x" and heard == [task]
    finally:
        background_tasks.listeners.remove(heard.append) if heard.append in background_tasks.listeners else background_tasks.listeners.clear()


def test_the_time_a_foreground_command_has_does_not_cut_it_any_more(tmp_path):
    reply, _took = moved(script(tmp_path, "time.sleep(3)\nprint('done after all', flush=True)\n"), timeout=2)
    task = background_tasks.tasks[number(reply)]
    assert task.done.wait(15) and task.status == "completed"
    assert "done after all" in background_tasks.output(task.id)


def test_it_is_stopped_like_any_other(tmp_path):
    reply, _took = moved(script(tmp_path, "time.sleep(60)\n"))
    task = background_tasks.tasks[number(reply)]
    began = time.monotonic()
    assert "Stopped" in background_tasks.stop(task.id) and task.done.wait(5) and time.monotonic() - began < 8
    assert task.process.poll() is not None


def test_much_output_on_both_sides_of_the_move_is_whole(tmp_path):
    reply, _took = moved(script(tmp_path, "for n in range(40000):\n    print(n)\n    if n == 20000: sys.stdout.flush(); time.sleep(2)\n"), after=lambda _call: time.sleep(1.2))
    task = background_tasks.tasks[number(reply)]
    assert task.done.wait(20)
    lines = [int(line) for line in task.output.read_text(encoding="utf-8").split()]
    assert lines == list(range(40000)) and len(reply) < 8000


def test_what_ended_meanwhile_or_is_no_command_is_not_moved():
    async def run():
        control = RunControl()
        control.reset_for_turn()
        assert not control.can_move() and not control.request_tool_background()

        class Request:
            tool_call = {"id": "c1", "name": "read_file"}

        async def handler(_request):
            await asyncio.sleep(0.3)
            return "text"
        work = asyncio.create_task(tool_control.run_cancellable_tool(Request(), handler, control))
        await asyncio.sleep(0.05)
        assert not control.can_move() and not control.request_tool_background()
        assert await work == "text"
    asyncio.run(run())


def test_a_message_ends_what_only_waits_and_what_it_waited_for_goes_on(tmp_path):
    """Somebody wrote in the middle of a wait that may take an hour: it is read now, and not when the build is over."""
    from agent_sim.core.run_control import isolated_run_control
    slow = script(tmp_path, "print('begun', flush=True)\ntime.sleep(20)\n")

    async def run(control):
        def begin(name, handler):
            class Request:
                tool_call = {"id": name, "name": name}
            return asyncio.create_task(tool_control.run_cancellable_tool(Request(), lambda _request: handler(), control))
        started = await console_tools.run_command.ainvoke({"cmd_command": slow, "background": True})
        task = re.search(r"[0-9a-f]{12}", started)[0]
        waits = begin("task_wait", lambda: task_wait.ainvoke({"task_id": task}))
        ready = begin("ready", lambda: asyncio.to_thread(background_tasks.wait_for, task, "never said", 30))
        runs = begin("run_command", lambda: console_tools.run_command.ainvoke({"cmd_command": slow}))
        read = begin("read_file", lambda: asyncio.sleep(0.6, "text"))
        while not control.can_move():
            await asyncio.sleep(0.02)
        control.request_tool_background()  # the user's own button moves a command, and ends no wait
        assert number(await runs) in background_tasks.tasks
        await asyncio.sleep(0.3)
        assert not waits.done() and not ready.done()
        again = begin("run_command", lambda: console_tools.run_command.ainvoke({"cmd_command": slow}))
        while not control.can_move():
            await asyncio.sleep(0.02)
        began = time.monotonic()
        control.message_waiting = True
        assert control.request_tool_background()
        replies = await asyncio.gather(waits, ready, again, read)
        return task, replies, time.monotonic() - began
    async def scoped():
        control = RunControl()
        control.reset_for_turn()
        with isolated_run_control(control):
            return await run(control)
    task, (waited, ready, moved_on, read), took = asyncio.run(scoped())
    try:
        assert "a message has come" in waited and task in waited and "a message has come" in ready["reason"] and not ready["ready"]
        assert number(moved_on) in background_tasks.tasks and read == "text" and took < 4
        assert not background_tasks.tasks[task].done.is_set() and not background_tasks.tasks[task].waiting and not background_tasks.tasks[task].delivered
    finally:
        background_tasks.stop_all()


def test_with_nobody_to_move_it_a_command_answers_as_before(tmp_path):
    reply = console_tools.run_command.invoke({"cmd_command": script(tmp_path, "print('quick')\n")})
    assert "quick" in reply and "[exit code: 0" in reply and not background_tasks.tasks and threading.active_count() < 60
