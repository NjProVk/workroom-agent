"""Delegation gates, scoped MCP permissions, and independent TUI input."""
import asyncio
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from agent_sim.core.chat_client import ChatOpenAI
from agent_sim.core.chat_commands import handle_chat_control
from agent_sim.core.run_control import RunControl, get_active_control, isolated_run_control, set_active_control
from agent_sim.core.subagents import SubagentManager, install_subagent_tools, subagents_command
from agent_sim.mcp_client import allow_list
from langchain_core.messages import HumanMessage
from langchain_core.tools import StructuredTool


@pytest.fixture
def permissions(monkeypatch):
    monkeypatch.setattr(allow_list, "_servers", {})
    monkeypatch.setattr(allow_list, "_session_allowed", set())
    monkeypatch.setattr(allow_list, "_session_denied", set())
    monkeypatch.setattr(allow_list, "load_mcp_allow_list", lambda: set())
    for server, name in [("browser", "click"), ("browser", "scan"), ("other", "click")]:
        allow_list.register_mcp_tool(server, name)


def test_scoped_mcp_grants_revoke_and_snapshot_wildcards(permissions):
    assert "browser" in allow_list.session_mcp_command("list")
    assert "scan" in allow_list.session_mcp_command("tools browser")
    allow_list.session_mcp_command("allow browser click")
    assert allow_list.is_tool_allowed("click", "browser")
    assert not allow_list.is_tool_allowed("click", "other")
    assert not allow_list.is_tool_allowed("scan", "browser")
    allow_list.session_mcp_command("allow browser *")
    assert allow_list.is_tool_allowed("scan", "browser")
    allow_list.register_mcp_tool("browser", "new_sensitive_tool")
    assert not allow_list.is_tool_allowed("new_sensitive_tool", "browser")
    allow_list.session_mcp_command("revoke browser click")
    assert not allow_list.is_tool_allowed("click", "browser")
    assert "Choose tools" in allow_list.session_mcp_command("allow browser typo")
    assert "Unknown server" in allow_list.session_mcp_command("allow unknown *")


def test_runtime_revoke_overrides_persistent_legacy_rule(permissions, monkeypatch):
    monkeypatch.setattr(allow_list, "load_mcp_allow_list", lambda: {"click"})
    allow_list.session_mcp_command("revoke browser click")
    assert not allow_list.is_tool_allowed("click", "browser")
    assert allow_list.is_tool_allowed("click", "other")


def test_revoke_also_restores_confirmation_after_mcp_no_confirm(permissions, monkeypatch):
    from agent_sim.mcp_client.client import wrap_mcp_tool

    def click() -> str:
        return "clicked"

    wrapped = wrap_mcp_tool(StructuredTool.from_function(click, description="click"),
                            require_confirmation=False, server_name="browser")
    assert wrapped.invoke({}) == "clicked"
    allow_list.session_mcp_command("revoke browser click")
    monkeypatch.setattr("agent_sim.core.confirmation.confirm_action", lambda *a, **k: False)
    assert "declined" in wrapped.invoke({})


def test_wrapped_mcp_checks_live_permissions_before_every_call(permissions, monkeypatch):
    from agent_sim.mcp_client.client import wrap_mcp_tool

    confirmations, calls = [], []
    monkeypatch.setattr("agent_sim.core.confirmation.confirm_action", lambda *a, **k: confirmations.append(True) or False)

    def click() -> str:
        calls.append(True)
        return "clicked"

    wrapped = wrap_mcp_tool(StructuredTool.from_function(click, description="Click"), server_name="browser")
    assert "declined" in wrapped.invoke({})
    allow_list.session_mcp_command("allow browser click")
    assert asyncio.run(wrapped.ainvoke({})) == "clicked"
    allow_list.session_mcp_command("revoke browser click")
    assert "declined" in asyncio.run(wrapped.ainvoke({}))
    assert len(confirmations) == 2 and calls == [True]


def test_loader_keeps_server_ownership_and_namespaces_only_collisions(permissions, monkeypatch):
    from agent_sim.mcp_client import client as module
    import langchain_mcp_adapters.client as adapters

    def click() -> str:
        return "ok"

    class FakeClient:
        def __init__(self, config):
            self.server_name_to_tools = {}

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def connect_to_server(self, name, **kwargs):
            self.server_name_to_tools[name] = [StructuredTool.from_function(click, description="click")]

        def get_tools(self):
            return [tool for group in self.server_name_to_tools.values() for tool in group]

    monkeypatch.setattr(adapters, "MultiServerMCPClient", FakeClient)
    monkeypatch.setattr(module, "load_mcp_servers_config", lambda: {"one": {}, "two": {}})
    monkeypatch.setattr(module, "_prepare_mcp_servers", lambda value: value)
    monkeypatch.setattr(module, "_global_mcp_client", None)
    tools = asyncio.run(module.get_mcp_tools(require_confirmation=False))
    try:
        assert {tool.name for tool in tools} == {"one__click", "two__click", "mcp_restart", "mcp_status"}
        remote = [tool for tool in tools if (tool.metadata or {}).get("is_mcp")]
        assert {tool.metadata["mcp_server"] for tool in remote} == {"one", "two"}
        assert all(tool.invoke({}) == "ok" for tool in remote)
    finally:
        module.get_mcp_manager().close()


def test_delegation_is_hidden_and_cannot_execute_until_operator_command():
    requests = []

    def handle(request):
        payload = json.loads(request.content)
        requests.append(payload)
        assert "parent-secret-history" not in json.dumps(payload)
        assert not any(tool["function"]["name"] == "delegate_task" for tool in payload.get("tools", []))
        return httpx.Response(200, json={"id": "child", "object": "chat.completion", "model": "test",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "child finding"}, "finish_reason": "stop"}]})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as transport:
            llm = ChatOpenAI(model="test", api_key="test", base_url="http://test.invalid/v1", http_async_client=transport)
            mode = SimpleNamespace(_llm=llm, _tools=[], memory="parent-secret-history")
            install_subagent_tools(mode)
            tool = next(tool for tool in mode._tools if tool.name == "delegate_task")
            bound = llm.bind_tools(mode._tools)
            assert "delegate_task" not in str(llm._get_request_payload([HumanMessage(content="task")], **bound.kwargs))
            denied = await tool.ainvoke({"task": "look up a fact"})
            assert "disabled" in denied and not requests
            assert "allowed" in subagents_command(mode, "True")
            payload = llm._get_request_payload([HumanMessage(content="task")], **bound.kwargs)
            assert any(item["function"]["name"] == "delegate_task" for item in payload["extra_body"]["tools"])
            result = await tool.ainvoke({"task": "look up a fact", "name": "research"})
            assert "child finding" in result and len(requests) == 1
            assert mode._subagent_manager.status()[0]["status"] == "completed"
            subagents_command(mode, "False")
            assert "disabled" in await tool.ainvoke({"task": "do not run"})

    asyncio.run(run())


def test_disabling_subagents_cancels_active_job_and_limit_is_enforced(monkeypatch):
    async def run():
        started = asyncio.Event()
        manager = SubagentManager(None, [], max_concurrent=1)

        async def execute(task, control):
            started.set()
            await asyncio.Future()

        monkeypatch.setattr(manager, "_execute", execute)
        manager.set_enabled(True)
        running = asyncio.create_task(manager.delegate("task"))
        await started.wait()
        assert "limit" in await manager.delegate("another task")
        await asyncio.to_thread(manager.set_enabled, False)
        assert "cancelled" in await asyncio.wait_for(running, 2)
        assert manager.status()[0]["status"] == "cancelled"

    asyncio.run(run())


def test_subagent_control_context_does_not_replace_parent():
    async def run():
        parent, child = RunControl(), RunControl()
        set_active_control(parent)
        try:
            async def worker():
                with isolated_run_control(child):
                    await asyncio.sleep(0)
                    assert get_active_control() is child
            await asyncio.gather(worker(), asyncio.sleep(0))
            assert get_active_control() is parent
        finally:
            set_active_control(None)
    asyncio.run(run())


def test_tui_prompt_uses_input_pane_and_restores_draft():
    from agent_sim.ui.turn_tui import TurnTUI
    from prompt_toolkit.keys import Keys

    async def run():
        ui = TurnTUI(RunControl())
        ui.input_buffer.text = "draft text"
        question = asyncio.create_task(ui._ask("confirm", "Proceed?", False))
        while ui._pending_prompt is None:
            await asyncio.sleep(0)
        ui.input_buffer.text = "y"
        ui.kb.get_bindings_for_keys((Keys.ControlM,))[0].handler(None)
        assert await question is True
        assert ui.input_buffer.text == "draft text"
        assert "Proceed?" in ui.log_buffer.text
    asyncio.run(run())


def test_independent_tui_allows_current_mcp_prompt_from_live_command(permissions):
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput
    from agent_sim.ui.turn_tui import TurnTUI
    from agent_sim.core.stream import StreamEvent
    from agent_sim.mcp_client.client import wrap_mcp_tool

    calls = []

    def click() -> str:
        calls.append(True)
        print("tool stdout goes to log")
        return "clicked"

    async def run():
        control = RunControl(ui_mode="tui")
        control.runtime_command_handler = lambda text: handle_chat_control(text, object(), control)
        ui = TurnTUI(control)
        wrapped = wrap_mcp_tool(StructuredTool.from_function(click, description="click"), server_name="browser")

        async def events():
            result = await wrapped.ainvoke({})
            yield StreamEvent(type="tool_result", payload={"name": "click", "content": result})
            yield StreamEvent(type="done", payload=result)

        with create_pipe_input() as pipe, create_app_session(input=pipe, output=DummyOutput()):
            operation = asyncio.create_task(ui.run_stream(events()))
            for _ in range(2000):
                if ui._pending_prompt is not None:
                    break
                await asyncio.sleep(0.01)
            assert ui._pending_prompt is not None
            pipe.send_text("/mcp allow browser click\r")
            result = await asyncio.wait_for(operation, 4)
            assert result == "clicked" and calls == [True]
            assert "tool stdout goes to log" in ui.log_buffer.text
            assert await control.drain_inject() == []

    asyncio.run(run())
