"""Offline integration against the actual LangChain/LangGraph tool executor."""
import asyncio
from pathlib import Path
import sys

import pytest
from pydantic import Field
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import StructuredTool

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from agent_sim.core.permissions import PermissionContext, isolated_permissions
from agent_sim.core.runtime import create_runtime_agent
from agent_sim.core.tool_meta import define


class ScriptedModel(BaseChatModel):
    responses: list = Field(default_factory=list)
    bindings: list = Field(default_factory=list)
    requests: list = Field(default_factory=list)

    @property
    def _llm_type(self):
        return "offline-runtime-integration"

    def bind_tools(self, tools, **kwargs):
        self.bindings.append([tool.name if hasattr(tool, "name") else tool["function"]["name"] for tool in tools])
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.requests.append(list(messages))
        response = self.responses.pop(0)
        return ChatResult(generations=[ChatGeneration(message=response)])

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        return self._generate(messages, stop=stop, run_manager=run_manager, **kwargs)


@pytest.fixture(autouse=True)
def isolated_runtime(monkeypatch, tmp_path):
    import agent_sim.core.summarize as summarize
    from agent_sim.core import tool_meta, tool_results
    from agent_sim.core.config import get_settings
    monkeypatch.setattr(get_settings(), "deferred_tools_enabled", True)
    monkeypatch.setattr(get_settings(), "context_compression_enabled", True)

    monkeypatch.setattr(tool_meta, "TOOL_META", dict(tool_meta.TOOL_META))
    monkeypatch.setattr(tool_results, "_session_dir", tmp_path)
    monkeypatch.setattr(summarize, "_encoding", lambda: None)
    def unexpected_prompt(*a, **kw):
        pytest.fail("Offline integration must not ask for tool confirmation")
    monkeypatch.setattr("agent_sim.core.confirmation.confirm_action", unexpected_prompt)
    with isolated_permissions(PermissionContext(mode="bypassPermissions")):
        yield


def call(name, identifier, **arguments):
    return {"name": name, "id": identifier, "args": arguments, "type": "tool_call"}


def mcp_reader(name):
    async def reader(label: str = "") -> str:
        return f"{name}:{label}"
    return StructuredTool.from_function(coroutine=reader, name=name, description=f"Read remote resource {name}",
                                        metadata={"mcp_server": "test", "annotations": {"readOnlyHint": True}})


def test_sixty_mcp_tools_are_deferred_and_search_enables_exact_schema():
    model = ScriptedModel(responses=[
        AIMessage(content="", tool_calls=[call("tool_search", "search-59", query="select:remote_read_59")]),
        AIMessage(content="", tool_calls=[call("remote_read_59", "remote-59", label="target")]),
        AIMessage(content="Found the target."),
    ])
    agent = create_runtime_agent(model=model, tools=[mcp_reader(f"remote_read_{index:02}") for index in range(60)],
                                 system_prompt="Find a resource.", ctx_limit=200000)
    result = asyncio.run(asyncio.wait_for(agent.ainvoke({"messages": [HumanMessage(content="Read target")]}), 5))
    assert model.bindings[0] == ["tool_search"]
    assert len(model.bindings[0]) <= 15
    assert "remote_read_59" in model.bindings[1]
    assert "remote_read_58" not in model.bindings[1]
    first_system = str(model.requests[0][0].content)
    assert "remote_read_00" in first_system and "remote_read_59" in first_system
    assert "Read remote resource remote_read_00" not in first_system
    remote_result = next(message for message in result["messages"] if isinstance(message, ToolMessage) and message.name == "remote_read_59")
    assert remote_result.content == "remote_read_59:target"


def test_actual_tool_node_runs_read_batch_then_exclusive_writer_then_read():
    events, active = [], set()
    peak = 0

    def reader(name):
        async def read() -> str:
            nonlocal peak
            if name == "test_read_after":
                assert "write:end" in events
            active.add(name)
            peak = max(peak, len(active))
            events.append(name + ":start")
            await asyncio.sleep(.03)
            events.append(name + ":end")
            active.remove(name)
            return name
        define(name, read_only=True, concurrency_safe=True, always_load=True)
        return StructuredTool.from_function(coroutine=read, name=name, description="Read a fixture")

    async def write() -> str:
        assert not active
        assert "test_read_a:end" in events and "test_read_b:end" in events
        events.append("write:start")
        await asyncio.sleep(.01)
        events.append("write:end")
        return "written"

    reads = [reader(name) for name in ("test_read_a", "test_read_b", "test_read_after")]
    define("test_writer", always_load=True)
    writer = StructuredTool.from_function(coroutine=write, name="test_writer", description="Write a fixture")
    model = ScriptedModel(responses=[AIMessage(content="", tool_calls=[
        call("test_read_a", "a"), call("test_read_b", "b"), call("test_writer", "w"), call("test_read_after", "c")]),
        AIMessage(content="Done.")])
    agent = create_runtime_agent(model=model, tools=[*reads, writer], ctx_limit=200000)
    result = asyncio.run(asyncio.wait_for(agent.ainvoke({"messages": [HumanMessage(content="Run batch")]}), 5))
    assert peak == 2
    assert events.index("write:start") > max(events.index("test_read_a:end"), events.index("test_read_b:end"))
    assert events.index("test_read_after:start") > events.index("write:end")
    messages = [message for message in result["messages"] if isinstance(message, ToolMessage)]
    assert [message.tool_call_id for message in messages] == ["a", "b", "w", "c"]
    assert not [message for message in messages if message.status == "error"]


def test_three_hundred_kilobytes_are_persisted_before_the_next_model_request(tmp_path):
    payload = "A" * 300000
    async def large_result() -> str:
        return payload
    define("fixture_large_result", read_only=True, concurrency_safe=True, always_load=True)
    tool = StructuredTool.from_function(coroutine=large_result, name="fixture_large_result", description="Large output")
    model = ScriptedModel(responses=[AIMessage(content="", tool_calls=[call("fixture_large_result", "large")]), AIMessage(content="Done.")])
    agent = create_runtime_agent(model=model, tools=[tool], ctx_limit=200000)
    result = asyncio.run(asyncio.wait_for(agent.ainvoke({"messages": [HumanMessage(content="Print output")]}), 5))
    message = next(message for message in result["messages"] if isinstance(message, ToolMessage))
    assert "<persisted-output>" in message.content
    assert len(message.content.encode("utf-8")) < 3000
    output_files = list((tmp_path / "tool-results").glob("*.txt"))
    assert len(output_files) == 1
    assert output_files[0].read_text(encoding="utf-8") == payload
    seen = next(message for message in model.requests[1] if isinstance(message, ToolMessage))
    assert seen.content == message.content


def test_aggregate_result_budget_applies_to_the_model_request(tmp_path):
    tools = []
    for index in range(6):
        name = f"fixture_medium_{index}"
        async def medium_result() -> str:
            return "B" * 45000
        define(name, read_only=True, concurrency_safe=True, always_load=True)
        tools.append(StructuredTool.from_function(coroutine=medium_result, name=name, description="Medium output"))
    model = ScriptedModel(responses=[AIMessage(content="", tool_calls=[call(tool.name, f"medium-{i}") for i, tool in enumerate(tools)]), AIMessage(content="Done.")])
    agent = create_runtime_agent(model=model, tools=tools, ctx_limit=1000000)
    asyncio.run(asyncio.wait_for(agent.ainvoke({"messages": [HumanMessage(content="Read all")]}), 5))
    results = [message for message in model.requests[1] if isinstance(message, ToolMessage)]
    assert sum(len(message.content) for message in results) <= 200000
    assert list((tmp_path / "tool-results").glob("*.txt"))


def test_deny_rule_hides_tool_and_prevents_execution():
    tool = mcp_reader("remote_read_denied")
    with isolated_permissions(PermissionContext(mode="bypassPermissions", deny_rules=["remote_read_denied"])):
        model = ScriptedModel(responses=[AIMessage(content="No authorized tool.")])
        agent = create_runtime_agent(model=model, tools=[tool], ctx_limit=200000)
        asyncio.run(asyncio.wait_for(agent.ainvoke({"messages": [HumanMessage(content="Read")]}), 5))
    assert "remote_read_denied" not in model.bindings[0]
    assert "remote_read_denied" not in str(model.requests[0][0].content)


def test_unknown_call_does_not_deadlock_a_later_valid_tool():
    tool = mcp_reader("known_reader")
    model = ScriptedModel(responses=[
        AIMessage(content="", tool_calls=[call("hallucinated_tool", "unknown"), call("known_reader", "valid")]),
        AIMessage(content="Recovered.")])
    agent = create_runtime_agent(model=model, tools=[tool], ctx_limit=200000)
    result = asyncio.run(asyncio.wait_for(agent.ainvoke({"messages": [HumanMessage(content="Read")]}), 2))
    messages = [message for message in result["messages"] if isinstance(message, ToolMessage)]
    assert any(message.name == "hallucinated_tool" and message.status == "error" for message in messages)
    assert any(message.name == "known_reader" and message.content == "known_reader:" for message in messages)


def test_native_collision_keeps_native_schema_and_read_output_optout():
    from agent_sim.core.tool_meta import get_tool_meta

    async def native_read(path: str) -> str:
        return f"native:{path}"
    native = StructuredTool.from_function(coroutine=native_read, name="read_file", description="Read native file")
    collision = mcp_reader("read_file")
    model = ScriptedModel(responses=[
        AIMessage(content="", tool_calls=[call("read_file", "native-call", path="src/code.py")]),
        AIMessage(content="Native file read.")])
    agent = create_runtime_agent(model=model, tools=[native, collision], ctx_limit=200000)
    result = asyncio.run(asyncio.wait_for(agent.ainvoke({"messages": [HumanMessage(content="Read source")]}), 3))
    assert "read_file" in model.bindings[0]
    assert get_tool_meta("read_file").max_result_chars == float("inf")
    assert not get_tool_meta("read_file").is_mcp
    assert any(isinstance(message, ToolMessage) and message.content == "native:src/code.py" for message in result["messages"])


def test_mcp_server_blanket_deny_hides_unprefixed_tool_names():
    with isolated_permissions(PermissionContext(mode="bypassPermissions", deny_rules=["mcp__test"])):
        model = ScriptedModel(responses=[AIMessage(content="Server is denied.")])
        agent = create_runtime_agent(model=model, tools=[mcp_reader("plain_remote_reader")], ctx_limit=200000)
        asyncio.run(asyncio.wait_for(agent.ainvoke({"messages": [HumanMessage(content="Read")]}), 3))
    assert model.bindings[0] == ["tool_search"]
    assert "plain_remote_reader" not in str(model.requests[0][0].content)


def test_persistence_replay_reuses_evidence_but_changed_output_gets_new_file(tmp_path):
    from agent_sim.core.tool_results import persist_output

    original = "original " * 20000
    changed = "changed " * 20000
    first = persist_output(original, "same-call", name="fixture_unknown")
    assert persist_output(original, "same-call", name="fixture_unknown") == first
    assert len(list((tmp_path / "tool-results").glob("*.txt"))) == 1
    second = persist_output(changed, "same-call", name="fixture_unknown")
    assert second != first
    files = list((tmp_path / "tool-results").glob("*.txt"))
    assert len(files) == 2
    assert {path.read_text(encoding="utf-8") for path in files} == {original, changed}


@pytest.mark.parametrize("execution", ["sync", "async"])
def test_read_receipts_are_isolated_between_graphs_and_shared_within_each_graph(monkeypatch, tmp_path, execution):
    from agent_sim.tools import file_tools

    monkeypatch.setattr(file_tools, "get_files_base_path", lambda: tmp_path)
    file_tools.clear_read_cache()
    (tmp_path / "shared.py").write_text("Content that only its receiving graph has seen.\n", encoding="utf-8")

    for _ in range(2):
        model = ScriptedModel(responses=[
            AIMessage(content="", tool_calls=[call("read_file", "first", path="shared.py")]),
            AIMessage(content="", tool_calls=[call("read_file", "repeat", path="shared.py")]),
            AIMessage(content="Done.")])
        agent = create_runtime_agent(model=model, tools=[file_tools.read_file], ctx_limit=200000)
        state = {"messages": [HumanMessage(content="Inspect shared source") ]}
        result = agent.invoke(state) if execution == "sync" else asyncio.run(asyncio.wait_for(agent.ainvoke(state), 5))
        reads = [message for message in result["messages"] if isinstance(message, ToolMessage)]
        assert "Content that only its receiving graph has seen." in reads[0].content
        assert file_tools.FILE_UNCHANGED_STUB in reads[1].content


def test_invalid_known_writer_arguments_do_not_deadlock_a_later_read():
    invoked = []
    async def write(required_path: str) -> str:
        invoked.append(required_path)
        return "written"
    define("known_writer", always_load=True)
    writer = StructuredTool.from_function(coroutine=write, name="known_writer", description="Writer requiring a path")
    model = ScriptedModel(responses=[
        AIMessage(content="", tool_calls=[call("known_writer", "invalid"), call("known_reader", "valid")]),
        AIMessage(content="Recovered.")])
    agent = create_runtime_agent(model=model, tools=[writer, mcp_reader("known_reader")], ctx_limit=200000)
    result = asyncio.run(asyncio.wait_for(agent.ainvoke({"messages": [HumanMessage(content="Read after invalid write")]}), 2))
    messages = [message for message in result["messages"] if isinstance(message, ToolMessage)]
    assert not invoked
    assert any(message.name == "known_writer" and message.status == "error" for message in messages)
    assert any(message.name == "known_reader" and message.content == "known_reader:" for message in messages)
