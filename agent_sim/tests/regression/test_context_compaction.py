"""Compaction must retain task anchors and valid tool exchanges over long runs."""
import asyncio
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from agent_sim.core.memory import ChatMemory
from agent_sim.core.summarize import (
    SUMMARY_NAME, ContextCompactionMiddleware, acompact_messages,
    compact_messages, count_tokens, split_for_compaction,
)


@pytest.fixture(autouse=True)
def no_external_state(monkeypatch):
    import agent_sim.core.summarize as module

    monkeypatch.setattr(module, "_encoding", lambda: None)
    monkeypatch.setattr(module, "_hook", lambda *a, **k: {})
    async def hook(*a, **k):
        return {}
    monkeypatch.setattr(module, "_ahook", hook)
    monkeypatch.setattr(module, "_clear_read_cache", lambda: None)


def conversation(cycles=65):
    messages = [SystemMessage(content="Keep original policy."),
                HumanMessage(content="Original plan: inspect source, implement parser fix, run tests. Work only inside project.")]
    for index in range(cycles):
        messages.append(AIMessage(content="", tool_calls=[{"name": "read_file", "args": {"path": f"src/file_{index}.py"}, "id": str(index), "type": "tool_call"}]))
        content = "Module source contents. " * 120
        if index == 3:
            content = "Found parser in src/parser_main.py. It must preserve UTF-8. " + content
        messages.append(ToolMessage(content=content, tool_call_id=str(index), name="read_file"))
    messages.append(HumanMessage(content="Continue the original work."))
    return messages


def assert_complete_tool_groups(messages):
    calls = set()
    for message in messages:
        if isinstance(message, AIMessage):
            calls.update(call["id"] for call in message.tool_calls)
        elif isinstance(message, ToolMessage):
            assert message.tool_call_id in calls


def test_sixty_five_cycles_keep_original_plan_and_early_path():
    messages = conversation()
    result = compact_messages(messages, threshold_tokens=6000, keep_tokens=1000)
    assert result.compacted
    assert result.messages[0] is messages[0]
    summary = next(m.content for m in result.messages if m.name == SUMMARY_NAME)
    assert "Original plan" in summary
    assert "src/parser_main.py" in summary
    assert "Work only inside project" in summary
    assert result.after_tokens < result.before_tokens
    assert result.messages[-1] is messages[-1]
    assert_complete_tool_groups(result.messages)


def test_split_never_leaves_an_orphan_tool_result():
    _, older, recent = split_for_compaction(conversation(5), keep_tokens=2000)
    assert_complete_tool_groups(older)
    assert_complete_tool_groups(recent)


def test_short_history_is_retained_even_after_many_small_message_pairs():
    memory = ChatMemory("Policy")
    for index in range(40):
        memory.add_user(f"request {index}")
        memory.add_assistant(f"answer {index}")
    assert len(memory.get_messages_for_llm()) == 81
    assert memory.get_messages_for_llm()[1].content == "request 0"


def test_clear_removes_summary_but_preserves_policy():
    memory = ChatMemory("Policy")
    memory._messages.extend([SystemMessage(content="old task", name=SUMMARY_NAME), HumanMessage(content="next")])
    memory.clear()
    assert [m.content for m in memory.get_all()] == ["Policy"]


def test_model_failure_falls_back_without_losing_requirement():
    class BrokenModel:
        async def ainvoke(self, messages):
            raise RuntimeError("unavailable")
    result = asyncio.run(acompact_messages(conversation(), model=BrokenModel(), threshold_tokens=6000, keep_tokens=1000))
    assert result.compacted
    assert "Original plan" in result.summary
    assert "src/parser_main.py" in result.summary


def test_declining_hook_preserves_every_message(monkeypatch):
    import agent_sim.core.summarize as module
    monkeypatch.setattr(module, "_hook", lambda *a, **k: {"behavior": "deny", "reason": "busy"})
    messages = conversation()
    result = compact_messages(messages, threshold_tokens=2000)
    assert not result.compacted
    assert result.messages == messages
    assert result.reason == "busy"


def test_graph_middleware_replaces_state_with_compacted_groups():
    middleware = ContextCompactionMiddleware(threshold_tokens=6000, keep_tokens=1000)
    update = asyncio.run(middleware.abefore_model({"messages": conversation()}, None))
    assert update["messages"][0].id == "__remove_all__"
    assert any(m.name == SUMMARY_NAME for m in update["messages"][1:])
    assert_complete_tool_groups(update["messages"][1:])


def test_manual_compaction_serializes_summary_and_reload_preserves_it():
    memory = ChatMemory("Policy")
    memory.add_user("Implement parser behavior.")
    memory.add_assistant("Found src/parser.py.")
    memory.add_user("Proceed.")
    memory.compact(force=True)
    assert any(m.name == SUMMARY_NAME for m in memory.get_all())
    loaded = ChatMemory("Live policy")
    loaded.replace_conversation(memory.to_dict_list())
    assert loaded.get_all()[0].content == "Live policy"
    assert any(m.name == SUMMARY_NAME for m in loaded.get_all())


def test_read_cache_cleared_after_compaction(monkeypatch):
    import agent_sim.core.summarize as module
    cleared = []
    monkeypatch.setattr(module, "_clear_read_cache", lambda: cleared.append(True))
    result = compact_messages(conversation(), threshold_tokens=6000, keep_tokens=1000)
    assert result.compacted and cleared == [True]


def test_compaction_executes_inside_a_real_langgraph_agent():
    from langchain.agents import create_agent
    from langchain_core.language_models.chat_models import BaseChatModel
    from langchain_core.outputs import ChatGeneration, ChatResult
    from pydantic import Field

    class RecordingModel(BaseChatModel):
        seen: list = Field(default_factory=list)

        @property
        def _llm_type(self):
            return "compaction-test"

        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            self.seen[:] = messages
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content="Continuing parser fix."))])

    model = RecordingModel()
    agent = create_agent(model=model, tools=[], middleware=[ContextCompactionMiddleware(threshold_tokens=6000, keep_tokens=1000)])
    result = asyncio.run(agent.ainvoke({"messages": conversation()}))
    assert any(message.name == SUMMARY_NAME for message in model.seen)
    assert "src/parser_main.py" in "\n".join(str(message.content) for message in model.seen)
    assert_complete_tool_groups(model.seen)
    assert result["messages"][-1].content == "Continuing parser fix."


def test_chat_summary_is_preserved_by_agent_executor_converter():
    from agent_sim.models.agent.run import AgentModel

    mode = AgentModel.__new__(AgentModel)
    mode.memory = ChatMemory("Native policy is supplied separately")
    mode.memory.add_message(SystemMessage(content="Original plan: fix src/parser.py", name=SUMMARY_NAME))
    mode.memory.add_user("Continue")
    converted = mode._messages_to_langgraph()
    assert any(message.name == SUMMARY_NAME for message in converted)
    assert not any(message.content == "Native policy is supplied separately" for message in converted)

    assert_complete_tool_groups(converted)


def test_orchestrator_context_keeps_summary_and_prior_requirements():
    from agent_sim.models.orchestrator.run import OrchestratorModel

    mode = OrchestratorModel.__new__(OrchestratorModel)
    mode.memory = ChatMemory("Native policy")
    mode.memory.add_message(SystemMessage(content="Original plan: fix src/parser.py", name=SUMMARY_NAME))
    for index in range(25):
        mode.memory.add_user(f"Requirement {index}")
        mode.memory.add_assistant(f"Finding {index}")
    context = mode._format_chat_context()
    assert "Original plan: fix src/parser.py" in context
    assert "Requirement 0" in context and "Finding 24" in context
    assert "Native policy" not in context


def test_second_compaction_still_preserves_original_plan_and_early_path():
    first = compact_messages(conversation(), threshold_tokens=6000, keep_tokens=1000)
    more_work = [*first.messages, *conversation(65)[2:]]
    second = compact_messages(more_work, threshold_tokens=6000, keep_tokens=1000)
    assert second.compacted
    assert "Original plan" in second.summary
    assert "src/parser_main.py" in second.summary
    assert "Work only inside project" in second.summary
    assert_complete_tool_groups(second.messages)
