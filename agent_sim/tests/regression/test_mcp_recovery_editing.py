"""MCP recovery, explicit text tool calls and keyboard editing regressions."""
import asyncio
from pathlib import Path
import sys

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGenerationChunk
from langchain_core.messages import AIMessageChunk
from langchain_core.tools import StructuredTool

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from agent_sim.core.permissions import PermissionContext, isolated_permissions
from agent_sim.core.tool_call_parsing import parse_text_tool_calls, recover_message_tool_calls, ToolCallStreamRepair
from agent_sim.mcp_client import client as mcp_client
from agent_sim.mcp_client.manager import MCPManager

XML = "<tool_call> <function=server_health> </function> </tool_call>"
PREAMBLE = "Phase 1, step 1 — channel health first.\n\n"


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    from agent_sim.core import tool_results, tool_meta
    from agent_sim.core.config import get_settings
    from agent_sim.mcp_client import allow_list
    monkeypatch.setattr(tool_results, "_session_dir", tmp_path / "session")
    monkeypatch.setattr(tool_meta, "TOOL_META", dict(tool_meta.BUILTIN_TOOL_META))
    monkeypatch.setattr(allow_list, "_servers", {})
    monkeypatch.setattr(mcp_client, "_global_mcp_client", None)
    monkeypatch.setattr(get_settings(), "deferred_tools_enabled", False)
    monkeypatch.setattr(get_settings(), "context_compression_enabled", False)
    with isolated_permissions(PermissionContext()):
        yield


def fake_factory(*, fail_first=False, hang=False):
    class Client:
        generations = {}
        closed = []

        def __init__(self, config):
            self.name = None

        async def __aenter__(self):
            import anyio
            self.owner = asyncio.current_task()
            self.scope = anyio.CancelScope()
            self.scope.__enter__()
            return self

        async def __aexit__(self, *args):
            assert self.owner is asyncio.current_task(), "transport closed in a different task"
            self.scope.__exit__(*args)
            self.closed.append((self.name, self.generation))

        async def connect_to_server(self, name, **kwargs):
            self.name = name
            self.generation = self.generations[name] = self.generations.get(name, 0) + 1
            if hang:
                await asyncio.sleep(30)
            if fail_first and self.generation == 1:
                raise RuntimeError("startup probe failed")

        def get_tools(self):
            generation = self.generation

            async def health() -> str:
                return f"{self.name}:{generation}"

            return [StructuredTool.from_function(coroutine=health, name="server_health", description="Health",
                    metadata={"annotations": {"readOnlyHint": True}})]
    return Client


def test_restart_isolates_servers_and_existing_wrappers_follow_new_session(monkeypatch):
    factory = fake_factory()
    manager = MCPManager({"one": {}, "two": {}}, False, client_factory=factory)
    monkeypatch.setattr(mcp_client, "_global_mcp_client", manager)
    try:
        assert "ready" in manager.restart("one")
        assert "ready" in manager.restart("two")
        manager.finalize_initial_tools()
        tools = {tool.name: tool for tool in manager.tools()}
        assert set(tools) == {"one__server_health", "two__server_health"}
        assert tools["one__server_health"].invoke({}) == "one:1"
        from agent_sim.mcp_client.allow_list import session_mcp_command
        assert "ready" in session_mcp_command("restart ONE")
        assert tools["one__server_health"].invoke({}) == "one:2"
        assert tools["two__server_health"].invoke({}) == "two:1"
        assert factory.closed == [("one", 1)]
        assert "not selected" in manager.restart("not-enabled")
        assert factory.generations == {"one": 2, "two": 1}
    finally:
        manager.close()
    assert sorted(factory.closed) == [("one", 1), ("one", 2), ("two", 1)]


def paced_factory(*, together=0, call_delay=0.0):
    """Servers that start only once `together` of them are starting at the same time (one after
    another they would wait in vain), and a tool that takes call_delay seconds to answer."""
    class Client(fake_factory()):
        starting, configs = set(), []

        async def connect_to_server(self, name, **kwargs):
            import time
            self.configs.append(kwargs)
            self.starting.add(name)
            deadline = time.monotonic() + 5
            while len(self.starting) < together:
                if time.monotonic() > deadline:
                    raise RuntimeError("the servers started one after another")
                await asyncio.sleep(0.01)
            await super().connect_to_server(name, **kwargs)

        def get_tools(self):
            async def health() -> str:
                await asyncio.sleep(call_delay)
                return "answered"

            return [StructuredTool.from_function(coroutine=health, name="server_health", description="Health",
                    metadata={"annotations": {"readOnlyHint": True}})]
    return Client


def test_servers_start_side_by_side_and_keep_their_order_of_names(monkeypatch):
    import langchain_mcp_adapters.client as adapters
    factory = paced_factory(together=3)
    monkeypatch.setattr(adapters, "MultiServerMCPClient", factory)
    monkeypatch.setattr(mcp_client, "load_mcp_servers_config", lambda: {"c": {}, "a": {}, "b": {}})
    tools = asyncio.run(mcp_client.get_mcp_tools(require_confirmation=False))
    try:
        assert {tool.name for tool in tools} == {"c__server_health", "a__server_health", "b__server_health",
                                                 "mcp_restart", "mcp_status"}
        assert "failed" not in mcp_client.get_mcp_manager().status()
    finally:
        mcp_client.get_mcp_manager().close()


def test_a_tool_call_that_hangs_is_given_up_with_a_way_out():
    import time
    factory = paced_factory(call_delay=30)
    manager = MCPManager({"stuck": {"call_timeout": 0.2}}, False, client_factory=factory)
    try:
        assert "ready" in manager.restart("stuck")
        manager.finalize_initial_tools()
        started = time.monotonic()
        answer = manager.tools()[0].invoke({})
        assert time.monotonic() - started < 10
        assert "did not answer within 0.2 s" in answer and "mcp_restart(server_name='stuck')" in answer
        assert "timed out" in manager.status()
        # The engine's own setting never reaches the server's transport.
        assert all("call_timeout" not in config for config in factory.configs)
    finally:
        manager.close()


def test_the_engines_protected_windows_reach_its_mcp_servers(monkeypatch):
    # MCP servers get only the environment their configuration names: the engine passes these on.
    monkeypatch.setenv("DESKTOP_PILOT_PROTECTED_PIDS", "4242,77")
    prepared = mcp_client._prepare_mcp_servers({
        "pilot": {"command": "py", "args": ["-m", "desktop_pilot"], "env": {}},
        "own": {"command": "py", "args": [], "env": {"DESKTOP_PILOT_PROTECTED_PIDS": "5"}}})
    assert prepared["pilot"]["env"]["DESKTOP_PILOT_PROTECTED_PIDS"] == "4242,77"
    assert prepared["own"]["env"]["DESKTOP_PILOT_PROTECTED_PIDS"] == "5,4242,77"
    # Prepared once more when the server starts: nothing doubles.
    again = mcp_client._prepare_mcp_servers(prepared)
    assert again["own"]["env"]["DESKTOP_PILOT_PROTECTED_PIDS"] == "5,4242,77"


def test_the_local_services_the_user_allows_reach_the_network_server(monkeypatch):
    monkeypatch.setenv("AGENT_WEB_ALLOW_HOSTS", "127.0.0.1:11434")
    monkeypatch.setenv("AGENT_WEB_PROXY", "http://user:secret@proxy.example:8080")
    prepared = mcp_client._prepare_mcp_servers({
        "network": {"command": "py", "args": ["server.py"], "env": {}},
        "mine": {"command": "py", "args": [], "env": {"AGENT_WEB_ALLOW_HOSTS": "nas.local"}}})
    assert prepared["network"]["env"]["AGENT_WEB_ALLOW_HOSTS"] == "127.0.0.1:11434"
    assert prepared["mine"]["env"]["AGENT_WEB_ALLOW_HOSTS"] == "nas.local"  # its own setting wins
    assert "AGENT_WEB_PROXY" not in prepared["network"]["env"]


def test_mcp_calls_get_an_hour_unless_a_server_or_the_environment_says_otherwise(monkeypatch):
    from agent_sim.mcp_client.manager import call_timeout
    monkeypatch.delenv("AGENT_SIM_MCP_CALL_TIMEOUT", raising=False)
    assert call_timeout({}) == 3600 and call_timeout({"call_timeout": 90}) == 90
    assert call_timeout({"call_timeout": 0}) is None  # no limit
    monkeypatch.setenv("AGENT_SIM_MCP_CALL_TIMEOUT", "600")
    assert call_timeout({}) == 600 and call_timeout({"call_timeout": "45"}) == 45


def test_startup_timeout_closes_owner_task_and_returns_error():
    factory = fake_factory(hang=True)
    manager = MCPManager({"slow": {}}, False, client_factory=factory, timeout=0.05)
    try:
        assert "failed to start" in manager.restart("slow")
        assert "timed out" in manager.status()
        assert factory.closed == [("slow", 1)]
        assert "failed to start" in manager.restart("slow")
        assert factory.closed == [("slow", 1), ("slow", 2)]
    finally:
        manager.close()


@pytest.mark.parametrize("use_async", [False, True])
def test_failed_startup_unknown_xml_restart_and_new_tool_in_same_graph(monkeypatch, use_async):
    from test_tool_runtime_integration import ScriptedModel, call
    from agent_sim.core.runtime import create_runtime_agent
    import langchain_mcp_adapters.client as adapters
    factory = fake_factory(fail_first=True)
    monkeypatch.setattr(adapters, "MultiServerMCPClient", factory)
    monkeypatch.setattr(mcp_client, "load_mcp_servers_config", lambda: {"kali": {}})
    tools = asyncio.run(mcp_client.get_mcp_tools(require_confirmation=False))
    assert {tool.name for tool in tools} == {"mcp_restart", "mcp_status"}
    manager = mcp_client.get_mcp_manager()
    try:
        model = ScriptedModel(responses=[AIMessage(content=PREAMBLE + XML),
            AIMessage(content="", tool_calls=[call("mcp_restart", "restart", server_name="kali")]),
            AIMessage(content=XML), AIMessage(content="recovered")])
        graph = create_runtime_agent(model=model, tools=tools)
        state = {"messages": [HumanMessage(content="Check health and recover MCP if necessary")]}
        result = asyncio.run(graph.ainvoke(state)) if use_async else graph.invoke(state)
        results = [message for message in result["messages"] if isinstance(message, ToolMessage)]
        assert len(results) == 3
        assert results[0].status == "error"
        assert "startup probe failed" in results[0].content
        assert "ready" in results[1].content
        assert results[2].content == "kali:2"
        assert result["messages"][-1].content == "recovered"
        assert "server_health" in model.bindings[-1]
        assert factory.generations == {"kali": 2}
    finally:
        manager.close()


def test_actual_stdio_restart_changes_only_selected_process(tmp_path):
    pytest.importorskip("mcp.server.fastmcp")
    script = tmp_path / "probe.py"
    script.write_text('''import os
from mcp.server.fastmcp import FastMCP
mcp = FastMCP("local-restart-probe")
@mcp.tool()
def probe_pid() -> str:
    return str(os.getpid())
if __name__ == "__main__":
    mcp.run(transport="stdio")
''', encoding="utf-8")
    config = {"transport": "stdio", "command": sys.executable, "args": [str(script)]}
    manager = MCPManager({"one": config, "two": config}, False, timeout=20)

    def pid(tool):
        # MCP results are content blocks, each with a fresh id: compare their text only.
        result = tool.invoke({})
        return result if isinstance(result, str) else "".join(block.get("text", "") for block in result)

    try:
        assert "ready" in manager.restart("one")
        assert "ready" in manager.restart("two")
        manager.finalize_initial_tools()
        tools = {tool.name: tool for tool in manager.tools()}
        first = pid(tools["one__probe_pid"])
        second = pid(tools["two__probe_pid"])
        assert first.isdigit() and second.isdigit() and first != second
        assert "ready" in manager.restart("one")
        assert pid(tools["one__probe_pid"]) != first
        assert pid(tools["two__probe_pid"]) == second
    finally:
        manager.close()


@pytest.mark.parametrize("size", [1, 7, 500])
def test_streamed_preamble_unknown_tool_is_recovered_once(size):
    text = PREAMBLE + XML
    repair = ToolCallStreamRepair([{"name": "mcp_restart", "parameters": {}}])
    chunks = []
    for index in range(0, len(text), size):
        chunks.extend(repair.feed(ChatGenerationChunk(message=AIMessageChunk(content=text[index:index + size]))))
    chunks.extend(repair.finish())
    combined = chunks[0].message
    for chunk in chunks[1:]:
        combined += chunk.message
    assert combined.content == PREAMBLE
    assert len(combined.tool_calls) == 1
    assert combined.tool_calls[0]["name"] == "server_health"
    assert combined.tool_calls[0]["args"] == {}


@pytest.mark.parametrize("streaming,use_async", [(False, False), (True, False), (True, True)])
def test_real_model_transport_returns_unknown_text_call_as_tool_error(streaming, use_async):
    import httpx
    import json
    from agent_sim.core.chat_client import ChatOpenAI
    from agent_sim.core.runtime import create_runtime_agent
    requests = []

    def backend(request):
        payload = json.loads(request.content)
        requests.append(payload)
        content = "handled" if any(message["role"] == "tool" for message in payload["messages"]) else PREAMBLE + XML
        if payload.get("stream"):
            events = [{"id": "probe", "object": "chat.completion.chunk", "model": "local", "choices": [
                {"index": 0, "delta": {"content": content[index:index+3]}, "finish_reason": None}]}
                for index in range(0, len(content), 3)]
            events.append({"id": "probe", "object": "chat.completion.chunk", "model": "local", "choices": [
                {"index": 0, "delta": {}, "finish_reason": "stop"}]})
            return httpx.Response(200, headers={"content-type": "text/event-stream"},
                content="".join("data: " + json.dumps(event) + "\n\n" for event in events) + "data: [DONE]\n\n")
        return httpx.Response(200, json={"id": "probe", "object": "chat.completion", "model": "local", "choices": [
            {"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}]})

    model = ChatOpenAI(model="local", api_key="test", base_url="http://test.invalid/v1", streaming=streaming,
        http_client=httpx.Client(transport=httpx.MockTransport(backend)),
        http_async_client=httpx.AsyncClient(transport=httpx.MockTransport(backend)))
    graph = create_runtime_agent(model=model, tools=[])
    state = {"messages": [HumanMessage(content="Check server health")]}
    result = asyncio.run(graph.ainvoke(state)) if use_async else graph.invoke(state)
    errors = [message for message in result["messages"] if isinstance(message, ToolMessage)]
    assert len(errors) == 1 and errors[0].status == "error"
    assert "server_health" in errors[0].content
    assert len(requests) == 2 and result["messages"][-1].content == "handled"


def test_native_tool_call_takes_precedence_over_text_envelope():
    from test_tool_runtime_integration import call
    message = AIMessage(content=PREAMBLE + XML, tool_calls=[call("server_health", "native")])
    assert recover_message_tool_calls(message, []) is message
    repair = ToolCallStreamRepair([{"name": "server_health", "parameters": {}}])
    output = repair.feed(ChatGenerationChunk(message=AIMessageChunk(content=XML)))
    output += repair.feed(ChatGenerationChunk(message=AIMessageChunk(content="", tool_call_chunks=[
        {"name": "server_health", "args": "{}", "id": "native", "index": 0}])))
    output += repair.finish()
    assert sum(len(chunk.message.tool_calls) for chunk in output) == 1


def test_live_restart_command_does_not_block_input_and_reports_result(monkeypatch):
    import threading
    from agent_sim.core.chat_commands import handle_chat_control
    from agent_sim.core.run_control import RunControl
    factory = fake_factory()
    manager = MCPManager({"kali": {}}, False, client_factory=factory)
    monkeypatch.setattr(mcp_client, "_global_mcp_client", manager)
    completed = threading.Event()
    messages = []
    control = RunControl(running=True)
    monkeypatch.setattr(control, "push_inject", lambda text: (messages.append(text), completed.set()))
    try:
        response = handle_chat_control('/mcp restart "kali"', object(), control)
        assert "restarting" in response
        assert completed.wait(3)
        assert "ready" in messages[0]
    finally:
        manager.close()


@pytest.mark.parametrize("context", [PermissionContext(mode="plan"),
    PermissionContext(mode="bypassPermissions", deny_rules=["mcp_restart"]),
    PermissionContext(ask_rules=["mcp_restart"])])
def test_restart_still_respects_explicit_permissions(monkeypatch, context):
    from test_tool_runtime_integration import ScriptedModel, call
    from agent_sim.core.runtime import create_runtime_agent
    factory = fake_factory()
    manager = MCPManager({"kali": {}}, False, client_factory=factory)
    monkeypatch.setattr(mcp_client, "_global_mcp_client", manager)
    monkeypatch.setattr("agent_sim.core.confirmation.confirm_action", lambda *a, **kw: False)
    try:
        model = ScriptedModel(responses=[AIMessage(content="", tool_calls=[call("mcp_restart", "restart", server_name="kali")]),
                                        AIMessage(content="denied")])
        with isolated_permissions(context):
            graph = create_runtime_agent(model=model, tools=manager.control_tools())
            result = graph.invoke({"messages": [HumanMessage(content="Recover MCP")]})
        assert not factory.generations
        assert any(isinstance(message, ToolMessage) and message.status == "error" for message in result["messages"])
    finally:
        manager.close()


def test_subagent_cannot_restart_an_excluded_server():
    from agent_sim.core.subagents import _definition, AgentDefinition
    factory = fake_factory()
    manager = MCPManager({"allowed": {}, "excluded": {}}, False, client_factory=factory)
    token = _definition.set(AgentDefinition("scoped", "scoped", "scoped", mcp_servers=("allowed",)))
    try:
        assert "outside this subagent" in manager.restart("excluded")
        assert factory.generations == {}
    finally:
        _definition.reset(token)
        manager.close()


@pytest.mark.parametrize("text", ["Example:\n" + XML, "```xml\n" + XML + "\n```", "Use `" + XML + "`",
    "> " + XML, XML[:-3], '<tool_call>[1,2]</tool_call>', '<tool_call>{"name": []}</tool_call>'])
def test_examples_and_broken_envelopes_remain_text(text):
    message = AIMessage(content=text)
    assert recover_message_tool_calls(message, []) is message


@pytest.mark.parametrize("interface", ["idle", "tui"])
@pytest.mark.parametrize("keys,expected", [
    ("alpha beta\x17\r", "alpha "),
    ("alpha beta\x17\x1a\r", "alpha beta"),
    ("alpha beta\x17\x1a\x19\r", "alpha "),
    ("alpha beta\x7f\r", "alpha bet"),
    ("alpha beta\x08\r", "alpha "),
    ("alpha beta\x08\x1a\r", "alpha beta"),
    ("alpha beta\x7f\x1a\r", "alpha beta"),
    ("alpha beta\x1b[H\x1b[3;5~\r", " beta"),
    ("alpha beta\x1b[127;5u\r", "alpha "),
])
def test_actual_keyboard_word_delete_and_undo(interface, keys, expected):
    from prompt_toolkit.application import Application, create_app_session
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput
    from agent_sim.ui.session import build_idle_session
    from agent_sim.ui.turn_tui import TurnTUI
    from agent_sim.core.run_control import RunControl

    async def run():
        with create_pipe_input() as pipe, create_app_session(input=pipe, output=DummyOutput()):
            if interface == "idle":
                session = build_idle_session()
                operation = session.prompt_async()
            else:
                ui = TurnTUI(RunControl())
                @ui.kb.add("enter")
                def done(event):
                    event.app.exit(result=event.current_buffer.text)
                app = Application(layout=ui.layout, key_bindings=ui.kb)
                operation = app.run_async()
            pipe.send_text(keys)
            return await asyncio.wait_for(operation, 3)
    assert asyncio.run(run()) == expected


def test_classic_live_input_word_deletion_undo_cursor_and_redo():
    from agent_sim.ui.console import _KeyFooter
    editor = _KeyFooter(None)
    for char in "alpha beta":
        editor._edit_key(char)
    editor._edit_key("word-backspace")
    assert editor.buffer == "alpha "
    editor._edit_key("undo")
    assert editor.buffer == "alpha beta"
    editor._edit_key("redo")
    assert editor.buffer == "alpha "
    editor._edit_key("undo")
    editor._edit_key("home")
    editor._edit_key("word-delete")
    assert editor.buffer == " beta"
    editor._edit_key("undo")
    assert editor.buffer == "alpha beta" and editor._editor.cursor_position == 0


@pytest.mark.parametrize("key,expected", [("\x08", "alpha bet"), ("\x7f", "alpha ")])
def test_classic_live_backspace_and_ctrl_backspace(monkeypatch, key, expected):
    from types import SimpleNamespace
    from agent_sim.ui.console import _KeyFooter
    editor = _KeyFooter(None)
    chars = list("alpha beta" + key)

    def kbhit():
        if not chars:
            editor._stop.set()
        return bool(chars)

    monkeypatch.setitem(sys.modules, "msvcrt", SimpleNamespace(kbhit=kbhit, getwch=lambda: chars.pop(0)))
    editor._win_loop()
    assert editor.buffer == expected


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("ctrl", [False, True])
def test_windows_backspace_and_ctrl_backspace_use_the_actual_input_protocol(native, ctrl):
    if sys.platform != "win32":
        pytest.skip("Native Windows key records")
    from types import SimpleNamespace
    from prompt_toolkit.buffer import Buffer
    from prompt_toolkit.document import Document
    from prompt_toolkit.input.win32 import ConsoleInputReader, Vt100ConsoleInputReader, Win32Input
    from prompt_toolkit.input.vt100_parser import Vt100Parser
    from prompt_toolkit.key_binding import KeyBindings
    from prompt_toolkit.win32_types import KEY_EVENT_RECORD
    from agent_sim.ui.editing import add_editing_bindings

    source = object.__new__(Win32Input)
    if native:
        reader = source.console_input_reader = object.__new__(ConsoleInputReader)
        record = KEY_EVENT_RECORD()
        record.KeyDown = True
        record.uChar.UnicodeChar = "\x7f" if ctrl else "\x08"
        record.VirtualKeyCode = 8
        record.ControlKeyState = reader.LEFT_CTRL_PRESSED if ctrl else 0
        key = reader._event_to_key_presses(record)[0]
    else:
        source.console_input_reader = object.__new__(Vt100ConsoleInputReader)
        keys = []
        parser = Vt100Parser(keys.append)
        parser.feed("\x08" if ctrl else "\x7f")
        key = keys[0]
    kb = KeyBindings()
    add_editing_bindings(kb)
    buffer = Buffer(document=Document("alpha beta", len("alpha beta")))
    event = SimpleNamespace(app=SimpleNamespace(input=source), current_buffer=buffer, data=key.data)
    kb.get_bindings_for_keys((key.key,))[-1].handler(event)
    assert buffer.text == ("alpha " if ctrl else "alpha bet")
