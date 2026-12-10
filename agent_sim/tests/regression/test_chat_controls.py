"""Session controls, per-tool cancellation, and termination of owned test commands."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import shlex
import sys
from types import SimpleNamespace

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT.parent))

from agent_sim.core import config
from agent_sim.core.chat_client import ChatOpenAI
from agent_sim.core.chat_commands import handle_chat_control
from agent_sim.core.run_control import RunControl, set_active_control
from agent_sim.core.tool_control import ToolCallControl, run_cancellable_tool, stop_process_tree
from langchain_core.messages import HumanMessage, ToolMessage


def request(name="hanging_tool", call_id="call-test"):
    return SimpleNamespace(tool_call={"id": call_id, "name": name, "args": {}})


@pytest.fixture
def vision_settings(monkeypatch):
    value = config.Settings(vision_enabled=True)
    monkeypatch.setattr(config, "get_settings", lambda: value)
    return value


def client():
    return ChatOpenAI(model="test", base_url="http://test.invalid/v1", api_key="test")


def test_vision_commands_override_config_reset_rejection_and_update_all_nodes(vision_settings):
    vision_settings.vision_enabled = False
    one, two = client(), client()
    mode = SimpleNamespace(_developer=SimpleNamespace(_llm=one),
                           _planner=SimpleNamespace(_agent_llm=two, _json_llm=two))
    control = RunControl()
    assert "/vision on|off" in handle_chat_control("/vision unknown", mode, control)
    assert not one.vision_available
    assert "available" in handle_chat_control("/vision on", mode, control)
    assert one.vision_available and two.vision_available
    one._vision_state.unavailable = True
    assert "refused images" in handle_chat_control("/vision status", mode, control)
    handle_chat_control("/vision on", mode, control)
    assert one.vision_available
    handle_chat_control("/vision toggle", mode, control)
    assert not one.vision_available and not two.vision_available
    handle_chat_control("/vision auto", mode, control)
    assert not one.vision_available and one._vision_state.enabled_override is None
    assert vision_settings.vision_enabled is False


def test_no_pending_cancel_is_applied_to_the_next_tool():
    async def run():
        control = RunControl()
        assert "No tool is running" in control.request_tool_cancel()

        async def handler(_):
            return "done"

        assert await run_cancellable_tool(request(), handler, control) == "done"
        assert not control._tool_calls

    asyncio.run(run())


def test_cancel_only_most_recent_tool_from_keyboard_thread_and_keep_other_tools():
    async def run():
        control = RunControl()
        control.reset_for_turn()
        first_started, second_started, release, second_stopped = [asyncio.Event() for _ in range(4)]

        async def first_handler(_):
            first_started.set()
            await release.wait()
            return "first finished"

        async def second_handler(_):
            second_started.set()
            try:
                await asyncio.Future()
            finally:
                second_stopped.set()

        first = asyncio.create_task(run_cancellable_tool(request("first", "a"), first_handler, control))
        await asyncio.wait_for(first_started.wait(), 2)
        second = asyncio.create_task(run_cancellable_tool(request("second", "b"), second_handler, control))
        await asyncio.wait_for(second_started.wait(), 2)
        text = await asyncio.to_thread(control.request_tool_cancel, "The command hung")
        assert "second" in text
        result = await asyncio.wait_for(second, 2)
        assert result.status == "error" and result.tool_call_id == "b"
        assert "The command hung" in result.content and "Do not run it again" in result.content
        assert not first.done() and not control.cancel.is_set()
        await asyncio.wait_for(second_stopped.wait(), 2)
        release.set()
        assert await first == "first finished"
        assert not control._tool_calls

    asyncio.run(run())


def test_stop_tool_command_routes_reason_without_injecting_a_prompt():
    async def run():
        started = asyncio.Event()
        control = RunControl()
        control.runtime_command_handler = lambda text: handle_chat_control(text, object(), control)

        async def handler(_):
            started.set()
            await asyncio.Future()

        task = asyncio.create_task(run_cancellable_tool(request(), handler, control))
        await asyncio.wait_for(started.wait(), 2)
        assert "Stopping the tool" in control.handle_runtime_command("/stop-tool waiting too long")
        result = await asyncio.wait_for(task, 2)
        assert "waiting too long" in result.content
        assert await control.drain_inject() == []
        assert control.handle_runtime_command("ordinary text") is None

    asyncio.run(run())


def test_turn_stop_cancels_waiting_tool_too():
    async def run():
        control, started = RunControl(), asyncio.Event()
        control.reset_for_turn()

        async def handler(_):
            started.set()
            await asyncio.Future()

        task = asyncio.create_task(run_cancellable_tool(request(), handler, control))
        await started.wait()
        await asyncio.to_thread(control.request_cancel)
        result = await asyncio.wait_for(task, 2)
        assert "Ctrl+P" in result.content and control.cancelled

    asyncio.run(run())


def test_non_cooperative_async_task_does_not_block_returning_cancellation():
    async def run():
        control, started, release = RunControl(), asyncio.Event(), asyncio.Event()
        operations = []

        async def handler(_):
            operations.append(asyncio.current_task())
            started.set()
            try:
                await asyncio.Future()
            except asyncio.CancelledError:
                await release.wait()
                return "late result"

        task = asyncio.create_task(run_cancellable_tool(request(), handler, control))
        await started.wait()
        control.request_tool_cancel()
        result = await asyncio.wait_for(task, 2)
        assert "may still be finishing" in result.content
        assert not operations[0].done()
        release.set()
        assert await operations[0] == "late result"

    asyncio.run(run())


def test_registering_cleanup_after_cancellation_runs_it_immediately():
    async def run():
        call = ToolCallControl("id", "tool", asyncio.get_running_loop())
        call.request_stop("stop")
        seen = []
        unregister = call.register_cleanup(lambda: seen.append("stopped"))
        call.cleanup()
        unregister()
        assert seen == ["stopped"]

    asyncio.run(run())


def test_real_local_command_and_its_child_are_killed(monkeypatch, tmp_path):
    psutil = pytest.importorskip("psutil")
    from agent_sim.tools import console_tools

    monkeypatch.setattr("agent_sim.core.confirmation.CONFIRMATION_INTERACTIVE", False)
    monkeypatch.setattr(console_tools, "get_files_base_path", lambda: tmp_path)
    original_popen = console_tools.subprocess.Popen
    processes = []

    def popen(*args, **kwargs):
        process = original_popen(*args, **kwargs)
        if not processes:
            processes.append(process)
        return process

    monkeypatch.setattr(console_tools.subprocess, "Popen", popen)
    script = "import time; time.sleep(60)"
    # bash runs a lone command in its own place (exec): "; true" keeps Python a child of the shell,
    # as in a command line of more than one step.
    command = (f'& "{sys.executable}" -c "{script}"' if os.name == "nt" else
               f"{shlex.quote(sys.executable)} -c {shlex.quote(script)}; true")

    async def run():
        control = RunControl()

        async def handler(_):
            return await console_tools.run_command.ainvoke({"cmd_command": command, "timeout": 90})

        task = asyncio.create_task(run_cancellable_tool(request("run_command"), handler, control))
        descendants = []
        try:
            for _ in range(200):
                if processes:
                    descendants = psutil.Process(processes[0].pid).children(recursive=True)
                    if descendants:
                        break
                await asyncio.sleep(0.02)
            assert processes and descendants, "Test command did not start its child"
            control.request_tool_cancel("Stop the hanging test command")
            result = await asyncio.wait_for(task, 8)
            assert "Local command process tree stopped" in result.content
            assert processes[0].poll() is not None
            _, alive = psutil.wait_procs(descendants, timeout=5)
            for child in alive:
                assert not child.is_running() or child.status() == psutil.STATUS_ZOMBIE
        finally:
            if processes and processes[0].poll() is None:
                stop_process_tree(processes[0])
            if not task.done():
                task.cancel()

    asyncio.run(run())


def test_cancelled_tool_result_reaches_model_and_graph_continues():
    from langchain.agents import create_agent
    from langchain_core.tools import StructuredTool
    from agent_sim.core.tool_errors import catch_tool_errors_middleware

    started = asyncio.Event()
    requests = []

    async def hanging_tool() -> str:
        started.set()
        await asyncio.Future()

    def handle(request):
        payload = json.loads(request.content)
        requests.append(payload)
        if len(requests) == 1:
            message = {"role": "assistant", "content": "", "tool_calls": [{"id": "pending",
                       "type": "function", "function": {"name": "hanging_tool", "arguments": "{}"}}]}
            reason = "tool_calls"
        else:
            assert payload["messages"][-1]["role"] == "tool"
            assert payload["messages"][-1]["tool_call_id"] == "pending"
            assert "cancelled by the user" in payload["messages"][-1]["content"]
            message, reason = {"role": "assistant", "content": "Continuing another way."}, "stop"
        return httpx.Response(200, json={"id": "test", "object": "chat.completion", "model": "test",
            "choices": [{"index": 0, "message": message, "finish_reason": reason}]})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http_client:
            llm = ChatOpenAI(model="test", api_key="test", base_url="http://test.invalid/v1", http_async_client=http_client)
            tool = StructuredTool.from_function(coroutine=hanging_tool, description="A hanging test tool")
            agent = create_agent(model=llm, tools=[tool], middleware=[catch_tool_errors_middleware()])
            control = RunControl()
            set_active_control(control)
            try:
                task = asyncio.create_task(agent.ainvoke({"messages": [HumanMessage(content="task")]}))
                await asyncio.wait_for(started.wait(), 3)
                control.request_tool_cancel("hung")
                result = await asyncio.wait_for(task, 3)
                assert result["messages"][-1].content == "Continuing another way."
                assert not control.cancel.is_set()
                assert len(requests) == 2
            finally:
                set_active_control(None)

    asyncio.run(run())


def test_idle_chat_commands_are_not_sent_to_the_model(monkeypatch, capsys):
    from agent_sim import main
    from agent_sim.core.model_info import ModelInfo

    mode = SimpleNamespace(_llm=client(), _model_info=ModelInfo(display_name="test"))
    commands = iter(["/vision off", "/vision on", "/vision status", "/stop-tool", "/exit"])

    class Session:
        async def prompt_async(self, *args, **kwargs):
            return next(commands)

    monkeypatch.setattr("agent_sim.ui.session.build_idle_session", lambda **kwargs: Session())
    asyncio.run(main.run_loop("chat", False, mode=mode))
    output = capsys.readouterr().out
    assert "off" in output and "available" in output
    assert "No tool is running" in output
    assert "Assistant:" not in output


def test_live_keyboard_ctrl_k_and_slash_command(monkeypatch, capsys):
    from agent_sim.ui.console import _KeyFooter

    control = RunControl()
    stopped, commands = [], []
    monkeypatch.setattr(control, "request_tool_cancel", lambda: stopped.append(True) or "tool stopped")
    control.runtime_command_handler = lambda text: commands.append(text) or "vision off"
    keys = _KeyFooter(control)
    chars = list("\x0b/vision off\r")

    def kbhit():
        if not chars:
            keys._stop.set()
        return bool(chars)

    monkeypatch.setitem(sys.modules, "msvcrt", SimpleNamespace(kbhit=kbhit, getwch=lambda: chars.pop(0)))
    keys._win_loop()
    assert stopped == [True] and commands == ["/vision off"]
    assert "vision off" in capsys.readouterr().out


def test_fullscreen_keyboard_binding_uses_tool_cancellation():
    from prompt_toolkit.keys import Keys
    from agent_sim.ui.turn_tui import TurnTUI

    control = RunControl()
    tui = TurnTUI(control)
    bindings = tui.kb.get_bindings_for_keys((Keys.ControlK,))
    assert bindings
    bindings[0].handler(None)
    assert "No tool is running" in tui.log_buffer.text
