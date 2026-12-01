"""Reported operator workflows, exercised through real tools and model transports."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace

import httpx
import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import StructuredTool

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from agent_sim.core import config, confirmation, session_history, tool_results
from agent_sim.core.chat_client import ChatOpenAI
from agent_sim.core.permissions import PermissionContext, isolated_permissions, resolve_file_path
from agent_sim.core.runtime import create_runtime_agent
from agent_sim.core.stream import StreamEvent
from agent_sim.core.tool_call_parsing import parse_text_tool_calls
from agent_sim.core.tool_args_stream import iter_tool_args_events
from agent_sim.core.memory import ChatMemory
from agent_sim.core.working_memory import WorkingMemory
from agent_sim.tools import file_tools
from agent_sim.ui import prompt_bridge

XML = ("<tool_call> <function=http_request> <parameter=method> GET </parameter> "
       "<parameter=url> https://frida.re/docs/javascript-api/ </parameter> "
       "<parameter=timeout> 30 </parameter> </function> </tool_call>")


@pytest.fixture(autouse=True)
def workspace(monkeypatch, tmp_path):
    from agent_sim.core import paths
    paths.configure(external_access=tmp_path / "external-access.json", sessions=tmp_path / "sessions")
    project = tmp_path / "project"
    project.mkdir()
    settings = config.Settings(files_base_path=str(project), deferred_tools_enabled=False)
    monkeypatch.setattr(config, "get_settings", lambda: settings)
    monkeypatch.setattr(file_tools, "get_files_base_path", lambda: project)
    monkeypatch.setattr(tool_results, "_session_dir", tmp_path / "sessions" / "current")
    monkeypatch.setattr(tool_results, "_persisted", tool_results.OrderedDict())
    monkeypatch.setattr(confirmation, "_session_allowed_tools", set())
    monkeypatch.setattr(confirmation, "_session_scoped_calls", set())
    monkeypatch.setattr(confirmation, "CONFIRMATION_INTERACTIVE", True)
    from agent_sim.core import runtime
    from agent_sim.core.observability import SessionMetrics
    monkeypatch.setattr(runtime, "session_metrics", SessionMetrics())
    file_tools.clear_read_cache()
    with isolated_permissions(PermissionContext()):
        yield project, settings


def menu(monkeypatch, answers):
    prompts = []
    iterator = iter(answers)
    def request(kind, message, default=None, check=None):
        prompts.append((kind, message))
        return True, next(iterator)
    monkeypatch.setattr(prompt_bridge, "request", request)
    return prompts


def test_edit_a_applies_to_later_replacements_and_different_files(workspace, monkeypatch):
    project, _ = workspace
    (project / "first.py").write_text("one", encoding="utf-8")
    (project / "second.py").write_text("other", encoding="utf-8")
    prompts = menu(monkeypatch, ["a"])
    assert file_tools.edit_file.invoke({"path": "first.py", "old_string": "one", "new_string": "two"}).startswith("Updated")
    assert file_tools.edit_file.invoke({"path": "first.py", "old_string": "two", "new_string": "three"}).startswith("Updated")
    assert file_tools.edit_file.invoke({"path": "second.py", "old_string": "other", "new_string": "changed"}).startswith("Updated")
    assert (project / "second.py").read_text() == "changed"
    assert len(prompts) == 1


def test_external_read_a_does_not_grant_write(workspace, tmp_path, monkeypatch):
    project, _ = workspace
    outside = tmp_path / "outside"
    outside.mkdir()
    target = outside / "data.txt"
    target.write_text("outside original", encoding="utf-8")
    prompts = menu(monkeypatch, ["a", "n"])
    assert "outside original" in file_tools.read_file.invoke({"path": str(target)})
    assert "outside original" in file_tools.read_file.invoke({"path": str(target), "force": True})
    result = file_tools.edit_file.invoke({"path": str(target), "old_string": "original", "new_string": "changed"})
    assert "Access denied" in result
    assert target.read_text() == "outside original"
    # The saved read grant is not a write grant: writing outside asks again (before the diff), and n stops it.
    assert [kind for kind, _ in prompts] == ["path_read_confirm", "path_write_confirm"]
    assert "Path:" in prompts[0][1] and str(target) in prompts[0][1]


def test_external_y_is_once_r_preserves_reason_and_background_never_prompts(workspace, tmp_path, monkeypatch):
    target = tmp_path / "outside.txt"
    target.write_text("read once", encoding="utf-8")
    prompts = menu(monkeypatch, ["y", "r", "Не читай этот каталог"])
    assert "read once" in file_tools.read_file.invoke({"path": str(target)})
    result = file_tools.read_file.invoke({"path": str(target), "force": True})
    assert "Не читай этот каталог" in result
    with isolated_permissions(PermissionContext(avoid_permission_prompts=True)):
        with pytest.raises(PermissionError, match="background"):
            resolve_file_path(target)
    assert len(prompts) == 3


def test_queued_a_is_rechecked_and_only_one_question_is_displayed(monkeypatch):
    opened = threading.Event()
    prompts = []
    def ask(*args, **kwargs):
        prompts.append(args[1])
        opened.set()
        time.sleep(.08)
        return True, "a"
    monkeypatch.setattr(prompt_bridge, "request", ask)
    @confirmation.require_confirmation()
    def edit_file(value):
        return value
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(edit_file, "first")
        assert opened.wait(2)
        second = pool.submit(edit_file, "second")
        assert first.result(timeout=3) == "first"
        assert second.result(timeout=3) == "second"
    assert len(prompts) == 1


def test_two_concurrent_confirmations_never_overlap(monkeypatch):
    active, maximum, seen = 0, 0, []
    lock = threading.Lock()
    def ask(kind, text, *a, **k):
        nonlocal active, maximum
        with lock:
            active += 1
            maximum = max(maximum, active)
            seen.append(text)
        time.sleep(.03)
        with lock:
            active -= 1
        return True, "n"
    monkeypatch.setattr(prompt_bridge, "request", ask)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda label: confirmation.confirm_action(label), ["exact tool A", "exact tool B"]))
    assert not any(results) and maximum == 1
    assert "exact tool A" in seen[0] and "exact tool B" in seen[1]


def test_streamed_filename_survives_long_body_and_repeated_name_chunks():
    from agent_sim.ui.console import format_tool_args_preview, tool_stream_title
    acc = {}
    list(iter_tool_args_events([{"id": "A", "index": 0, "name": "write_file", "args": '{"path":"dir/keep_visible.py","content":"'}], acc))
    events = list(iter_tool_args_events([{"id": "A", "index": 0, "name": "write_file", "args": "line\\n" * 200}], acc))
    assert not events[0].payload["reset"]
    assert events[0].payload["path"] == "dir/keep_visible.py"
    preview = format_tool_args_preview("write_file", acc[0]["args"])
    assert "keep_visible.py" in tool_stream_title("write_file", preview)
    from agent_sim.core.run_control import RunControl
    from agent_sim.ui.turn_tui import TurnTUI
    ui = TurnTUI(RunControl())
    ui._handle_event(events[0])
    assert "keep_visible.py" in str(ui._toolbar_text()[0])


def test_tui_question_has_own_color_and_holds_parallel_results():
    from agent_sim.core.run_control import RunControl
    from agent_sim.ui.turn_tui import TurnTUI
    async def run():
        ui = TurnTUI(RunControl())
        task = asyncio.create_task(ui._ask("path_read_confirm", "Read /outside/precise.txt?", False))
        await asyncio.sleep(0)
        ui._handle_event(StreamEvent(type="tool_result", payload={"name": "other_tool", "content": "parallel output"}))
        assert "parallel output" not in ui.log_buffer.text
        assert ui._transcript.blocks[-1].kind == "permission:cyan"
        ui._pending_prompt[2].set_result("a")
        assert await task == "a"
        assert "parallel output" in ui.log_buffer.text
    asyncio.run(run())


def make_http_tool(calls):
    def http_request(method: str, url: str, timeout: int = 30) -> str:
        """Fetch a URL through the configured network service."""
        calls.append((method, url, timeout))
        return "verified HTTP result"
    return StructuredTool.from_function(http_request)


def test_exact_pasted_xml_and_json_envelopes_recover_without_guessing():
    tool = make_http_tool([])
    parsed = parse_text_tool_calls(XML, [tool])
    assert parsed[0]["args"] == {"method": "GET", "url": "https://frida.re/docs/javascript-api/", "timeout": 30}
    assert not parse_text_tool_calls("Example:\n" + XML, [tool])
    assert not parse_text_tool_calls("```\n" + XML + "\n```", [tool])
    assert not parse_text_tool_calls(XML[:-7], [tool])
    assert not parse_text_tool_calls(XML.replace("http_request", "delete_everything"), [tool])


@pytest.mark.parametrize("streaming,use_async", [(False, False), (True, False), (True, True)])
def test_actual_model_transport_executes_xml_tool_once_and_continues(workspace, streaming, use_async):
    calls, requests = [], []
    tool = make_http_tool(calls)
    def backend(request):
        payload = json.loads(request.content)
        requests.append(payload)
        assert any(item["function"]["name"] == "http_request" for item in payload["tools"])
        content = "Completed after real tool result" if any(m["role"] == "tool" for m in payload["messages"]) else XML
        if payload.get("stream"):
            pieces = [content[i:i+11] for i in range(0, len(content), 11)]
            events = [{"id": "repair-test", "object": "chat.completion.chunk", "model": "local",
                "choices": [{"index": 0, "delta": {"content": piece}, "finish_reason": None}]} for piece in pieces]
            events.append({"id": "repair-test", "object": "chat.completion.chunk", "model": "local",
                "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]})
            return httpx.Response(200, headers={"content-type": "text/event-stream"},
                content="".join("data: " + json.dumps(event) + "\n\n" for event in events) + "data: [DONE]\n\n")
        return httpx.Response(200, json={"id": "repair-test", "object": "chat.completion", "model": "local",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}]})
    model = ChatOpenAI(model="local", base_url="http://test.invalid/v1", api_key="test", streaming=streaming,
        http_client=httpx.Client(transport=httpx.MockTransport(backend)),
        http_async_client=httpx.AsyncClient(transport=httpx.MockTransport(backend)))
    with isolated_permissions(PermissionContext(mode="bypassPermissions")):
        graph = create_runtime_agent(model=model, tools=[tool])
        state = {"messages": [HumanMessage(content="Fetch the documentation")]}
        result = asyncio.run(graph.ainvoke(state)) if use_async else graph.invoke(state)
    assert len(calls) == 1 and calls[0][0] == "GET" and calls[0][2] == 30
    assert len(requests) == 2
    assert result["messages"][-1].content == "Completed after real tool result"
    assert any(isinstance(message, ToolMessage) and message.content == "verified HTTP result" for message in result["messages"])


def test_session_archives_survive_new_session_and_restore_arguments_results(workspace, monkeypatch, tmp_path):
    from agent_sim.core.session_io import recall_text_for_mode
    first = tmp_path / "sessions" / "previous"
    tool_results.set_session_dir(first)
    arguments = {"cmd_command": "python verify.py", "timeout": 90}
    session_history.record_message(AIMessage(content="", tool_calls=[{"name": "run_command", "id": "past-call", "args": arguments, "type": "tool_call"}]))
    full_result = "RESULT_MARKER\n" + "complete data " * 3000
    session_history.record_tool_result(ToolMessage(name="run_command", tool_call_id="past-call", content=full_result), "run_command", arguments)
    injected = []
    mode = SimpleNamespace(queue_inject=injected.append, _past_tool_executions=[], working_memory=WorkingMemory(), memory=ChatMemory("live"))
    session_history.save_session_snapshot(mode)
    tool_results.set_session_dir(tmp_path / "sessions" / "new-process")
    assert "previous" in session_history.recall_sessions(mode, "list")
    assert "Sessions restored" in session_history.recall_sessions(mode, "last")
    assert "python verify.py" in injected[-1] and "RESULT_MARKER" in injected[-1]
    assert "RESULT_MARKER" in recall_text_for_mode(mode)
    stored = [json.loads(line) for line in (first / "history.jsonl").read_text(encoding="utf-8").splitlines()]
    result = next(event for event in stored if event["kind"] == "tool_result")
    assert result["args"] == arguments and result["message"]["data"]["content"] == full_result


def test_dump_round_trip_preserves_native_tool_call_and_result_pair(workspace, tmp_path):
    from agent_sim.core.session_io import dump_session, load_dump_file, apply_dump_to_mode
    memory = ChatMemory("system")
    memory.add_user("Inspect")
    memory.add_message(AIMessage(content="", tool_calls=[{"name": "read_file", "args": {"path": "a.py"}, "id": "saved-call", "type": "tool_call"}],
                                 additional_kwargs={"reasoning_content": "Checked before reading"}))
    memory.add_message(ToolMessage(content="actual source", name="read_file", tool_call_id="saved-call"))
    memory.add_assistant("Done")
    source = SimpleNamespace(memory=memory, working_memory=WorkingMemory())
    path = dump_session(source, tmp_path / "conversation.json")
    target = SimpleNamespace(memory=ChatMemory("current system"), working_memory=WorkingMemory())
    apply_dump_to_mode(target, load_dump_file(path))
    restored = target.memory.get_all()
    assert restored[2].tool_calls[0]["id"] == "saved-call"
    assert restored[3].tool_call_id == "saved-call" and restored[3].content == "actual source"
    from agent_sim.models.agent.run import AgentModel
    resumed = AgentModel._messages_to_langgraph(SimpleNamespace(memory=target.memory))
    assistant = next(message for message in resumed if isinstance(message, AIMessage) and message.tool_calls)
    assert assistant.additional_kwargs["reasoning_content"] == "Checked before reading"


def test_all_and_current_recall_include_complete_index_but_skip_other_projects(workspace, tmp_path):
    project, settings = workspace
    injected = []
    mode = SimpleNamespace(queue_inject=injected.append, _ctx_limit=2048)
    for identifier, selected_project in (("first", str(project)), ("foreign", str(tmp_path / "other-project")), ("current", str(project))):
        settings.files_base_path = selected_project
        tool_results.set_session_dir(tmp_path / "sessions" / identifier)
        session_history.record_tool_result(ToolMessage(name="probe", tool_call_id=identifier, content="result of " + identifier), "probe", {"selected": identifier})
    assert "Sessions restored: 1" in session_history.recall_sessions(mode, "current")
    assert "result of current" in injected[-1] and "result of first" not in injected[-1]
    assert "Sessions restored: 2" in session_history.recall_sessions(mode, "all")
    assert "foreign" not in injected[-1]
    index = json.loads((tool_results.get_session_dir() / "recalled-sessions.json").read_text(encoding="utf-8"))
    assert {item["id"] for item in index} == {"first", "current"}
    assert len(injected[-1]) <= 2048


def test_legacy_dump_import_recovers_saved_tool_arguments_and_results(workspace, tmp_path):
    project, _ = workspace
    path = project / "legacy.json"
    path.write_text(json.dumps({"messages": [{"role": "user", "content": "Original task"}],
        "tool_cycles": [[{"name": "read_file", "args": {"path": "source.py"}, "content": "saved actual result"}]]}), encoding="utf-8")
    injected = []
    mode = SimpleNamespace(queue_inject=injected.append)
    assert "restored" in session_history.recall_sessions(mode, "import " + str(path))
    assert "source.py" in injected[-1] and "saved actual result" in injected[-1]


def test_native_tool_stream_takes_precedence_over_partial_text_envelope():
    from langchain_core.messages import AIMessageChunk
    from langchain_core.outputs import ChatGenerationChunk
    from agent_sim.core.tool_call_parsing import ToolCallStreamRepair
    repair = ToolCallStreamRepair([make_http_tool([])])
    repair.feed(ChatGenerationChunk(message=AIMessageChunk(content="<tool_call>")))
    native = ChatGenerationChunk(message=AIMessageChunk(content="", tool_call_chunks=[{
        "name": "http_request", "args": '{"method":"GET","url":"https://example.invalid"}', "id": "native", "index": 0}]))
    assert repair.feed(native) == [native]
    assert repair.finish() == []
